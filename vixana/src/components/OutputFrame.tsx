import { useEffect, useMemo, useRef, useState } from "react";

/**
 * Rich notebook output (HTML, SVG) in a sandboxed iframe. The frame has `allow-scripts` but NOT `allow-same-origin`,
 * so anything inside runs in an opaque origin: it cannot read the Studio's storage or cookies, call the API with
 * the session, or open the kernel websocket (the server refuses origin "null"). The content is also sanitised
 * before it is placed in the frame. The frame reports its height to the page with postMessage.
 */
const CSS_VARS = ["--canvas", "--text", "--text-2", "--line", "--line-strong", "--font", "--mono"];

function themeCss(): string {
  const style = getComputedStyle(document.documentElement);
  const vars = CSS_VARS.map((v) => `${v}:${style.getPropertyValue(v)}`).join(";");
  return `:root{${vars}}html,body{margin:0;background:transparent;color:var(--text);font:13px/1.5 var(--font)}
table{border-collapse:collapse;border:0;font-variant-numeric:tabular-nums}th,td{padding:4px 12px;border:0;
border-bottom:1px solid var(--line);text-align:right}th{color:var(--text-2);font-weight:500}
thead th{border-bottom-color:var(--line-strong)}a{color:inherit}img,svg{max-width:100%}`;
}

export function OutputFrame({ html }: { html: string }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [height, setHeight] = useState(40);
  const token = useMemo(() => Math.random().toString(36).slice(2), []);
  const doc = useMemo(
    () =>
      `<!doctype html><html><head><meta charset="utf-8"><style>${themeCss()}</style></head><body>${html}` +
      `<script>(function(){var t=${JSON.stringify(token)};function s(){parent.postMessage({vixanaFrame:t,` +
      `h:document.documentElement.scrollHeight},"*")}new ResizeObserver(s).observe(document.body);s()})()</script>` +
      `</body></html>`,
    [html, token],
  );

  useEffect(() => {
    const onMessage = (e: MessageEvent) => {
      if (e.source !== frame.current?.contentWindow) return;
      const d = e.data as { vixanaFrame?: string; h?: number };
      if (d?.vixanaFrame === token && typeof d.h === "number") setHeight(Math.min(Math.max(d.h, 20), 4000));
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [token]);

  return (
    <iframe
      ref={frame}
      className="out-frame"
      title="Cell output"
      sandbox="allow-scripts"
      referrerPolicy="no-referrer"
      srcDoc={doc}
      style={{ height }}
    />
  );
}
