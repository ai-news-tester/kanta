import { ReactNode, useEffect, useRef, useState } from "react";
import Ambient from "./components/Ambient";
import CodeBrowser from "./components/CodeBrowser";
import FlowDiagram from "./components/FlowDiagram";
import HeroGrid from "./components/HeroGrid";
import Reveal from "./components/Reveal";
import ScoreSim from "./components/ScoreSim";

/* ------------------------------ small hooks ----------------------------- */

function useInView<T extends HTMLElement>(threshold = 0.2) {
  const ref = useRef<T>(null);
  const [on, setOn] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const io = new IntersectionObserver(
      (e) => {
        if (e[0].isIntersecting) {
          setOn(true);
          io.disconnect();
        }
      },
      { threshold }
    );
    io.observe(el);
    return () => io.disconnect();
  }, [threshold]);
  return { ref, on };
}

function useCountUp(target: number, on: boolean, dur = 1400) {
  const [v, setV] = useState(0);
  useEffect(() => {
    if (!on) return;
    let raf = 0;
    const t0 = performance.now();
    const tick = (t: number) => {
      const p = Math.min(1, (t - t0) / dur);
      setV(target * (1 - Math.pow(1 - p, 3)));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [on, target, dur]);
  return v;
}

/* -------------------------------- chrome -------------------------------- */

function ScrollProgress() {
  const [p, setP] = useState(0);
  useEffect(() => {
    const f = () => {
      const el = document.documentElement;
      const max = el.scrollHeight - el.clientHeight;
      setP(max > 0 ? el.scrollTop / max : 0);
    };
    f();
    window.addEventListener("scroll", f, { passive: true });
    return () => window.removeEventListener("scroll", f);
  }, []);
  return (
    <div
      className="absolute bottom-[-1px] left-0 h-[2px] bg-gold transition-[width] duration-150 ease-out"
      style={{ width: `${p * 100}%` }}
    />
  );
}

function Logo() {
  return (
    <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden>
      <rect x="1" y="1" width="30" height="30" rx="7" fill="#13201a" stroke="#f0b13e" strokeOpacity="0.45" />
      <path d="M8 15c0-4.6 3.6-8 8-8s8 3.4 8 8c0 1-.8 1.6-1.8 1.6H9.8C8.8 16.6 8 16 8 15Z" fill="#f0b13e" />
      <rect x="13.6" y="17.5" width="4.8" height="8" rx="2" fill="#e8ead9" />
    </svg>
  );
}

function TopBar() {
  return (
    <header className="sticky top-0 z-50 border-b border-pine-700/70 bg-pine-950/90 backdrop-blur-sm">
      <div className="relative mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-3">
        <a href="#top" className="flex items-center gap-3">
          <Logo />
          <span>
            <span className="block font-display text-[13px] font-bold tracking-[0.18em] text-bone">
              KARKKILA // CANTHARELLUS
            </span>
            <span className="block font-code text-[10px] text-dim">
              raster pipeline v2.0 · 60.527°N 24.210°E
            </span>
          </span>
        </a>
        <nav className="hidden items-center gap-2 font-code text-[10px] md:flex">
          <span className="border border-pine-600 px-2 py-1 text-dim">ESA WORLDCOVER</span>
          <span className="border border-pine-600 px-2 py-1 text-dim">FMI WFS</span>
          <span className="border border-gold/60 bg-gold/10 px-2 py-1 font-medium text-gold">
            NO GEOPANDAS
          </span>
        </nav>
        <ScrollProgress />
      </div>
    </header>
  );
}

/* ------------------------------ section bits ---------------------------- */

function SectionHead({
  n,
  kicker,
  title,
  sub,
}: {
  n: string;
  kicker: string;
  title: ReactNode;
  sub?: string;
}) {
  return (
    <Reveal className="mb-8">
      <div className="mb-2 font-code text-[11px] tracking-[0.24em] text-gold">
        {n} // {kicker}
      </div>
      <h2 className="font-display text-3xl font-bold leading-tight text-bone sm:text-4xl">
        {title}
      </h2>
      {sub && <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-dim">{sub}</p>}
    </Reveal>
  );
}

function Stat({ target, label, suffix = "" }: { target: number; label: string; suffix?: string }) {
  const { ref, on } = useInView<HTMLDivElement>();
  const v = useCountUp(target, on);
  const shown =
    target >= 1000
      ? Math.round(v).toLocaleString("en-US").replace(/,/g, "\u2009")
      : String(Math.round(v));
  return (
    <div ref={ref} className="border-t-2 border-pine-600 pt-3 transition-colors duration-300 hover:border-gold">
      <div className="font-display text-3xl font-bold leading-none text-bone">
        {shown}
        {suffix && <span className="text-lg text-gold">{suffix}</span>}
      </div>
      <div className="mt-1.5 font-code text-[10px] tracking-[0.14em] text-faint">{label}</div>
    </div>
  );
}

/* --------------------------------- hero --------------------------------- */

function Hero() {
  return (
    <section className="mx-auto grid max-w-6xl items-center gap-10 px-5 pb-16 pt-12 lg:grid-cols-[1.02fr_1fr] lg:gap-12 lg:pt-16">
      <Reveal>
        <div className="mb-4 font-code text-[11px] tracking-[0.26em] text-gold">
          FIELD BUILD · UUSIMAA, FINLAND · 20 KM RADIUS
        </div>
        <h1 className="font-display text-[42px] font-bold leading-[1.04] text-bone sm:text-6xl">
          Chanterelle ground truth,
          <br />
          <span className="text-gold">read from orbit.</span>
        </h1>
        <p className="mt-5 max-w-xl text-[15.5px] leading-relaxed text-dim">
          Version 2 of the Karkkila foraging map throws out the vector stack that
          died on Render and goes pure raster: ESA WorldCover land cover windowed
          straight out of Planetary Computer, aggregated to a 160 × 160 grid of
          250 m cells, gated by a hard habitat mask and scored against live FMI
          weather. If a pixel is lake or rooftop, it can never become a dot.
        </p>
        <div className="mt-7 flex flex-wrap gap-3">
          <a
            href="#code"
            className="group border border-gold bg-gold/10 px-5 py-2.5 font-code text-[12px] font-medium tracking-[0.14em] text-gold transition-all duration-200 hover:bg-gold hover:text-pine-950"
          >
            OPEN THE FOUR FILES
            <span className="ml-2 inline-block transition-transform duration-200 group-hover:translate-y-0.5">
              ↓
            </span>
          </a>
          <a
            href="#deploy"
            className="border border-pine-600 px-5 py-2.5 font-code text-[12px] tracking-[0.14em] text-dim transition-all duration-200 hover:border-bone/60 hover:text-bone"
          >
            DEPLOY NOTES
          </a>
        </div>
        <div className="mt-10 grid grid-cols-2 gap-5 sm:grid-cols-4">
          <Stat target={25600} label="CELLS SCORED" />
          <Stat target={25} label="METRE SUB-PIXELS" suffix=" m" />
          <Stat target={6} label="HOUR MAP CACHE" suffix=" h" />
          <Stat target={8} label="PIP DEPS · NO GIS STACK" />
        </div>
      </Reveal>
      <Reveal delay={150}>
        <HeroGrid />
      </Reveal>
    </section>
  );
}

/* ------------------------------ swap ledger ------------------------------ */

const LEDGER = [
  {
    tag: "REMOVED",
    name: "geopandas + shapely",
    reason:
      "Render images ballooned with libgdal, GEOS and PROJ system libraries; cold starts crawled and builds broke on slim images.",
    after: "numpy boolean masking — the 25 m raster does the geometry for free",
  },
  {
    tag: "REMOVED",
    name: "overpy · OSM Overpass",
    reason:
      "Cloud egress IPs get HTTP 429 within minutes. Land-cover queries from Render simply never came back.",
    after: "ESA WorldCover via Planetary Computer STAC — free + account-less, reads signed with an anonymous read-only SAS token",
  },
  {
    tag: "REMOVED",
    name: "vector dissolve & joins",
    reason:
      "Slow, memory-hungry, and exactly what reshaping a 1600 × 1600 uint8 array already does natively.",
    after: "windowed rasterio reads + reshape(160,10,160,10).mean()",
  },
  {
    tag: "KEPT",
    name: "folium",
    reason:
      "Still the right renderer: CartoDB Positron base, HeatMap weights, GeoJson overlay — all self-contained HTML.",
    after: "now with prefer_canvas=True so the habitat MultiPolygon stays snappy",
  },
];

function SwapSection() {
  return (
    <section id="swap" className="mx-auto max-w-6xl px-5 py-16">
      <SectionHead
        n="01"
        kicker="SOURCE SWAP"
        title={
          <>
            Why v2 exists: <span className="text-gold">Render killed the vector stack.</span>
          </>
        }
        sub="Two failure modes forced the rewrite. Overpass rate-limits anything that isn't a residential IP, and GeoPandas drags an entire GIS toolchain into a container that only ever needed to average a few pixels. The ledger:"
      />
      <div className="space-y-3">
        {LEDGER.map((row, i) => (
          <Reveal key={row.name} delay={i * 70}>
            <div
              className={`group grid gap-3 border border-pine-700 bg-pine-900/70 p-4 transition-all duration-300 hover:translate-x-1 sm:grid-cols-[110px_1fr] sm:p-5 ${
                row.tag === "REMOVED" ? "hover:border-alert/50" : "hover:border-moss/50"
              }`}
            >
              <span
                className={`h-fit w-fit border px-2 py-1 font-code text-[10px] font-bold tracking-[0.18em] ${
                  row.tag === "REMOVED"
                    ? "border-alert/60 bg-alert/10 text-alert"
                    : "border-moss/60 bg-moss/10 text-moss"
                }`}
              >
                {row.tag}
              </span>
              <div>
                <div
                  className={`font-code text-[15px] font-medium ${
                    row.tag === "REMOVED" ? "text-bone/80 line-through decoration-alert/70 decoration-2" : "text-bone"
                  }`}
                >
                  {row.name}
                </div>
                <p className="mt-1 text-[13px] leading-relaxed text-dim">{row.reason}</p>
                <p className="mt-2 font-code text-[11.5px] text-moss">
                  <span className="text-faint">→ replaced by:</span> {row.after}
                </p>
              </div>
            </div>
          </Reveal>
        ))}
      </div>
    </section>
  );
}

/* -------------------------------- pipeline ------------------------------- */

function ModelSection() {
  return (
    <section id="model" className="mx-auto max-w-6xl px-5 py-16">
      <SectionHead
        n="03"
        kicker="THE MODEL"
        title={
          <>
            Four steps, one mask, <span className="text-gold">zero fabricated dots.</span>
          </>
        }
        sub="Everything downstream of the habitat mask can only score cells the satellite already approved. The sim below runs the identical formulas client-side — drag the sliders and watch a cell move through the model."
      />
      <Reveal>
        <FlowDiagram />
      </Reveal>
      <Reveal delay={120} className="mt-6">
        <ScoreSim />
      </Reveal>
    </section>
  );
}

/* --------------------------------- deploy -------------------------------- */

const SAMPLE_STATUS = `{
  "source": "live",
  "station": "Vihti Maasoja",
  "rain_14d": 31.4,
  "temp_14d": 13.8,
  "generated_at": "2026-05-27T06:12:44+00:00",
  "valid_cell_count": 9214,
  "grid": "160x160 @ 250 m",
  "cache_age_s": 1834
}`;

const RENDER_STEPS = [
  ["Push the four files", "pipeline.py, main.py, requirements.txt, Dockerfile — that is the entire repository."],
  ["Render → New → Web Service", "Point it at the repo. No build command, no start command needed."],
  ["Runtime: Docker", "Render detects the Dockerfile. python:3.11-slim + eight pip wheels; the only apt-get step adds libexpat1 + libgomp1 (~400 KB) that rasterio links against — no GDAL, GEOS or PROJ."],
  ["Done", "Render injects PORT=10000, matching the CMD. A startup thread builds the map in the background (~60 s) while /health answers probes instantly — visitors see an auto-refreshing spinner page until the map lands."],
] as const;

function DeploySection() {
  return (
    <section id="deploy" className="mx-auto max-w-6xl px-5 py-16">
      <SectionHead
        n="04"
        kicker="SHIP IT"
        title={
          <>
            Two endpoints, one port, <span className="text-gold">boring on purpose.</span>
          </>
        }
        sub="The service is deliberately thin: a cached folium page and a JSON status probe. First cold build is ~2–3 minutes (the rasterio wheel); every request after that is a memory hit until the 6-hour TTL expires."
      />
      <div className="grid gap-6 lg:grid-cols-2">
        <Reveal>
          <div className="space-y-4">
            {/* endpoints */}
            <div className="border border-pine-700 bg-pine-900/80 p-5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="border border-moss/60 bg-moss/10 px-2 py-0.5 font-code text-[10px] font-bold text-moss">
                  GET
                </span>
                <span className="font-code text-[15px] text-bone">/</span>
                <span className="ml-auto flex gap-1.5">
                  {["6 h rebuild loop", "spinner until ready"].map((c) => (
                    <span key={c} className="border border-pine-600 px-1.5 py-0.5 font-code text-[9px] text-dim">
                      {c}
                    </span>
                  ))}
                </span>
              </div>
              <p className="mt-2.5 text-[13px] leading-relaxed text-dim">
                Folium map — Positron base, green→yellow→orange→red HeatMap of cell
                scores, and the valid-habitat GeoJson at 0.2 opacity so you can
                verify the mask hugs real forest and skirts Vaskijärvi. Served from
                cache; on cold start the browser gets a CSS spinner page with a
                5-second meta-refresh until the build lands.
              </p>
            </div>
            <div className="border border-pine-700 bg-pine-900/80 p-5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="border border-moss/60 bg-moss/10 px-2 py-0.5 font-code text-[10px] font-bold text-moss">
                  GET|HEAD
                </span>
                <span className="font-code text-[15px] text-bone">/health</span>
                <span className="ml-auto border border-pine-600 px-1.5 py-0.5 font-code text-[9px] text-dim">
                  {"{\"status\": \"ok\"}"} · instant
                </span>
              </div>
              <p className="mt-2.5 text-[13px] leading-relaxed text-dim">
                Render's health-check target. Answers immediately even while the
                60-second pipeline build runs in the background thread — this is
                what broke the restart loop. Render's load balancer also probes
                <span className="font-code text-[11px] text-bone"> HEAD /</span>,
                so the root route accepts GET and HEAD alike (Starlette 405s
                HEAD on GET-only routes).
              </p>
            </div>
            <div className="border border-pine-700 bg-pine-900/80 p-5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="border border-moss/60 bg-moss/10 px-2 py-0.5 font-code text-[10px] font-bold text-moss">
                  GET
                </span>
                <span className="font-code text-[15px] text-bone">/api/status</span>
                <span className="ml-auto border border-pine-600 px-1.5 py-0.5 font-code text-[9px] text-dim">
                  JSON
                </span>
              </div>
              <p className="mt-2.5 text-[13px] leading-relaxed text-dim">
                Pipeline metadata: data source (live vs fallback), winning station,
                14-day rain and temperature, valid-cell count, cache age.
              </p>
              <pre className="code-scroll mt-3 overflow-auto border border-pine-700/80 bg-pine-950/70 p-3 font-code text-[11.5px] leading-relaxed text-moss">
                {SAMPLE_STATUS}
              </pre>
            </div>
          </div>
        </Reveal>

        <Reveal delay={120}>
          <div className="flex h-full flex-col gap-4">
            <div className="flex-1 border border-pine-700 bg-pine-900/80 p-5">
              <div className="mb-4 font-code text-[10px] tracking-[0.2em] text-faint">
                RENDER.COM — FOUR STEPS
              </div>
              <ol className="space-y-4">
                {RENDER_STEPS.map(([t, d], i) => (
                  <li key={t} className="flex gap-3">
                    <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center border border-gold/50 font-display text-[12px] font-bold text-gold">
                      {i + 1}
                    </span>
                    <span>
                      <span className="block font-code text-[13px] text-bone">{t}</span>
                      <span className="mt-0.5 block text-[12.5px] leading-relaxed text-dim">{d}</span>
                    </span>
                  </li>
                ))}
              </ol>
            </div>
            <div className="border border-pine-700 border-l-2 border-l-gold bg-pine-900/70 p-4">
              <p className="font-code text-[11.5px] leading-relaxed text-dim">
                <span className="text-gold">OPS NOTE —</span> a background thread
                rebuilds the map every 6 h; failed builds retry after 5 min, never
                wedging the cache. After a heavy rain front you can force fresh
                data by redeploying or waiting for the next cycle — and always
                point health checks at <span className="text-bone">/health</span>.
              </p>
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  );
}

/* ---------------------------------- app ---------------------------------- */

export default function App() {
  return (
    <div id="top" className="relative min-h-screen bg-pine-950 font-body text-bone antialiased">
      <Ambient />
      <div className="relative z-10">
        <TopBar />
        <main>
          <Hero />

          {/* divider strip */}
          <div className="border-y border-pine-700/60 bg-pine-900/40">
            <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-5 py-4 font-code text-[11px] tracking-[0.14em] text-faint">
              <span>WORLDCOVER 2021 · 10 M · CLASSES 10/20/30/40/50/80/90</span>
              <span className="hidden sm:inline">FMI DAILY SIMPLE · rrday · tmean</span>
              <span className="text-gold/80">KNUTH-HASH JITTER ±3 PTS · DETERMINISTIC</span>
            </div>
          </div>

          <SwapSection />

          <section id="code" className="mx-auto max-w-6xl px-5 py-16">
            <SectionHead
              n="02"
              kicker="THE DROP"
              title={
                <>
                  Four files. <span className="text-gold">Copy them, ship them.</span>
                </>
              }
              sub="The complete deployment package, exactly as it lives in this repository — rendered straight from the source files, not retyped. Copy individual files or download them; the code below is what runs."
            />
            <Reveal>
              <CodeBrowser />
            </Reveal>
          </section>

          <ModelSection />
          <DeploySection />
        </main>

        <footer className="border-t border-pine-700/70 bg-pine-950/80">
          <div className="mx-auto flex max-w-6xl flex-col gap-4 px-5 py-8 sm:flex-row sm:items-center sm:justify-between">
            <div className="font-code text-[11px] leading-relaxed text-faint">
              60.527°N 24.210°E · KARKKILA · RASTER PIPELINE v2.0
              <br />
              <span className="text-dim">
                No GeoPandas. No Shapely. No Overpass. No random dots — ever.
              </span>
            </div>
            <div className="flex flex-wrap gap-x-5 gap-y-2 font-code text-[11px]">
              <a
                href="https://planetarycomputer.microsoft.com/dataset/esa-worldcover"
                target="_blank"
                rel="noreferrer"
                className="text-dim transition-colors hover:text-gold"
              >
                ESA WorldCover
              </a>
              <a
                href="https://en.ilmatieteenlaitos.fi/open-data"
                target="_blank"
                rel="noreferrer"
                className="text-dim transition-colors hover:text-gold"
              >
                FMI open data
              </a>
              <a
                href="https://planetarycomputer.microsoft.com/docs/reference/stac/"
                target="_blank"
                rel="noreferrer"
                className="text-dim transition-colors hover:text-gold"
              >
                Planetary Computer STAC
              </a>
            </div>
          </div>
        </footer>
      </div>
    </div>
  );
}
