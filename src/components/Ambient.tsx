export default function Ambient() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
      {/* faint survey dot-grid */}
      <div
        className="absolute inset-0 opacity-40"
        style={{
          backgroundImage:
            "radial-gradient(rgba(143,191,106,0.10) 1px, transparent 1px)",
          backgroundSize: "26px 26px",
        }}
      />
      {/* chanterelle-gold glow, top-left */}
      <div
        className="absolute -left-48 -top-48 h-[46rem] w-[46rem] rounded-full blur-3xl"
        style={{
          background:
            "radial-gradient(circle, rgba(240,177,62,0.08), transparent 62%)",
        }}
      />
      {/* moss glow, bottom-right */}
      <div
        className="absolute -bottom-56 -right-40 h-[40rem] w-[40rem] rounded-full blur-3xl"
        style={{
          background:
            "radial-gradient(circle, rgba(143,191,106,0.07), transparent 60%)",
        }}
      />
      {/* topographic contour hints */}
      <svg
        className="absolute inset-0 h-full w-full"
        preserveAspectRatio="none"
        viewBox="0 0 1440 900"
        fill="none"
      >
        <g stroke="rgba(143,191,106,0.06)" strokeWidth="1">
          <path d="M-60 180 C 240 90, 420 260, 700 190 C 980 120, 1160 250, 1520 150" />
          <path d="M-60 220 C 240 130, 420 300, 700 230 C 980 160, 1160 290, 1520 190" />
          <path d="M-60 260 C 240 170, 420 340, 700 270 C 980 200, 1160 330, 1520 230" />
        </g>
        <g stroke="rgba(240,177,62,0.05)" strokeWidth="1">
          <path d="M-60 640 C 260 560, 480 720, 760 650 C 1040 580, 1220 720, 1520 620" />
          <path d="M-60 685 C 260 605, 480 765, 760 695 C 1040 625, 1220 765, 1520 665" />
          <path d="M-60 730 C 260 650, 480 810, 760 740 C 1040 670, 1220 810, 1520 710" />
        </g>
      </svg>
      {/* slow satellite beam */}
      <div
        className="beam absolute -inset-y-40 w-36 opacity-[0.05]"
        style={{
          background:
            "linear-gradient(90deg, transparent, #f0b13e 45%, #ffd070 50%, #f0b13e 55%, transparent)",
        }}
      />
    </div>
  );
}
