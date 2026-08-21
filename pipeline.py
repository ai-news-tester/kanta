"""
Karkkila chanterelle (Cantharellus cibarius) prediction pipeline — v2.0
========================================================================

Pure raster stack. No geopandas. No shapely. No overpy. No OSM Overpass.

STEP 1  Land cover   ESA WorldCover 10 m via the Microsoft Planetary Computer
                     STAC API. The data is free and account-less, but Azure
                     Blob refuses *unsigned* reads (HTTP 409), so each asset
                     href is signed with a short-lived read-only SAS token
                     from the anonymous token endpoint. Items are deduplicated
                     to the newest product version, window-read with rasterio
                     and mosaicked into a 25 m working grid covering the 20 km
                     bbox around Karkkila, then aggregated to a 160 x 160 grid
                     of 250 m cells.
                     HARD HABITAT MASK: forest_frac >= 0.5 AND water_frac <= 0.1
                     AND built_frac <= 0.1  ->  dots on lakes and buildings are
                     structurally impossible.
STEP 2  Weather      FMI open WFS daily observations. No `place=` parameter
                     (it breaks on cloud egress IPs); instead an expanding
                     bbox search with retries and a User-Agent header.
STEP 3  Scoring      rain (0-40) + temperature Gaussian (0-40) + forest
                     density bonus (0-20) + deterministic hash jitter (+/-3)
                     so the map looks organic instead of gridded.
STEP 4  Output       list of (lat, lon, score) for valid cells only, plus a
                     metadata dict describing the data source.
"""

import hashlib
import logging
import math
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import requests
import rasterio
import xmltodict
from pystac_client import Client
from rasterio.enums import Resampling
from rasterio.windows import from_bounds

logger = logging.getLogger("karkkila.pipeline")

# ---------------------------------------------------------------------------
# Target area — Karkkila, Finland. 20 km radius box, ~160 x 160 cells.
# ---------------------------------------------------------------------------
CENTER_LAT, CENTER_LON = 60.527, 24.210
WEST, SOUTH, EAST, NORTH = 23.845, 60.347, 24.575, 60.707

CELL_M = 250.0        # scoring grid cell edge (metres)
SUBPIX = 10           # 10 x 10 sub-pixels per cell -> ~25 m working pixels

USER_AGENT = "KarkkilaForagingMap/1.0"

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
WORLDCOVER_COLLECTION = "esa-worldcover"
# Free + account-less, but blob reads need a read-only SAS token (see
# _get_sas_token below). This endpoint hands one out to anyone, anonymously.
SAS_TOKEN_URL = (
    f"https://planetarycomputer.microsoft.com/api/sas/v1/token/"
    f"{WORLDCOVER_COLLECTION}"
)

FMI_WFS = "http://opendata.fmi.fi/wfs"
FMI_QUERY = "fmi::observations::weather::daily::simple"
# Expanding search rings around Karkkila. Deliberately NO `place=` parameter:
# FMI's geocoder is flaky from cloud IPs, but raw bbox lookups are reliable.
FMI_BBOX_CHAIN = [
    (24.0, 60.4, 24.4, 60.6),   # ~20 km ring  -> e.g. Karkkila / Vihti stations
    (23.5, 60.2, 24.9, 60.8),   # ~55 km ring  -> e.g. Loppi, Hyvinkää, Vihti
    (23.0, 60.0, 25.4, 61.0),   # ~110 km ring -> e.g. Helsinki-Vantaa, Tampere
]

# ESA WorldCover 2021 class codes
CLS_TREES, CLS_SHRUBS = 10, 20
CLS_GRASS, CLS_CROP, CLS_BUILT = 30, 40, 50
CLS_WATER, CLS_WETLAND = 80, 90

# FMI climate normals, southern Finland (Uusimaa) late-summer window.
# Used ONLY when the FMI WFS is unreachable after retries.
NORMALS_RAIN_14D_MM = 27.0
NORMALS_TMEAN_C = 14.2

# ---------------------------------------------------------------------------
# Grid geometry (equirectangular approximation is exact enough at 250 m)
# ---------------------------------------------------------------------------
_M_PER_DEG = 111_320.0
_SPAN_LAT = NORTH - SOUTH
_SPAN_LON = EAST - WEST
N_ROWS = int(round(_SPAN_LAT * _M_PER_DEG / CELL_M))          # -> 160
N_COLS = int(round(
    _SPAN_LON * _M_PER_DEG * math.cos(math.radians(CENTER_LAT)) / CELL_M
))                                                            # -> 160

_lat_edges = np.linspace(NORTH, SOUTH, N_ROWS + 1)
_lon_edges = np.linspace(WEST, EAST, N_COLS + 1)
_CELL_LATS = (_lat_edges[:-1] + _lat_edges[1:]) / 2.0
_CELL_LONS = (_lon_edges[:-1] + _lon_edges[1:]) / 2.0


class WorldCoverError(RuntimeError):
    """Raised when the satellite land-cover layer cannot be assembled."""


# ---------------------------------------------------------------------------
# Anonymous SAS token. Planetary Computer data is free and needs NO account or
# API key, but the Azure Blob endpoint answers *unsigned* reads with HTTP 409
# (PublicAccessNotPermitted). The token endpoint hands out a short-lived,
# read-only token to anyone who asks — an access grant, not authentication.
# ---------------------------------------------------------------------------
_SAS_TOKEN = None          # cached token string
_SAS_EXPIRY = 0.0          # token expiry as epoch seconds


def _get_sas_token() -> str:
    """Return a valid read-only SAS token, refreshing it when it nears expiry."""
    global _SAS_TOKEN, _SAS_EXPIRY
    if _SAS_TOKEN and time.time() < _SAS_EXPIRY - 300:      # 5 min safety margin
        return _SAS_TOKEN

    last_exc = None
    for attempt in range(3):
        try:
            resp = requests.get(
                SAS_TOKEN_URL,
                headers={"User-Agent": USER_AGENT},
                timeout=30,
            )
            resp.raise_for_status()
            body = resp.json()
            expiry = body.get("msft:expiry")
            _SAS_TOKEN = body["token"]
            _SAS_EXPIRY = (
                datetime.fromisoformat(expiry.replace("Z", "+00:00")).timestamp()
                if expiry
                else time.time() + 3000
            )
            logger.info("SAS token acquired (expires %s)", expiry)
            return _SAS_TOKEN
        except Exception as exc:
            last_exc = exc
            logger.warning("SAS token attempt %d failed: %s", attempt + 1, exc)
            time.sleep(1.5 * (attempt + 1))
    raise WorldCoverError(f"Could not obtain a SAS token: {last_exc}")


def _sign(href: str) -> str:
    """Append the anonymous read-only SAS token to a blob href."""
    sep = "&" if "?" in href else "?"
    return f"{href}{sep}{_get_sas_token()}"


def _version_key(version: str):
    try:
        return tuple(int(part) for part in str(version).split("."))
    except (ValueError, TypeError):
        return (0,)


def _latest_version_only(items):
    """Keep only the newest WorldCover product version for each tile.

    The collection serves 2020 (v1.0) and 2021 (v2.0) side by side, so a bbox
    search returns every 3-degree tile twice. Mosaicking both would double the
    download for no benefit — we only want the latest map.
    """
    best = {}
    for item in items:
        props = getattr(item, "properties", None) or {}
        tile = props.get("esa_worldcover:product_tile") or item.id
        version = props.get("esa_worldcover:product_version", "0")
        incumbent = best.get(tile)
        if incumbent is None or _version_key(version) > _version_key(
            (getattr(incumbent, "properties", None) or {}).get(
                "esa_worldcover:product_version", "0"
            )
        ):
            best[tile] = item
    chosen = list(best.values())
    if len(chosen) < len(items):
        logger.info(
            "Deduped WorldCover versions: %d -> %d items", len(items), len(chosen)
        )
    return chosen


# ---------------------------------------------------------------------------
# STEP 1 — ESA WorldCover land cover
# ---------------------------------------------------------------------------
def fetch_worldcover_grid() -> np.ndarray:
    """Mosaic WorldCover into a uint8 array of (N_ROWS*SUBPIX, N_COLS*SUBPIX).

    Each STAC item is opened with rasterio, the read window is clamped to the
    intersection of the item bounds and our bbox, and the block is resampled
    nearest-neighbour straight into 25 m pixels (out_shape == 10x grid res).
    """
    try:
        catalog = Client.open(STAC_URL)
        items = list(
            catalog.search(
                collections=[WORLDCOVER_COLLECTION],
                bbox=[WEST, SOUTH, EAST, NORTH],
            ).items()
        )
    except Exception as exc:                                # pragma: no cover
        raise WorldCoverError(f"STAC search failed: {exc}") from exc
    if not items:
        raise WorldCoverError("STAC returned no esa-worldcover items for bbox")
    # The collection returns each tile twice (2020 v1.0 + 2021 v2.0); keep
    # only the newest so each 3-degree tile is downloaded once.
    items = _latest_version_only(items)

    rows_pix, cols_pix = N_ROWS * SUBPIX, N_COLS * SUBPIX
    mosaic = np.zeros((rows_pix, cols_pix), dtype=np.uint8)   # 0 == nodata

    for item in items:
        # Clamp the item footprint to our bbox.
        w = max(item.bbox[0], WEST)
        s = max(item.bbox[1], SOUTH)
        e = min(item.bbox[2], EAST)
        n = min(item.bbox[3], NORTH)
        if w >= e or s >= n:
            continue
        asset = item.assets.get("map")
        if asset is None:
            continue
        try:
            with rasterio.open(_sign(asset.href)) as src:
                win = (
                    from_bounds(w, s, e, n, transform=src.transform)
                    .round_offsets()
                    .round_lengths()
                )
                if win.width < 1 or win.height < 1:
                    continue
                # Where this block lands in the target 25 m grid.
                c0 = max(0, int(round((w - WEST) / _SPAN_LON * cols_pix)))
                c1 = min(cols_pix, int(round((e - WEST) / _SPAN_LON * cols_pix)))
                r0 = max(0, int(round((NORTH - n) / _SPAN_LAT * rows_pix)))
                r1 = min(rows_pix, int(round((NORTH - s) / _SPAN_LAT * rows_pix)))
                if c1 <= c0 or r1 <= r0:
                    continue
                block = src.read(
                    1,
                    window=win,
                    out_shape=(r1 - r0, c1 - c0),
                    resampling=Resampling.nearest,
                    boundless=False,
                )
                mosaic[r0:r1, c0:c1] = block
            logger.info("WorldCover item %s mosaicked", item.id)
        except Exception as exc:
            logger.warning("WorldCover item %s failed: %s", item.id, exc)

    coverage = float((mosaic != 0).mean())
    if coverage < 0.5:
        raise WorldCoverError(
            f"WorldCover mosaic covers only {coverage:.0%} of the bbox"
        )
    logger.info(
        "WorldCover mosaic ready: %dx%d px @ ~25 m, coverage %.1f%%",
        rows_pix, cols_pix, coverage * 100,
    )
    return mosaic


def habitat_fractions(mosaic: np.ndarray):
    """Aggregate the 25 m mosaic into per-250 m-cell class fractions.

    Returns (forest_frac, water_frac, built_frac, valid_mask).
    """
    cells = mosaic.reshape(N_ROWS, SUBPIX, N_COLS, SUBPIX)
    forest_frac = np.isin(cells, (CLS_TREES, CLS_SHRUBS)).mean(axis=(1, 3))
    water_frac = np.isin(cells, (CLS_WATER, CLS_WETLAND)).mean(axis=(1, 3))
    built_frac = np.isin(cells, (CLS_CROP, CLS_BUILT)).mean(axis=(1, 3))
    cover_frac = (cells != 0).mean(axis=(1, 3))

    # HARD HABITAT MASK — a cell is valid only if it is mostly forest,
    # and essentially free of open water, wetland, cropland and buildings.
    valid = (
        (forest_frac >= 0.5)
        & (water_frac <= 0.1)
        & (built_frac <= 0.1)
        & (cover_frac >= 0.5)      # distrust cells that are mostly nodata
    )
    return forest_frac, water_frac, built_frac, valid


# ---------------------------------------------------------------------------
# STEP 2 — FMI weather (robust: no `place=`, expanding bbox, retries)
# ---------------------------------------------------------------------------
def get_weather() -> dict:
    """Live FMI observations, or clearly-labelled climate normals on failure."""
    try:
        weather = _fetch_fmi_weather()
        if weather["temp_14d"] is None:          # rain-only station
            weather["temp_14d"] = NORMALS_TMEAN_C
            weather["station"] += " (temp from climate normals)"
        weather["source"] = "live"
        return weather
    except Exception as exc:
        logger.warning("FMI failed (%s) — using climate normals", exc)
        return {
            "source": "fallback",
            "station": (
                "FMI unreachable — Finnish climate normals "
                "(southern Finland, late summer)"
            ),
            "rain_14d": NORMALS_RAIN_14D_MM,
            "temp_14d": NORMALS_TMEAN_C,
            "days_with_data": 0,
            "error": str(exc),
        }


def _fetch_fmi_weather() -> dict:
    last_exc: Exception = RuntimeError("no stations found")
    for bbox in FMI_BBOX_CHAIN:
        try:
            stations = _fmi_request(bbox)
        except Exception as exc:
            last_exc = exc
            logger.warning("FMI request failed for bbox %s: %s", bbox, exc)
            continue
        if not stations:
            logger.info("No FMI station inside %s — expanding search", bbox)
            continue
        try:
            summary = _summarise_stations(stations, bbox)
        except RuntimeError as exc:
            last_exc = exc
            continue
        logger.info(
            "FMI station %s: rain_14d=%.1f mm, temp_14d=%.1f C",
            summary["station"], summary["rain_14d"], summary["temp_14d"],
        )
        return summary
    raise RuntimeError(f"FMI WFS yielded no usable data: {last_exc}")


def _fmi_request(bbox) -> dict:
    """One WFS GetFeature call against a bbox, with 2 retries (30 s timeout)."""
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=21)
    params = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "getFeature",
        "storedquery_id": FMI_QUERY,
        "starttime": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "endtime": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bbox": f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}",
    }
    last_exc: Exception | None = None
    for attempt in range(3):                       # initial try + 2 retries
        try:
            resp = requests.get(
                FMI_WFS,
                params=params,
                headers={"User-Agent": USER_AGENT},
                timeout=30,
            )
            resp.raise_for_status()
            return _parse_fmi(resp.content)
        except Exception as exc:
            last_exc = exc
            logger.warning("FMI attempt %d failed: %s", attempt + 1, exc)
            time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"FMI WFS unreachable after retries: {last_exc}")


def _parse_fmi(xml_bytes: bytes) -> dict:
    """Defensively walk the BsWfs XML into
    {station_name: {"pos": str, "series": {param: {yyyy-mm-dd: value}}}}.
    """
    doc = xmltodict.parse(xml_bytes)
    root = doc.get("wfs:FeatureCollection") or {}
    members = root.get("wfs:member") or []
    if isinstance(members, dict):                  # single-member response
        members = [members]

    stations: dict = {}
    for member in members:
        el = member.get("BsWfs:BsWfsElement") if isinstance(member, dict) else None
        if not isinstance(el, dict):
            continue
        loc = el.get("BsWfs:Location") or {}
        point = loc.get("gml:Point") or {}
        pos = point.get("gml:pos")
        name = loc.get("gml:name") or "unknown"
        param = el.get("BsWfs:ParameterName")
        raw_val = el.get("BsWfs:ParameterValue")
        day = el.get("BsWfs:Time")
        if not (pos and param and day and raw_val is not None):
            continue
        text = str(raw_val).strip().upper()
        try:
            value = None if text in ("NAN", "") else float(text)
        except ValueError:
            value = None
        station = stations.setdefault(str(name), {"pos": str(pos), "series": {}})
        station["series"].setdefault(str(param), {})[str(day)[:10]] = value
    return stations


def _summarise_stations(stations: dict, bbox) -> dict:
    """Pick the station with the most non-null values; compute 14-day stats."""
    today = datetime.now(timezone.utc).date()
    cutoff = today - timedelta(days=14)

    def in_window(series: dict) -> dict:
        out = {}
        for day, val in series.items():
            if val is None:
                continue
            try:
                if datetime.strptime(day, "%Y-%m-%d").date() >= cutoff:
                    out[day] = val
            except ValueError:
                continue
        return out

    best_name, best_weight, best_rain, best_temp = None, -1, {}, {}
    for name, st in stations.items():
        series = st["series"]
        rain = in_window(_first_present(series, ("rrday", "PrecipitationAmount")))
        temp = in_window(_first_present(series, ("tmean", "Temperature")))
        if not temp:                               # synthesise from min/max
            tmin = in_window(series.get("tmin", {}))
            tmax = in_window(series.get("tmax", {}))
            temp = {
                d: (tmax[d] + tmin[d]) / 2.0 for d in set(tmax) & set(tmin)
            }
        weight = len(rain) + len(temp)             # most non-null values wins
        if weight > best_weight:
            best_name, best_weight, best_rain, best_temp = name, weight, rain, temp

    if best_name is None or best_weight <= 0:
        raise RuntimeError("FMI stations returned only empty series")

    return {
        "station": best_name,
        "bbox_used": ",".join(str(v) for v in bbox),
        "rain_14d": round(float(sum(best_rain.values())), 1),
        "temp_14d": (
            round(float(sum(best_temp.values())) / len(best_temp), 1)
            if best_temp else None
        ),
        "days_with_data": len(best_rain),
    }


def _first_present(series: dict, keys) -> dict:
    for key in keys:
        if series.get(key):
            return series[key]
    return {}


# ---------------------------------------------------------------------------
# STEP 3 — scoring
# ---------------------------------------------------------------------------
def rain_score(rain_mm: float) -> float:
    """0-40. Zero below 10 mm; ramps to 40; plateau 25-45 mm; >60 mm -> 25."""
    if rain_mm < 10.0:
        return 0.0
    if rain_mm < 25.0:
        return 40.0 * (rain_mm - 10.0) / 15.0
    if rain_mm <= 45.0:
        return 40.0
    if rain_mm <= 60.0:
        return 40.0 - 15.0 * (rain_mm - 45.0) / 15.0
    return 25.0


def temp_score(temp_c: float) -> float:
    """0-40. Gaussian centred on 16 C, sigma 3 C."""
    return 40.0 * math.exp(-((temp_c - 16.0) ** 2) / (2.0 * 3.0 ** 2))


def _jitter(row: int, col: int) -> float:
    """Deterministic hash jitter in [-3, +3] points.

    Same cell, same jitter, every run — the map looks organic but is fully
    reproducible (and never random coordinates).
    """
    digest = hashlib.md5(f"karkkila-v2:{row}:{col}".encode("utf-8")).digest()
    return (digest[0] / 255.0) * 6.0 - 3.0


# ---------------------------------------------------------------------------
# STEP 4 — assemble output
# ---------------------------------------------------------------------------
def run_pipeline() -> tuple:
    """Run everything.

    Returns:
        points   list of (lat, lon, score) — valid habitat cells ONLY
        habitat  GeoJSON Feature (MultiPolygon of valid 250 m cells) or None
        metadata dict {source, station, rain_14d, temp_14d, generated_at,
                       valid_cell_count, ...}

    Raises WorldCoverError if the land-cover layer cannot be built — the web
    layer must then render ZERO heat points. Never fall back to random dots.
    """
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    mosaic = fetch_worldcover_grid()                    # may raise
    forest_frac, _water, _built, valid = habitat_fractions(mosaic)
    weather = get_weather()

    base_rain = rain_score(weather["rain_14d"])
    base_temp = temp_score(weather["temp_14d"])

    points = []
    rows, cols = np.nonzero(valid)
    for r, c in zip(rows.tolist(), cols.tolist()):
        score = (
            base_rain
            + base_temp
            + 20.0 * float(forest_frac[r, c])           # forest density bonus
            + _jitter(int(r), int(c))                   # organic +/-3
        )
        score = max(0.0, min(100.0, score))
        if score < 0.5:
            continue
        points.append((
            round(float(_CELL_LATS[r]), 6),
            round(float(_CELL_LONS[c]), 6),
            round(score, 1),
        ))

    habitat = _valid_cells_geojson(valid)

    metadata = {
        "source": weather["source"],                    # "live" | "fallback"
        "station": weather["station"],
        "rain_14d": weather["rain_14d"],
        "temp_14d": weather["temp_14d"],
        "generated_at": generated_at,
        "valid_cell_count": int(valid.sum()),
        "grid": f"{N_ROWS}x{N_COLS} @ {int(CELL_M)} m",
        "bbox": [WEST, SOUTH, EAST, NORTH],
        "center": [CENTER_LAT, CENTER_LON],
        "score_components": {
            "rain": round(base_rain, 1),
            "temp": round(base_temp, 1),
            "forest_bonus_max": 20.0,
            "jitter": "deterministic md5, +/-3 points",
        },
    }
    logger.info(
        "Pipeline done: %d points over %d valid cells (source=%s)",
        len(points), metadata["valid_cell_count"], metadata["source"],
    )
    return points, habitat, metadata


def _valid_cells_geojson(valid: np.ndarray):
    """Valid cells as one MultiPolygon feature — plain dicts, no shapely."""
    dlat = _SPAN_LAT / N_ROWS
    dlon = _SPAN_LON / N_COLS
    rings = []
    for r, c in np.argwhere(valid).tolist():
        lon0 = round(WEST + c * dlon, 5)
        lon1 = round(lon0 + dlon, 5)
        lat1 = round(NORTH - r * dlat, 5)
        lat0 = round(lat1 - dlat, 5)
        rings.append([[
            [lon0, lat0], [lon1, lat0], [lon1, lat1], [lon0, lat1], [lon0, lat0],
        ]])
    if not rings:
        return None
    return {
        "type": "Feature",
        "properties": {"name": "valid-habitat-250m-cells"},
        "geometry": {"type": "MultiPolygon", "coordinates": rings},
    }


if __name__ == "__main__":                          # manual smoke test
    logging.basicConfig(level=logging.INFO)
    pts, _hab, meta = run_pipeline()
    print(meta)
    print(f"{len(pts)} scored points; sample: {pts[:5]}")
