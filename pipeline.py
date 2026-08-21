"""
Karkkila chanterelle (Cantharellus cibarius) prediction pipeline — v2.1
========================================================================

Pure raster stack. No geopandas. No shapely. No overpy. No OSM Overpass.

STEP 1  Land cover   ESA WorldCover 10 m via the Microsoft Planetary Computer
                     STAC API. Asset hrefs are signed with an anonymous
                     read-only SAS token (free, no credentials — but unsigned
                     blob reads are rejected with HTTP 409).
                     Each tile is read WHOLE at ~50 m (nearest resampling) and
                     every pixel is splatted onto the global 250 m grid with
                     np.searchsorted + np.add.at. NO rasterio window math and
                     NO mosaic canvas — tile footprints can never leak into
                     the result.
                     HARD HABITAT MASK: forest_frac >= 0.5 AND
                     water_frac <= 0.1 AND built_frac <= 0.1 AND >= 8 source
                     pixels per cell -> dots on lakes and buildings are
                     structurally impossible. Degenerate output (a tile with
                     < 3 classes, or < 1% / > 90% of cells valid) raises, and
                     the web layer renders its red banner with ZERO points.
STEP 2  Weather      FMI open WFS daily observations. No `place=` parameter
                     (it breaks on cloud egress IPs); instead an expanding
                     bbox search with retries and a User-Agent header.
STEP 3  Scoring      rain (0-40) + temperature Gaussian (0-40) +
                     10 * forest_frac + edge bonus (0-16, peaks where the
                     forest fraction is ~0.5, i.e. along forest edges) +
                     deterministic multiplicative-hash jitter (+/-3) so the
                     map looks organic instead of gridded.
STEP 4  Output       list of (lat, lon, score) for valid cells only, plus a
                     metadata dict describing the data source.
"""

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

logger = logging.getLogger("karkkila.pipeline")

# ---------------------------------------------------------------------------
# Target area — Karkkila, Finland. 20 km radius box, ~160 x 160 cells.
# ---------------------------------------------------------------------------
CENTER_LAT, CENTER_LON = 60.527, 24.210
WEST, SOUTH, EAST, NORTH = 23.845, 60.347, 24.575, 60.707

CELL_M = 250.0        # scoring grid cell edge (metres)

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
# Global scoring grid: H rows x W columns of 250 m cells over the bbox.
# Edge arrays ASCEND west->east and south->north (searchsorted-friendly).
# ---------------------------------------------------------------------------
_M_PER_DEG = 111_320.0
_SPAN_LAT = NORTH - SOUTH
_SPAN_LON = EAST - WEST
H = int(round(_SPAN_LAT * _M_PER_DEG / CELL_M))                          # -> 160
W = int(round(
    _SPAN_LON * _M_PER_DEG * math.cos(math.radians(CENTER_LAT)) / CELL_M
))                                                                       # -> 160

lon_edges = np.linspace(WEST, EAST, W + 1)   # ascending
lat_edges = np.linspace(SOUTH, NORTH, H + 1)  # ascending


class WorldCoverError(RuntimeError):
    """Raised when the satellite land-cover layer cannot be assembled.

    main.py catches exactly this type to render the red failure banner with
    zero heat points — so degenerate-output guards raise it too (it *is* a
    RuntimeError, as the failure contract requires).
    """


# ---------------------------------------------------------------------------
# Planetary Computer access — anonymous read-only SAS token, no credentials
# ---------------------------------------------------------------------------
_SAS_TOKEN: dict = {"token": None, "expires_at": 0.0}


def _get_sas_token() -> str:
    """Fetch (and cache) an anonymous read-only SAS token for the collection.

    The data is free and needs no account, but Azure Blob rejects unsigned
    reads with HTTP 409 — this endpoint hands out short-lived tokens to
    anyone. Refreshed five minutes before `msft:expiry`.
    """
    now = time.time()
    if _SAS_TOKEN["token"] and _SAS_TOKEN["expires_at"] - 300.0 > now:
        return _SAS_TOKEN["token"]
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            resp = requests.get(
                SAS_TOKEN_URL,
                headers={"User-Agent": USER_AGENT},
                timeout=30,
            )
            resp.raise_for_status()
            payload = resp.json()
            _SAS_TOKEN["token"] = payload["token"]
            try:
                _SAS_TOKEN["expires_at"] = datetime.fromisoformat(
                    str(payload["msft:expiry"]).replace("Z", "+00:00")
                ).timestamp()
            except (KeyError, ValueError):
                _SAS_TOKEN["expires_at"] = now + 60 * 60
            logger.info("SAS token acquired (anonymous, read-only)")
            return _SAS_TOKEN["token"]
        except Exception as exc:
            last_exc = exc
            logger.warning("SAS token attempt %d failed: %s", attempt + 1, exc)
            time.sleep(2.0 * (attempt + 1))
    raise WorldCoverError(f"Could not obtain a SAS token: {last_exc}")


def _sign(href: str) -> str:
    """Append the read-only SAS token to a blob href (idempotent)."""
    if "sig=" in href:
        return href
    sep = "&" if "?" in href else "?"
    return f"{href}{sep}{_get_sas_token()}"


def _latest_version_only(items):
    """If a tile exists in several product versions, keep only the newest."""
    best: dict = {}
    for item in items:
        version = str(item.properties.get("esa_worldcover:product_version", "0"))
        tile = str(item.properties.get("esa_worldcover:product_tile", item.id))
        current = best.get(tile)
        if current is None or version > current[0]:
            best[tile] = (version, item)
    kept = [item for _version, item in best.values()]
    if len(kept) != len(items):
        logger.info(
            "Deduped WorldCover versions: %d -> %d items", len(items), len(kept)
        )
    return kept


# ---------------------------------------------------------------------------
# STEP 1 — ESA WorldCover land cover (searchsorted splat, no window math)
# ---------------------------------------------------------------------------
def fetch_worldcover_habitat():
    """Splat WorldCover pixels into per-cell class counts on the 250 m grid.

    For every intersecting tile (newest version preferred, 2021 ids first):
    read the ENTIRE raster at ~50 m pixels (no rasterio window), compute each
    pixel centre from the tile bbox, locate the owning 250 m cell with
    np.searchsorted, and accumulate class counts with np.add.at.

    Returns (forest_frac, water_frac, built_frac, valid_mask), each (H, W).
    Raises WorldCoverError if the layer cannot be assembled or the output
    fails a sanity check (degenerate land cover).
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

    # The collection serves each tile twice (2020 v1.0 + 2021 v2.0). Keep the
    # newest only, and prefer 2021 ids first if both somehow survive.
    items = _latest_version_only(items)
    items.sort(key=lambda it: 0 if "2021" in str(it.id) else 1)

    forest_counts = np.zeros((H, W), dtype=float)
    water_counts = np.zeros((H, W), dtype=float)
    built_counts = np.zeros((H, W), dtype=float)
    total_counts = np.zeros((H, W), dtype=float)

    for item in items:
        minlon, minlat, maxlon, maxlat = item.bbox
        # Only tiles whose bbox intersects ours.
        if max(minlon, WEST) >= min(maxlon, EAST) or max(minlat, SOUTH) >= min(
            maxlat, NORTH
        ):
            continue
        asset = item.assets.get("map")
        if asset is None:
            continue

        try:
            # Read the WHOLE tile at ~50 m pixels — deliberately no window.
            item_width_m = (maxlon - minlon) * _M_PER_DEG * math.cos(
                math.radians(0.5 * (minlat + maxlat))
            )
            item_height_m = (maxlat - minlat) * _M_PER_DEG
            out_rows = min(8000, max(1, int(item_height_m / 50.0)))
            out_cols = min(8000, max(1, int(item_width_m / 50.0)))
            with rasterio.open(_sign(asset.href)) as src:
                arr = src.read(
                    1,
                    out_shape=(out_rows, out_cols),
                    resampling=Resampling.nearest,
                )
        except Exception as exc:
            logger.warning("WorldCover item %s failed: %s", item.id, exc)
            continue

        # Sanity: a real tile over southern Finland mixes forest, open land,
        # water and built-up. A near-uniform tile means the read is broken.
        unique = np.unique(arr, return_counts=True)
        print("tile classes:", unique)
        if len(unique[0]) < 3:
            raise WorldCoverError("degenerate land cover")

        # Georeference: pixel centres straight from the tile bbox.
        lon_bounds = np.linspace(minlon, maxlon, arr.shape[1] + 1)
        lat_bounds = np.linspace(maxlat, minlat, arr.shape[0] + 1)
        pixel_lon_centers = 0.5 * (lon_bounds[:-1] + lon_bounds[1:])
        pixel_lat_centers = 0.5 * (lat_bounds[:-1] + lat_bounds[1:])

        # Which 250 m cell owns each pixel? searchsorted on ascending edges.
        ci = np.searchsorted(lon_edges, pixel_lon_centers) - 1
        ri = np.searchsorted(lat_edges, pixel_lat_centers) - 1
        ci_grid, ri_grid = np.meshgrid(ci, ri)
        flat_ci = ci_grid.ravel()
        flat_ri = ri_grid.ravel()
        valid = (flat_ci >= 0) & (flat_ci < W) & (flat_ri >= 0) & (flat_ri < H)

        af = arr.ravel()
        f = (af == CLS_TREES) | (af == CLS_SHRUBS)
        wat = (af == CLS_WATER) | (af == CLS_WETLAND)
        b = (af == CLS_CROP) | (af == CLS_BUILT)

        np.add.at(
            forest_counts, (flat_ri[valid], flat_ci[valid]), f[valid].astype(float)
        )
        np.add.at(
            water_counts, (flat_ri[valid], flat_ci[valid]), wat[valid].astype(float)
        )
        np.add.at(
            built_counts, (flat_ri[valid], flat_ci[valid]), b[valid].astype(float)
        )
        np.add.at(total_counts, (flat_ri[valid], flat_ci[valid]), 1.0)

        logger.info(
            "WorldCover item %s splatted (%d of %d px inside the bbox)",
            item.id, int(valid.sum()), valid.size,
        )

    # Fractions (0 where no pixel landed), then the hard habitat mask.
    covered = total_counts > 0
    safe_total = np.maximum(total_counts, 1.0)
    forest_frac = np.where(covered, forest_counts / safe_total, 0.0)
    water_frac = np.where(covered, water_counts / safe_total, 0.0)
    built_frac = np.where(covered, built_counts / safe_total, 0.0)

    valid_mask = (
        (total_counts >= 8)
        & (forest_frac >= 0.5)
        & (water_frac <= 0.1)
        & (built_frac <= 0.1)
    )
    valid_pct = 100.0 * float(valid_mask.sum()) / (H * W)
    print(
        f"habitat valid: {int(valid_mask.sum())} / {H * W} cells "
        f"({valid_pct:.1f}%)"
    )
    # Degenerate output guard: near-empty OR near-total masks both mean the
    # land cover cannot be trusted — fail loudly instead of plotting garbage.
    if valid_pct > 90.0 or valid_pct < 1.0:
        raise WorldCoverError("degenerate land cover")

    return forest_frac, water_frac, built_frac, valid_mask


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


def _jitter(row: int, col: int) -> int:
    """Deterministic jitter in [-3, +3] points (Knuth multiplicative hash).

    Same cell, same jitter, every run — the map looks organic but is fully
    reproducible (and never random coordinates).
    """
    return (int(row * W + col) * 2654435761 % 7) - 3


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

    Raises WorldCoverError if the land-cover layer cannot be built or fails a
    sanity check — the web layer must then render ZERO heat points. Never
    fall back to random dots.
    """
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    forest_frac, _water, _built, valid = fetch_worldcover_habitat()  # may raise
    weather = get_weather()

    base_rain = rain_score(weather["rain_14d"])
    base_temp = temp_score(weather["temp_14d"])

    # Spatial terms over the whole grid: forest density bonus plus an edge
    # bonus that peaks where forest_frac ~ 0.5 — i.e. along forest borders,
    # exactly where chanterelles fruit best.
    forest_bonus = 10.0 * forest_frac
    edge_bonus = np.clip(
        16.0 * forest_frac * (1.0 - forest_frac) * 4.0, 0.0, 16.0
    )
    spatial = forest_bonus + edge_bonus

    points = []
    for r, c in np.argwhere(valid).tolist():
        score = (
            base_rain
            + base_temp
            + float(spatial[r, c])
            + _jitter(int(r), int(c))
        )
        score = max(0.0, min(100.0, score))
        if score < 0.5:
            continue
        lat = 0.5 * (lat_edges[r] + lat_edges[r + 1])
        lon = 0.5 * (lon_edges[c] + lon_edges[c + 1])
        points.append((
            round(float(lat), 6),
            round(float(lon), 6),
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
        "grid": f"{H}x{W} @ {int(CELL_M)} m",
        "bbox": [WEST, SOUTH, EAST, NORTH],
        "center": [CENTER_LAT, CENTER_LON],
        "score_components": {
            "rain": round(base_rain, 1),
            "temp": round(base_temp, 1),
            "forest_bonus_max": 10.0,
            "edge_bonus_max": 16.0,
            "jitter": "knuth multiplicative hash, +/-3 points",
        },
    }

    scores = [p[2] for p in points]
    print(
        f"summary: valid cells={int(valid.sum())} | "
        f"scored points={len(points)} | "
        + (
            f"score min/mean/max="
            f"{min(scores):.1f}/{sum(scores) / len(scores):.1f}/{max(scores):.1f}"
            if scores
            else "no points scored"
        )
    )
    logger.info(
        "Pipeline done: %d points over %d valid cells (source=%s)",
        len(points), metadata["valid_cell_count"], metadata["source"],
    )
    return points, habitat, metadata


def _valid_cells_geojson(valid: np.ndarray):
    """Valid cells as one MultiPolygon feature — plain dicts, no shapely."""
    rings = []
    for r, c in np.argwhere(valid).tolist():
        lon0 = round(float(lon_edges[c]), 5)
        lon1 = round(float(lon_edges[c + 1]), 5)
        lat0 = round(float(lat_edges[r]), 5)
        lat1 = round(float(lat_edges[r + 1]), 5)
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
