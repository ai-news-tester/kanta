import { CSSProperties, useMemo, useState } from "react";

/* Exact mirrors of pipeline.py scoring functions */
function rainScore(mm: number): number {
  if (mm < 10) return 0;
  if (mm < 25) return (40 * (mm - 10)) / 15;
  if (mm <= 45) return 40;
  if (mm <= 60) return 40 - (15 * (mm - 45)) / 15;
  return 25;
}
function tempScore(t: number): number {
  return 40 * Math.exp(-((t - 16) ** 2) / (2 * 3 ** 2));
}

const W = 280;
const H = 132;
const PL = 32;
const PR = 10;
const PT = 12;
const PB = 24;

function curve(fn: (x: number) => number, x0: number, x1: number, yMax: number) {
  const X = (x: number) => PL + ((x - x0) / (x1 - x0)) * (W - PL - PR);
  const Y = (v: number) => PT + (1 - v / yMax) * (H - PT - PB);
  let d = "";
  const steps = 96;
  for (let i = 0; i <= steps; i++) {
    const x = x0 + ((x1 - x0) * i) / steps;
    d += `${i === 0 ? "M" : "L"}${X(x).toFixed(1)} ${Y(fn(x)).toFixed(1)}`;
  }
  return { d, X, Y };
}

function Slider(props: {
  label: string;
  unit: string;
  min: number;
  max: number;
  step: number;
  value: number;
  onChange: (v: number) => void;
  fmt?: (v: number) => string;
}) {
  const { label, unit, min, max, step, value, onChange, fmt } = props;
  const pct = ((value - min) / (max - min)) * 100;
  return (
    <label className="block">
      <div className="mb-1.5 flex items-baseline justify-between">
        <span className="font-code text-[11px] tracking-wider text-dim">{label}</span>
        <span className="font-display text-sm font-semibold text-bone">
          {fmt ? fmt(value) : value}
          <span className="ml-1 font-code text-[10px] font-normal text-faint">{unit}</span>
        </span>
      </div>
      <input
        type="range"
        className="sim-range w-full"
        min={min}
        max={max}
        step={step}
        value={value}
        style={{ "--fill": `${pct}%` } as CSSProperties}
        onChange={(e) => onChange(parseFloat(e.target.value))}
      />
    </label>
  );
}

function Bar({
  label,
  value,
  max,
  colour,
}: {
  label: string;
  value: number;
  max: number;
  colour: string;
}) {
  return (
    <div>
      <div className="mb-1 flex items-baseline justify-between font-code text-[11px]">
        <span className="tracking-wider text-dim">{label}</span>
        <span className="text-bone">
          {value.toFixed(1)}
          <span className="text-faint"> / {max}</span>
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded-sm bg-pine-700/70">
        <div
          className="h-full rounded-sm transition-all duration-500 ease-out"
          style={{ width: `${Math.min(100, (value / max) * 100)}%`, background: colour }}
        />
      </div>
    </div>
  );
}

export default function ScoreSim() {
  const [rain, setRain] = useState(32);
  const [temp, setTemp] = useState(15.5);
  const [forest, setForest] = useState(0.78);
  const [gateFail, setGateFail] = useState(false);

  const rs = rainScore(rain);
  const ts = tempScore(temp);
  const forestBonus = 10 * forest;
  const edgeBonus = Math.min(16, Math.max(0, 16 * forest * (1 - forest) * 4));
  const masked = gateFail || forest < 0.5;
  const total = masked
    ? 0
    : Math.max(0, Math.min(100, rs + ts + forestBonus + edgeBonus));

  const rating = masked
    ? "CELL MASKED — WATER / BUILT-UP. NO DOT RENDERED."
    : total >= 75
      ? "EXCELLENT FRUITING WINDOW — GO NOW"
      : total >= 55
        ? "GOOD — CHECK YOUR KNOWN SPOTS"
        : total >= 35
          ? "MODEST — SOUTH-FACING RIDGES ONLY"
          : "POOR — TOO DRY OR TOO COLD, WAIT A WEEK";

  const rainCurve = useMemo(() => curve(rainScore, 0, 80, 40), []);
  const tempCurve = useMemo(() => curve(tempScore, -2, 28, 40), []);

  return (
    <div className="border border-pine-700 bg-pine-900/80">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-pine-700 px-4 py-3 sm:px-5">
        <div className="flex items-center gap-2">
          <span className="font-display text-sm font-bold tracking-wide text-bone">
            SCORE SIMULATOR
          </span>
          <span className="border border-pine-600 px-1.5 py-0.5 font-code text-[9px] tracking-[0.16em] text-dim">
            SAME MATH AS pipeline.py
          </span>
        </div>
        <label className="flex cursor-pointer select-none items-center gap-2 font-code text-[11px] text-dim hover:text-bone">
          <input
            type="checkbox"
            checked={gateFail}
            onChange={(e) => setGateFail(e.target.checked)}
            className="h-3.5 w-3.5 accent-[#e2593a]"
          />
          cell fails habitat gate (water / built-up)
        </label>
      </div>

      <div className="grid gap-6 p-4 sm:p-5 lg:grid-cols-[1fr_1.15fr]">
        {/* inputs */}
        <div className="space-y-5">
          <Slider
            label="RAIN — LAST 14 DAYS"
            unit="mm"
            min={0}
            max={80}
            step={0.5}
            value={rain}
            onChange={setRain}
          />
          <Slider
            label="MEAN TEMPERATURE — 14 DAYS"
            unit="°C"
            min={-2}
            max={28}
            step={0.5}
            value={temp}
            onChange={setTemp}
            fmt={(v) => v.toFixed(1)}
          />
          <Slider
            label="FOREST DENSITY OF CELL"
            unit="frac"
            min={0}
            max={1}
            step={0.01}
            value={forest}
            onChange={setForest}
            fmt={(v) => v.toFixed(2)}
          />

          <div className="border-t border-pine-700/70 pt-4">
            <div className="mb-2 font-code text-[10px] tracking-[0.16em] text-faint">
              HABITAT GATE
            </div>
            <div className="flex flex-wrap gap-2 font-code text-[10px]">
              {[
                { ok: forest >= 0.5 && !gateFail, label: "forest_frac ≥ 0.5" },
                { ok: !gateFail, label: "water_frac ≤ 0.1" },
                { ok: !gateFail, label: "built_frac ≤ 0.1" },
                { ok: !gateFail, label: "total_counts ≥ 8 px" },
              ].map((g) => (
                <span
                  key={g.label}
                  className={`border px-2 py-1 transition-colors duration-300 ${
                    g.ok
                      ? "border-moss/60 bg-moss/10 text-moss"
                      : "border-alert/70 bg-alert/10 text-alert"
                  }`}
                >
                  {g.ok ? "PASS" : "FAIL"} · {g.label}
                </span>
              ))}
            </div>
            <p className="mt-3 text-[12px] leading-relaxed text-faint">
              On the server a deterministic jitter of ±3 points is added per
              cell — <span className="font-code text-[11px] text-dim">(cell_idx · 2654435761) mod 7 − 3</span>{" "}
              — same cell, same jitter, every run.
            </p>
          </div>
        </div>

        {/* outputs */}
        <div className="flex flex-col gap-5">
          <div className="flex items-end justify-between gap-4 border border-pine-700/80 bg-pine-950/60 px-4 py-3">
            <div>
              <div className="font-code text-[10px] tracking-[0.16em] text-faint">
                CELL SCORE
              </div>
              <div
                className={`font-display text-5xl font-bold leading-none transition-colors duration-300 ${
                  masked ? "text-alert" : total >= 55 ? "text-goldbright" : "text-bone"
                }`}
              >
                {Math.round(total)}
                <span className="text-lg font-medium text-faint"> /100</span>
              </div>
            </div>
            <div
              className={`max-w-[200px] text-right font-code text-[10px] leading-relaxed tracking-wide transition-colors duration-300 ${
                masked ? "text-alert" : "text-moss"
              }`}
            >
              {rating}
            </div>
          </div>

          <div className="space-y-3">
            <Bar label="RAIN SCORE" value={masked ? 0 : rs} max={40} colour="#7fb4c9" />
            <Bar label="TEMPERATURE SCORE" value={masked ? 0 : ts} max={40} colour="#f0b13e" />
            <Bar
              label="FOREST DENSITY BONUS"
              value={masked ? 0 : forestBonus}
              max={10}
              colour="#8fbf6a"
            />
            <Bar
              label="FOREST-EDGE BONUS"
              value={masked ? 0 : edgeBonus}
              max={16}
              colour="#ffd070"
            />
          </div>

          {/* response curves */}
          <div className="grid gap-4 sm:grid-cols-2">
            <svg viewBox={`0 0 ${W} ${H}`} className="w-full border border-pine-700/70 bg-pine-950/50">
              <path d={rainCurve.d} fill="none" stroke="#7fb4c9" strokeWidth="1.8" />
              <line x1={PL} y1={H - PB} x2={W - PR} y2={H - PB} stroke="#213628" />
              <line
                x1={rainCurve.X(rain)}
                y1={PT}
                x2={rainCurve.X(rain)}
                y2={H - PB}
                stroke="#f0b13e"
                strokeOpacity="0.4"
                strokeDasharray="3 3"
              />
              <circle cx={rainCurve.X(rain)} cy={rainCurve.Y(rainScore(rain))} r="4" fill="#f0b13e" />
              {[0, 10, 25, 45, 60, 80].map((t) => (
                <text
                  key={t}
                  x={rainCurve.X(t)}
                  y={H - 8}
                  textAnchor="middle"
                  fontSize="8"
                  fill="#5c6e5f"
                  fontFamily="IBM Plex Mono, monospace"
                >
                  {t}
                </text>
              ))}
              <text x={6} y={rainCurve.Y(40) + 3} fontSize="8" fill="#5c6e5f" fontFamily="IBM Plex Mono, monospace">
                40
              </text>
              <text x={W - PR} y={10} textAnchor="end" fontSize="8.5" fill="#7fb4c9" fontFamily="IBM Plex Mono, monospace">
                rain → pts
              </text>
            </svg>

            <svg viewBox={`0 0 ${W} ${H}`} className="w-full border border-pine-700/70 bg-pine-950/50">
              <path d={tempCurve.d} fill="none" stroke="#f0b13e" strokeWidth="1.8" />
              <line x1={PL} y1={H - PB} x2={W - PR} y2={H - PB} stroke="#213628" />
              <line
                x1={tempCurve.X(temp)}
                y1={PT}
                x2={tempCurve.X(temp)}
                y2={H - PB}
                stroke="#f0b13e"
                strokeOpacity="0.4"
                strokeDasharray="3 3"
              />
              <circle cx={tempCurve.X(temp)} cy={tempCurve.Y(tempScore(temp))} r="4" fill="#ffd070" />
              {[-2, 0, 10, 16, 20, 28].map((t) => (
                <text
                  key={t}
                  x={tempCurve.X(t)}
                  y={H - 8}
                  textAnchor="middle"
                  fontSize="8"
                  fill="#5c6e5f"
                  fontFamily="IBM Plex Mono, monospace"
                >
                  {t}°
                </text>
              ))}
              <text x={6} y={tempCurve.Y(40) + 3} fontSize="8" fill="#5c6e5f" fontFamily="IBM Plex Mono, monospace">
                40
              </text>
              <text x={W - PR} y={10} textAnchor="end" fontSize="8.5" fill="#f0b13e" fontFamily="IBM Plex Mono, monospace">
                Gaussian μ16 σ3
              </text>
            </svg>
          </div>
        </div>
      </div>
    </div>
  );
}
