"""The page a Form trigger serves: a plain, Vixana-styled form (no scripts), and the page after sending."""

from __future__ import annotations

import html
from typing import Any

STYLE = """
:root{color-scheme:light dark}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0e0e0e;font:15px/1.5 "Instrument Sans",system-ui,sans-serif}
main{width:min(460px,92vw);background:#f5f5f4;color:#141414;border-radius:18px;padding:30px 30px 26px;box-shadow:0 24px 60px rgba(0,0,0,.35)}
h1{font:500 24px/1.2 system-ui,sans-serif;margin:0 0 6px}p{color:#5e5e5e;margin:0 0 20px}
label{display:block;font-weight:500;font-size:14px;margin:0 0 6px}
input,textarea,select{width:100%;box-sizing:border-box;border:1px solid #d0d0cb;border-radius:10px;padding:10px 12px;font:inherit;background:#fff;color:#141414;margin-bottom:16px}
textarea{min-height:96px}button{width:100%;border:0;border-radius:10px;padding:11px;background:#141414;color:#fff;font:500 15px system-ui;cursor:pointer}
.err{color:#c62828;margin-bottom:14px}.foot{margin-top:18px;text-align:center;font-size:12px;color:#8e8e8e}
"""


def _page(body: str, title: str) -> str:
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,"
            f"initial-scale=1'><title>{html.escape(title)}</title><style>{STYLE}</style></head><body><main>{body}"
            "<div class=foot>Vixana</div></main></body></html>")


def form_html(params: dict[str, Any], error: str = "") -> str:
    fields = []
    for f in params.get("fields") or []:
        name, label = html.escape(str(f.get("name") or "")), html.escape(str(f.get("label") or f.get("name") or ""))
        kind = str(f.get("type") or "text")
        req = " required" if f.get("required") else ""
        if kind == "textarea":
            control = f"<textarea name='{name}'{req}></textarea>"
        elif kind == "select":
            options = "".join(f"<option>{html.escape(str(o))}</option>" for o in f.get("options") or [])
            control = f"<select name='{name}'{req}>{options}</select>"
        else:
            control = f"<input name='{name}' type='{html.escape(kind)}'{req}>"
        fields.append(f"<label>{label}</label>{control}")
    note = f"<div class=err>{html.escape(error)}</div>" if error else ""
    title = str(params.get("title") or "Form")
    desc = f"<p>{html.escape(str(params.get('description')))}</p>" if params.get("description") else "<p></p>"
    return _page(f"<h1>{html.escape(title)}</h1>{desc}{note}<form method=post>{''.join(fields)}"
                 "<button type=submit>Send</button></form>", title)


def thanks_html(params: dict[str, Any], ok: bool = True) -> str:
    text = str(params.get("done") or "Thank you.") if ok else "Something went wrong. Please try again later."
    return _page(f"<h1>{'Sent' if ok else 'Not sent'}</h1><p>{html.escape(text)}</p>", str(params.get("title") or "Form"))
