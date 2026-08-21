import { useMemo } from "react";

const N = 32;
const CELL = 15;
const PAD = 26;
const SIZE = PAD * 2 + N * CELL; // 532

function h2(x: number, y: number): number {
  const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
  return s - Math.floor(s);
}
function inLake(c: number, r: number): boolean {
  const e1 = ((c - 9.6) / 4.1) ** 2 + ((r - 20.4) / 6.2) ** 2;
  const e2 = ((c - 13.4) / 2.7) ** 2 + ((r - 26.2) / 2.5) ** 2;
  return e1 < 1 || e2 < 1;
}
function inTown(c: number, r: number): boolean {
  return ((c - 21.2) / 3.3) ** 2 + ((r - 11.8) / 2.8) ** 2 < 1;
}

interface CellRect {
  x: number;
  y: number;
  fill: string;
  stroke?: string;
}
interface Dot {
  x: number;
  y: number;
  r: number;
  delay: number;
}

export default function HeroGrid() {
  const { cells, dots, gridPath } = useMemo(() => {
    const cells: CellRect[] = [];
    const dots: Dot[] = [];
    for (let r = 0; r < N; r++) {
      for (let c = 0; c < N; c++) {
        const x = PAD + c * CELL;
        const y = PAD + r * CELL;
        if (inLake(c, r)) {
          cells.push({ x, y, fill: "rgba(127,180,201,0.22)" });
          continue;
        }
        if (inTown(c, r)) {
          cells.push({ x, y, fill: "rgba(158,168,175,0.16)" });
          continue;
        }
        const h = h2(c * 1.71 + 3, r * 2.33 + 7);
        if (h <= 0.36) continue; // open ground — no habitat
        const valid = h > 0.52;
        cells.push({
          x,
          y,
          fill: valid
            ? `rgba(64,192,87,${(0.16 + h * 0.2).toFixed(3)})`
            : `rgba(143,191,106,${(0.06 + h * 0.14).toFixed(3)})`,
          stroke: valid ? "rgba(64,192,87,0.4)" : undefined,
        });
        const dh = h2(c * 3.17 + 11, r * 5.71 + 5);
        if (valid && dh > 0.9) {
          dots.push({
            x: x + CELL / 2,
            y: y + CELL / 2,
            r: 2.2 + dh * 4.5,
            delay: (dh * 97) % 3.4,
          });
        }
      }
    }
    let d = "";
    for (let i = 0; i <= N; i++) {
      const p = PAD + i * CELL;
      d += `M${p} ${PAD}V${PAD + N * CELL}M${PAD} ${p}H${PAD + N * CELL}`;
    }
    return { cells, dots, gridPath: d };
  }, []);

  return (
    <div className="border border-pine-700 bg-pine-900/80 p-4 shadow-[0_24px_70px_-24px_rgba(0,0,0,0.7)] sm:p-5">
      {/* panel header */}
      <div className="mb-3 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 font-code text-[10px] tracking-wide text-dim">
          <span className="blink inline-block h-1.5 w-1.5 rounded-full bg-moss" />
          TILE PREVIEW · 23.845–24.575°E / 60.347–60.707°N
        </div>
        <div className="flex items-center gap-2">
          <svg width="16" height="16" viewBox="0 0 16 16" className="text-gold">
            <circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" strokeOpacity="0.35" />
            <circle cx="8" cy="8" r="3" fill="none" stroke="currentColor" strokeOpacity="0.2" />
            <g className="radar">
              <line x1="8" y1="8" x2="8" y2="1.5" stroke="currentColor" strokeWidth="1.4" />
            </g>
            <circle cx="8" cy="8" r="1" fill="currentColor" />
          </svg>
          <span className="border border-gold/50 px-1.5 py-0.5 font-code text-[9px] font-medium tracking-[0.18em] text-gold">
            SYNTHETIC
          </span>
        </div>
      </div>

      <svg
        viewBox={`0 0 ${SIZE} ${SIZE}`}
        className="block w-full"
        role="img"
        aria-label="Stylised Karkkila habitat grid with suitability heat dots"
      >
        <defs>
          <linearGradient id="scanGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="rgba(240,177,62,0)" />
            <stop offset="0.5" stopColor="rgba(240,177,62,0.26)" />
            <stop offset="1" stopColor="rgba(240,177,62,0)" />
          </linearGradient>
          <clipPath id="gridclip">
            <rect x={PAD} y={PAD} width={N * CELL} height={N * CELL} />
          </clipPath>
        </defs>

        <rect x={PAD} y={PAD} width={N * CELL} height={N * CELL} fill="#0d1712" />

        {cells.map((c, i) => (
          <rect
            key={i}
            x={c.x + 0.4}
            y={c.y + 0.4}
            width={CELL - 0.8}
            height={CELL - 0.8}
            fill={c.fill}
            stroke={c.stroke}
            strokeWidth={c.stroke ? 0.6 : 0}
          />
        ))}

        <path d={gridPath} stroke="#213628" strokeWidth="0.5" fill="none" opacity="0.7" />

        {/* scanline */}
        <g clipPath="url(#gridclip)">
          <rect
            className="animate-scan"
            x={PAD}
            y={PAD}
            width={N * CELL}
            height={64}
            fill="url(#scanGrad)"
          />
          {dots.map((d, i) => (
            <g key={i}>
              <circle
                className="heat-dot"
                cx={d.x}
                cy={d.y}
                r={d.r * 2.1}
                fill="rgba(240,177,62,0.14)"
                style={{ animationDelay: `${d.delay}s` }}
              />
              <circle
                className="heat-dot"
                cx={d.x}
                cy={d.y}
                r={d.r}
                fill="#f0b13e"
                style={{ animationDelay: `${d.delay}s` }}
              />
            </g>
          ))}
        </g>

        {/* centre crosshair */}
        <g stroke="#f0b13e" strokeWidth="1">
          <circle cx={SIZE / 2} cy={SIZE / 2} r="15" fill="none" strokeOpacity="0.8" />
          <line x1={SIZE / 2 - 24} y1={SIZE / 2} x2={SIZE / 2 - 9} y2={SIZE / 2} />
          <line x1={SIZE / 2 + 9} y1={SIZE / 2} x2={SIZE / 2 + 24} y2={SIZE / 2} />
          <line x1={SIZE / 2} y1={SIZE / 2 - 24} x2={SIZE / 2} y2={SIZE / 2 - 9} />
          <line x1={SIZE / 2} y1={SIZE / 2 + 9} x2={SIZE / 2} y2={SIZE / 2 + 24} />
        </g>
        <circle cx={SIZE / 2} cy={SIZE / 2} r="1.6" fill="#ffd070" />
        <text
          x={SIZE / 2 + 20}
          y={SIZE / 2 + 26}
          fill="#f0b13e"
          fontSize="8"
          fontFamily="IBM Plex Mono, monospace"
          opacity="0.9"
        >
          60.527N 24.210E
        </text>

        {/* place labels */}
        <text
          x={PAD + 9.6 * CELL}
          y={PAD + 16.6 * CELL}
          textAnchor="middle"
          fill="rgba(127,180,201,0.9)"
          fontSize="7.5"
          letterSpacing="2"
          fontFamily="IBM Plex Mono, monospace"
        >
          VASKIJÄRVI
        </text>
        <text
          x={PAD + 21.2 * CELL}
          y={PAD + 12.3 * CELL}
          textAnchor="middle"
          fill="#aab6ac"
          fontSize="8"
          letterSpacing="2.5"
          fontFamily="IBM Plex Mono, monospace"
        >
          KARKKILA
        </text>

        {/* bbox ticks */}
        <text x={PAD} y={PAD - 9} fill="#5c6e5f" fontSize="8" fontFamily="IBM Plex Mono, monospace">
          60.707°N · 23.845°E
        </text>
        <text
          x={SIZE - PAD}
          y={PAD - 9}
          textAnchor="end"
          fill="#5c6e5f"
          fontSize="8"
          fontFamily="IBM Plex Mono, monospace"
        >
          24.575°E
        </text>
        <text x={PAD} y={SIZE - PAD + 15} fill="#5c6e5f" fontSize="8" fontFamily="IBM Plex Mono, monospace">
          60.347°N · 20 km radius box
        </text>

        {/* corner brackets */}
        <g stroke="#f0b13e" strokeWidth="1.6" fill="none" opacity="0.85">
          <path d="M6 24V6h18" />
          <path d={`M${SIZE - 24} 6h18v18`} />
          <path d={`M${SIZE - 6} ${SIZE - 24}v18h-18`} />
          <path d={`M24 ${SIZE - 6}H6v-18`} />
        </g>
      </svg>

      {/* legend chips */}
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-pine-700/70 pt-3 font-code text-[10px] text-dim">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rounded-full bg-gold" /> suitability heat
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 border border-[#40c057] bg-[#40c057]/40" /> valid
          habitat cells
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 bg-skyx/50" /> water — masked
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 bg-[#9ea8af]/40" /> built-up — masked
        </span>
      </div>
    </div>
  );
}
