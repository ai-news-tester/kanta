"""
Karkkila chanterelle predictor — web layer (FastAPI + folium).

GET /            Folium map: CartoDB Positron + HeatMap (green->yellow->
                 orange->red) + semi-transparent green GeoJson of valid
                 habitat cells. Served from a 6-hour in-memory cache.
                 Append ?refresh=1 to force a rebuild.
GET /api/status  Pipeline metadata JSON (source, station, rain/temp, ...).

Failure contract: if ESA WorldCover is unreachable the map renders a red
banner and ZERO heat points. Random points are never fabricated.
"""

import html
import logging
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import folium
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from folium.plugins import HeatMap

import pipeline

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("karkkila.web")

CACHE_TTL_S = 6 * 3600                                  # 6-hour in-memory cache

HEAT_GRADIENT = {0.0: "#2f9e44", 0.4: "#ffe066", 0.7: "#ff922b", 1.0: "#e03131"}

_cache = {
    "html": None,
    "error_html": None,       # served while WorldCover is down, never pinned
    "meta": None,
    "built_at": 0.0,
}
_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Map construction
# ---------------------------------------------------------------------------
def build_map():
    """Run the pipeline and render the folium map. Returns (html, metadata)."""
    banner_html = ""
    try:
        points, habitat, meta = pipeline.run_pipeline()
    except pipeline.WorldCoverError as exc:
        logger.error("WorldCover unavailable: %s", exc)
        points, habitat = [], None
        meta = {
            "source": "error",
            "station": None,
            "rain_14d": None,
            "temp_14d": None,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "valid_cell_count": 0,
            "error": "satellite land cover unreachable",
        }
        banner_html = (
            '<div style="position:fixed;top:0;left:0;right:0;z-index:10001;'
            "background:#c92a2a;color:#fff;padding:12px 16px;text-align:center;"
            "font:600 14px/1.4 'Segoe UI',Arial,sans-serif;letter-spacing:.02em;"
            'box-shadow:0 2px 12px rgba(0,0,0,.35)">'
            "Satellite land cover service unreachable &mdash; retry later"
            "</div>"
        )

    m = folium.Map(
        location=[pipeline.CENTER_LAT, pipeline.CENTER_LON],
        zoom_start=11,
        tiles=None,
        control_scale=True,
        prefer_canvas=True,          # keeps the habitat MultiPolygon snappy
    )
    folium.TileLayer(
        tiles="https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png",
        attr=(
            '&copy; <a href="https://www.openstreetmap.org/copyright">'
            'OpenStreetMap</a> contributors &copy; '
            '<a href="https://carto.com/attributions">CARTO</a>'
        ),
        name="CartoDB Positron",
    ).add_to(m)

    # Semi-transparent green overlay of every valid 250 m habitat cell, so the
    # mask can be visually verified to hug real forest and skirt lakes/towns.
    if habitat is not None:
        folium.GeoJson(
            habitat,
            name="Valid habitat (250 m cells)",
            style_function=lambda _feat: {
                "color": "#2f9e44",
                "weight": 0.3,
                "opacity": 0.2,
                "fillColor": "#40c057",
                "fillOpacity": 0.2,
            },
        ).add_to(m)

    if points:
        HeatMap(
            [[lat, lon, score / 100.0] for lat, lon, score in points],
            name="Chanterelle suitability",
            gradient=HEAT_GRADIENT,
            radius=16,
            blur=20,
            max_zoom=14,
            min_opacity=0.25,
        ).add_to(m)

    folium.Marker(
        [pipeline.CENTER_LAT, pipeline.CENTER_LON],
        tooltip="Karkkila centre",
        icon=folium.Icon(color="darkgreen", icon="leaf", prefix="fa"),
    ).add_to(m)

    folium.LayerControl(collapsed=True).add_to(m)
    m.get_root().html.add_child(folium.Element(banner_html + _legend_html(meta)))
    return m._repr_html_(), meta


def _legend_html(meta: dict) -> str:
    source = str(meta.get("source", "unknown")).upper()
    badge_colour = {
        "LIVE": "#2f9e44", "FALLBACK": "#e8590c", "ERROR": "#c92a2a",
    }.get(source, "#495057")

    rain = meta.get("rain_14d")
    temp = meta.get("temp_14d")
    rain_s = f"{rain:.0f} mm" if isinstance(rain, (int, float)) else "n/a"
    temp_s = f"{temp:.1f} &deg;C" if isinstance(temp, (int, float)) else "n/a"
    station = html.escape(str(meta.get("station") or "&mdash;"))
    stamp = html.escape(str(meta.get("generated_at") or "&mdash;"))
    cells = meta.get("valid_cell_count", 0)

    return f"""
    <div style="position:fixed;bottom:26px;left:12px;z-index:10000;
      background:rgba(255,255,255,.94);border:1px solid #ced4da;border-radius:6px;
      padding:10px 12px;max-width:310px;color:#212529;
      font:12px/1.5 'Segoe UI',Arial,sans-serif;box-shadow:0 2px 10px rgba(0,0,0,.18)">
      <div style="font-weight:700;letter-spacing:.06em;font-size:11px">
        CHANTERELLE SUITABILITY 0&ndash;100
      </div>
      <div style="height:10px;margin:6px 0 2px;border-radius:3px;background:
        linear-gradient(to right,#2f9e44,#ffe066 40%,#ff922b 70%,#e03131)"></div>
      <div style="display:flex;justify-content:space-between;font-size:10px;color:#495057">
        <span>0</span><span>50</span><span>100</span>
      </div>
      <div style="margin-top:6px;border-top:1px solid #dee2e6;padding-top:6px;font-size:11px">
        <div><b style="color:{badge_colour}">{source}</b> &middot; {station}</div>
        <div>Rain 14 d: <b>{rain_s}</b> &middot; T mean 14 d: <b>{temp_s}</b></div>
        <div>{stamp} &middot; {cells} valid cells</div>
      </div>
    </div>"""


# ---------------------------------------------------------------------------
# 6-hour in-memory cache
# ---------------------------------------------------------------------------
def _ensure_cache(force: bool = False) -> None:
    now = time.time()
    fresh = (
        _cache["html"] is not None
        and now - _cache["built_at"] < CACHE_TTL_S
    )
    if not force and fresh:
        return
    with _lock:
        now = time.time()
        fresh = (
            _cache["html"] is not None
            and now - _cache["built_at"] < CACHE_TTL_S
        )
        if not force and fresh:
            return
        map_html, meta = build_map()
        if meta.get("source") == "error":
            # Serve the banner map, but do NOT pin it: the next request retries
            # the satellite fetch instead of caching the outage for 6 hours.
            _cache["error_html"] = map_html
            _cache["meta"] = meta
        else:
            _cache["html"] = map_html
            _cache["meta"] = meta
            _cache["built_at"] = now
            logger.info(
                "Map cache rebuilt (source=%s, %s valid cells)",
                meta.get("source"), meta.get("valid_cell_count"),
            )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Warm the cache in the background so the first visitor isn't blocked by
    # the WorldCover download.
    threading.Thread(target=_safe_warm, daemon=True, name="cache-warm").start()
    yield


app = FastAPI(
    title="Karkkila Chanterelle Predictor",
    version="2.0",
    description="Raster-only chanterelle habitat map: ESA WorldCover + FMI weather.",
    lifespan=lifespan,
)


def _safe_warm() -> None:
    try:
        _ensure_cache()
    except Exception:
        logger.exception("Background cache warm failed")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    force = request.query_params.get("refresh") == "1"
    try:
        _ensure_cache(force=force)
    except Exception:
        logger.exception("Map build failed")
    page = _cache.get("html") or _cache.get("error_html")
    if page is None:
        return HTMLResponse(
            "<h1 style='font-family:sans-serif;padding:2rem'>"
            "Pipeline initialising &mdash; retry in a moment.</h1>",
            status_code=503,
        )
    return HTMLResponse(page)


@app.get("/api/status")
def status():
    if _cache["meta"] is None:
        try:
            _ensure_cache()
        except Exception:
            logger.exception("Status build failed")
    if _cache["meta"] is None:
        return JSONResponse(
            {"source": "error", "error": "pipeline not ready"}, status_code=503
        )
    payload = dict(_cache["meta"])
    payload["cache_age_s"] = (
        int(time.time() - _cache["built_at"]) if _cache["built_at"] else None
    )
    return JSONResponse(payload)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=10000)
