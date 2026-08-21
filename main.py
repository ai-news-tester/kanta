"""
Karkkila chanterelle habitat map — FastAPI service (v2.2)
==========================================================

Cold-start-safe architecture for Render.com. Map generation (WorldCover
download + folium render) takes ~60 s, so it must never sit on the request
path and must never block Render's health probes — that is what caused the
restart loop.

Endpoints
---------
GET|HEAD /health    Instant {"status": "ok"}. Point Render's health check
                    here; it never touches the pipeline, so probes succeed
                    even mid-build.
GET /               The cached map (global CACHED_MAP_HTML). While the first
                    build is still running it returns a light loading page
                    with a CSS spinner and <meta http-equiv="refresh"
                    content="5">, so the browser polls until the map lands.
GET /api/status     Metadata for whatever is currently cached.

Lifecycle
---------
On startup a daemon thread builds the map, sleeps 6 hours, builds again —
forever. If a build throws: the traceback is printed, the cache is set to a
"Map generation failed" page, and the next attempt comes after 5 minutes
instead of 6 hours.

pipeline.py and the Dockerfile are intentionally untouched.
"""

import threading
import time
import traceback
from datetime import datetime, timezone

import folium
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from folium.plugins import HeatMap

import pipeline

# ---------------------------------------------------------------------------
# Cache + tuning
# ---------------------------------------------------------------------------
REBUILD_INTERVAL_S = 6 * 60 * 60     # healthy builds repeat every 6 hours
FAILURE_RETRY_S = 5 * 60             # failed builds retry after 5 minutes

# Written by the single refresh thread, read by request handlers. No lock is
# needed: in CPython the reference assignment is atomic under the GIL, so a
# reader sees either the old page or the new one — never a torn string.
CACHED_MAP_HTML: str | None = None
CACHED_MAP_META: dict | None = None

# Green -> yellow -> orange -> red suitability gradient.
HEAT_GRADIENT = {0.0: "#40c057", 0.35: "#ffd43b", 0.65: "#ff922b", 1.0: "#e03131"}

# ---------------------------------------------------------------------------
# Static pages
# ---------------------------------------------------------------------------
LOADING_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="5">
<title>Karkkila chanterelle map — building</title>
<style>
  html, body { height: 100%; margin: 0; }
  body {
    display: flex; align-items: center; justify-content: center;
    background: #0f1a13; color: #e8ead9; text-align: center;
    font: 14px/1.6 'Segoe UI', Arial, sans-serif;
  }
  .spinner {
    width: 54px; height: 54px; margin: 0 auto 18px;
    border: 4px solid rgba(240, 177, 62, 0.25);
    border-top-color: #f0b13e;
    border-radius: 50%;
    animation: spin 0.9s linear infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  h1 { font-size: 16px; letter-spacing: 0.04em; margin: 0 0 6px; }
  p  { margin: 0; color: #8b9a8c; font-size: 13px; max-width: 34em; }
</style>
</head>
<body>
  <div>
    <div class="spinner" aria-hidden="true"></div>
    <h1>Building the habitat map&hellip;</h1>
    <p>Downloading ESA WorldCover tiles and FMI weather. The first build
       takes about a minute &mdash; this page refreshes itself.</p>
  </div>
</body>
</html>
"""

ERROR_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="30">
<title>Karkkila chanterelle map — unavailable</title>
<style>
  html, body { height: 100%; margin: 0; }
  body {
    display: flex; align-items: center; justify-content: center;
    background: #0f1a13; color: #e8ead9; text-align: center;
    font: 14px/1.6 'Segoe UI', Arial, sans-serif;
  }
  h1 { color: #e2593a; font-size: 16px; letter-spacing: 0.04em; margin: 0 0 6px; }
  p  { margin: 0; color: #8b9a8c; font-size: 13px; max-width: 34em; }
</style>
</head>
<body>
  <div>
    <h1>Map generation failed, please try again later.</h1>
    <p>The satellite or weather service did not answer. A rebuild is already
       scheduled &mdash; this page retries on its own.</p>
  </div>
</body>
</html>
"""

app = FastAPI(
    title="Karkkila Chanterelle Map",
    version="2.2",
    description="Raster-only habitat map: ESA WorldCover + FMI weather.",
)


# ---------------------------------------------------------------------------
# Map construction (runs ONLY in the background thread)
# ---------------------------------------------------------------------------
def build_map() -> tuple[str, dict]:
    """Run the raster pipeline and render the folium map.

    Returns (html, metadata). Exceptions are deliberately allowed to
    propagate: the refresh thread owns error handling (traceback + failure
    page + quick retry), so a dead satellite service can never wedge a
    request handler.
    """
    points, habitat, meta = pipeline.run_pipeline()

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

    # Semi-transparent green overlay of every valid 250 m habitat cell, so
    # the mask can be visually verified to hug real forest and skirt lakes.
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
            radius=10,
            blur=12,
            max_zoom=14,
            min_opacity=0.25,
        ).add_to(m)

    folium.Marker(
        [pipeline.CENTER_LAT, pipeline.CENTER_LON],
        tooltip="Karkkila centre",
        icon=folium.Icon(color="darkgreen", icon="leaf", prefix="fa"),
    ).add_to(m)

    folium.LayerControl(collapsed=True).add_to(m)
    m.get_root().html.add_child(folium.Element(_legend_html(meta)))
    return m._repr_html_(), meta


def _legend_html(meta: dict) -> str:
    """Bottom-left legend: gradient scale + data-source line."""
    source = str(meta.get("source", "unknown")).upper()
    badge_colour = {
        "LIVE": "#2f9e44", "FALLBACK": "#e8590c", "ERROR": "#c92a2a",
    }.get(source, "#495057")

    rain = meta.get("rain_14d")
    temp = meta.get("temp_14d")
    rain_s = f"{rain:.0f} mm" if isinstance(rain, (int, float)) else "n/a"
    temp_s = f"{temp:.1f} &deg;C" if isinstance(temp, (int, float)) else "n/a"
    station = meta.get("station") or "n/a"
    generated = meta.get("generated_at") or "n/a"

    return f"""
    <div style="position:fixed;bottom:24px;left:10px;z-index:10000;
                background:rgba(255,255,255,0.92);padding:10px 12px;
                border-radius:6px;box-shadow:0 1px 8px rgba(0,0,0,0.25);
                font:11px/1.5 'Segoe UI',Arial,sans-serif;color:#212529;
                max-width:280px">
      <div style="font-weight:700;margin-bottom:4px">
        Chanterelle suitability
        <span style="background:{badge_colour};color:#fff;padding:1px 6px;
                     border-radius:3px;font-size:10px;margin-left:6px">
          {source}
        </span>
      </div>
      <div style="height:8px;border-radius:4px;margin:4px 0 2px;
                  background:linear-gradient(90deg,#40c057,#ffd43b,#ff922b,#e03131)">
      </div>
      <div style="display:flex;justify-content:space-between;color:#868e96;
                  font-size:10px;margin-bottom:6px">
        <span>poor</span><span>excellent</span>
      </div>
      <div style="border-top:1px solid #dee2e6;padding-top:6px;color:#495057">
        Station: {station}<br>
        Rain 14 d: <b>{rain_s}</b> &middot; Temp 14 d: <b>{temp_s}</b><br>
        Generated: {generated}
      </div>
    </div>
    """


# ---------------------------------------------------------------------------
# Background pipeline: build -> sleep 6 h -> build, forever
# ---------------------------------------------------------------------------
def _map_refresh_loop() -> None:
    """Endless rebuild loop. Never raises; never exits."""
    global CACHED_MAP_HTML, CACHED_MAP_META
    while True:
        try:
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            print(f"[map-refresh] building map at {stamp} UTC", flush=True)
            html, meta = build_map()
            CACHED_MAP_HTML = html
            CACHED_MAP_META = meta
            wait_s = REBUILD_INTERVAL_S
            print(
                f"[map-refresh] build ok — {meta.get('valid_cell_count')} "
                f"valid cells (source={meta.get('source')}); "
                f"next build in 6 h",
                flush=True,
            )
        except Exception:
            # Requirement 5: catch, print the traceback, serve the failure
            # page — and retry in 5 minutes rather than waiting 6 hours.
            traceback.print_exc()
            CACHED_MAP_HTML = ERROR_HTML
            CACHED_MAP_META = {
                "source": "error",
                "station": None,
                "rain_14d": None,
                "temp_14d": None,
                "generated_at": datetime.now(timezone.utc).isoformat(
                    timespec="seconds"
                ),
                "valid_cell_count": 0,
                "error": "map generation failed — retry scheduled",
            }
            wait_s = FAILURE_RETRY_S
            print(
                f"[map-refresh] build failed; serving failure page, "
                f"retry in {FAILURE_RETRY_S // 60} min",
                flush=True,
            )
        time.sleep(wait_s)


@app.on_event("startup")
def _start_map_refresh_thread() -> None:
    """Kick the pipeline off at boot, off the request path."""
    threading.Thread(
        target=_map_refresh_loop, daemon=True, name="map-refresh"
    ).start()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.api_route("/health", methods=["GET", "HEAD"])
def health() -> dict:
    """Render health-check target. Instant, allocation-free, always 200."""
    return {"status": "ok"}


# NOTE: Render's load balancer probes "/" with HEAD on every plan, on top of
# the configured /health check. Starlette does NOT auto-allow HEAD on GET
# routes (it would answer 405 and the instance gets marked unhealthy), so the
# root route must explicitly accept both methods.
@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse)
def index() -> HTMLResponse:
    """Cached map, or the auto-refreshing loading page on first boot."""
    html = CACHED_MAP_HTML
    if html is None:
        return HTMLResponse(LOADING_HTML)
    return HTMLResponse(html)


@app.get("/api/status")
def status() -> JSONResponse:
    """Metadata for the currently cached build (or the build-in-progress)."""
    meta = CACHED_MAP_META
    if meta is None:
        meta = {
            "source": "building",
            "station": None,
            "rain_14d": None,
            "temp_14d": None,
            "generated_at": None,
            "valid_cell_count": 0,
            "state": "first build still running",
        }
    return JSONResponse(meta)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=10000)
