import { useState } from "react";
import { Highlight, PrismTheme } from "prism-react-renderer";
import { DEPLOY_FILES } from "../data/files";

const codeTheme: PrismTheme = {
  plain: { color: "#d6e0cf", backgroundColor: "transparent" },
  styles: [
    {
      types: ["comment", "prolog", "doctype", "cdata"],
      style: { color: "#5f7263", fontStyle: "italic" },
    },
    { types: ["keyword", "tag", "operator"], style: { color: "#f0b13e" } },
    {
      types: ["string", "attr-value", "char", "url", "inserted"],
      style: { color: "#a9cf82" },
    },
    {
      types: ["function", "function-variable", "method"],
      style: { color: "#8fc7c0" },
    },
    {
      types: ["number", "boolean", "constant", "symbol", "deleted"],
      style: { color: "#e8926c" },
    },
    {
      types: ["class-name", "builtin", "maybe-class-name"],
      style: { color: "#ffd070" },
    },
    { types: ["punctuation"], style: { color: "#93a79a" } },
    {
      types: ["decorator", "annotation"],
      style: { color: "#b7c9a5", fontStyle: "italic" },
    },
    { types: ["property", "attr-name"], style: { color: "#c9d6b8" } },
  ],
};

function copyText(text: string): Promise<void> {
  if (navigator.clipboard?.writeText) {
    return navigator.clipboard.writeText(text).catch(() => fallbackCopy(text));
  }
  return Promise.resolve(fallbackCopy(text));
}
function fallbackCopy(text: string) {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  try {
    document.execCommand("copy");
  } finally {
    document.body.removeChild(ta);
  }
}

export default function CodeBrowser() {
  const [active, setActive] = useState(0);
  const [copied, setCopied] = useState(false);
  const file = DEPLOY_FILES[active];
  const loc = file.code.split("\n").length;
  const kb = (new Blob([file.code]).size / 1024).toFixed(1);

  const onCopy = () => {
    void copyText(file.code).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    });
  };

  const onDownload = () => {
    const blob = new Blob([file.code], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = file.name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 2000);
  };

  return (
    <div className="border border-pine-700 bg-pine-900/80">
      {/* tab bar */}
      <div className="flex flex-wrap items-stretch border-b border-pine-700 bg-pine-950/60">
        {DEPLOY_FILES.map((f, i) => (
          <button
            key={f.name}
            onClick={() => setActive(i)}
            className={`relative px-4 py-3 font-code text-[12px] transition-colors duration-200 sm:px-5 ${
              i === active
                ? "bg-pine-900 text-gold"
                : "text-dim hover:bg-pine-850 hover:text-bone"
            }`}
          >
            {f.name}
            <span
              className={`absolute inset-x-3 bottom-0 h-[2px] transition-all duration-300 ${
                i === active ? "bg-gold opacity-100" : "opacity-0"
              }`}
            />
          </button>
        ))}
        <div className="ml-auto hidden items-center gap-3 px-4 font-code text-[10px] text-faint md:flex">
          <span>{loc} LOC</span>
          <span>{kb} KB</span>
        </div>
      </div>

      {/* meta + actions */}
      <div className="flex flex-col gap-3 border-b border-pine-700/70 px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-5">
        <div className="min-w-0">
          <span className="mr-2 inline-block border border-moss/50 px-1.5 py-0.5 font-code text-[9px] font-medium tracking-[0.16em] text-moss">
            {file.role.toUpperCase()}
          </span>
          <span className="text-[13px] leading-snug text-dim">{file.note}</span>
        </div>
        <div className="flex shrink-0 gap-2">
          <button
            onClick={onCopy}
            className={`border px-3 py-1.5 font-code text-[11px] tracking-wider transition-all duration-200 ${
              copied
                ? "border-moss bg-moss/15 text-moss"
                : "border-pine-600 text-dim hover:border-gold hover:text-gold"
            }`}
          >
            {copied ? "COPIED ✓" : "COPY"}
          </button>
          <button
            onClick={onDownload}
            className="border border-gold/60 bg-gold/10 px-3 py-1.5 font-code text-[11px] tracking-wider text-gold transition-all duration-200 hover:bg-gold/20"
          >
            DOWNLOAD ↓
          </button>
        </div>
      </div>

      {/* code */}
      <div className="code-scroll max-h-[560px] overflow-auto">
        <Highlight theme={codeTheme} code={file.code.replace(/\n$/, "")} language={file.lang}>
          {({ tokens, getLineProps, getTokenProps }) => (
            <pre className="min-w-max px-0 py-4 font-code text-[12.5px] leading-[1.65]">
              {tokens.map((line, i) => (
                <div key={i} {...getLineProps({ line })} className="flex hover:bg-pine-850/70">
                  <span className="w-12 shrink-0 select-none pr-4 text-right text-faint/70">
                    {i + 1}
                  </span>
                  <span className="whitespace-pre pr-6">
                    {line.map((token, key) => (
                      <span key={key} {...getTokenProps({ token })} />
                    ))}
                  </span>
                </div>
              ))}
            </pre>
          )}
        </Highlight>
      </div>
    </div>
  );
}
