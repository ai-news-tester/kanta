const STEPS = [
  {
    n: "01",
    title: "LAND COVER",
    chips: ["pystac-client", "rasterio", "searchsorted"],
    lines: [
      "STAC search esa-worldcover over the 20 km bbox",
      "whole-tile reads at ~50 m, nearest resampling",
      "np.searchsorted splat + np.add.at → cell fractions",
    ],
  },
  {
    n: "02",
    title: "HABITAT MASK",
    chips: ["boolean mask"],
    lines: [
      "forest_frac ≥ 0.5 · ≥ 8 source pixels",
      "water_frac ≤ 0.1 · built_frac ≤ 0.1",
      "lakes & towns become structurally empty",
    ],
  },
  {
    n: "03",
    title: "WEATHER",
    chips: ["FMI WFS", "xmltodict"],
    lines: [
      "daily simple query, 21-day window",
      "expanding bbox rings — never the place= param",
      "station with most non-null values wins",
    ],
  },
  {
    n: "04",
    title: "SCORING",
    chips: ["knuth hash"],
    lines: [
      "rain 0–40 · plateau 25–45 mm",
      "temp Gaussian μ16 σ3 → 0–40",
      "+ 10·forest_frac + edge bonus ≤16, ±3 jitter",
    ],
  },
];

export default function FlowDiagram() {
  return (
    <div>
      <div className="relative">
        {/* flowing connector */}
        <div className="absolute left-0 right-0 top-10 hidden h-[2px] md:block">
          <div className="dashline h-full w-full" />
        </div>
        <div className="grid gap-4 md:grid-cols-4">
          {STEPS.map((s, i) => (
            <div
              key={s.n}
              className="group relative z-10 border border-pine-700 bg-pine-900/90 p-4 transition-all duration-300 hover:-translate-y-1 hover:border-gold/50 hover:shadow-[0_16px_40px_-16px_rgba(240,177,62,0.25)]"
              style={{ transitionDelay: `${i * 20}ms` }}
            >
              <div className="mb-2 flex items-baseline justify-between">
                <span className="font-display text-4xl font-bold leading-none text-pine-600 transition-colors duration-300 group-hover:text-gold/40">
                  {s.n}
                </span>
                <span className="h-3 w-3 border border-pine-600 bg-pine-950 transition-colors duration-300 group-hover:border-gold group-hover:bg-gold/30" />
              </div>
              <div className="font-display text-sm font-bold tracking-[0.08em] text-bone">
                {s.title}
              </div>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {s.chips.map((c) => (
                  <span
                    key={c}
                    className="border border-pine-600/80 bg-pine-950/60 px-1.5 py-0.5 font-code text-[9px] text-moss"
                  >
                    {c}
                  </span>
                ))}
              </div>
              <ul className="mt-3 space-y-1.5">
                {s.lines.map((l) => (
                  <li key={l} className="flex gap-2 text-[12.5px] leading-snug text-dim">
                    <span className="mt-[7px] h-[3px] w-[3px] shrink-0 bg-gold/70" />
                    {l}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </div>

      {/* failure contract */}
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <div className="flex items-start gap-3 border border-pine-700 border-l-2 border-l-alert bg-pine-900/70 p-4">
          <span className="mt-0.5 font-code text-[10px] font-bold tracking-widest text-alert">
            FMI&nbsp;DOWN
          </span>
          <p className="text-[12.5px] leading-relaxed text-dim">
            Climate normals for southern Finland take over, and the map is
            explicitly labelled <span className="font-code text-[11px] text-bone">FALLBACK</span>{" "}
            in the legend and <span className="font-code text-[11px] text-bone">/api/status</span>.
            The habitat mask still applies.
          </p>
        </div>
        <div className="flex items-start gap-3 border border-pine-700 border-l-2 border-l-alert bg-pine-900/70 p-4">
          <span className="mt-0.5 font-code text-[10px] font-bold tracking-widest text-alert">
            WORLDCOVER&nbsp;DOWN
          </span>
          <p className="text-[12.5px] leading-relaxed text-dim">
            The exception propagates to the rebuild thread: traceback printed,
            <em> “Map generation failed, please try again later.”</em> served, retry
            in 5 min. Heat layer renders{" "}
            <span className="font-code text-[11px] text-bone">zero</span> points.
            Random dots are never fabricated.
          </p>
        </div>
      </div>
    </div>
  );
}
