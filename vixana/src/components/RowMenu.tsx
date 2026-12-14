import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { MoreVertical } from "lucide-react";

export type RowMenuItem =
  | { kind?: "action"; label: string; icon?: ReactNode; danger?: boolean; disabled?: boolean; onSelect: () => void | Promise<void> }
  | { kind: "divider" };

/** Compact 3-dot action menu rendered in a portal so it is never clipped by tables or panels. */
export function RowMenu({
  label,
  items,
  compact = false,
}: {
  label: string;
  items: RowMenuItem[];
  compact?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number }>({ top: 0, left: 0 });
  const btn = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  const visibleItems = items.filter((item, idx, arr) => {
    if (item.kind !== "divider") return true;
    const prev = arr[idx - 1];
    const next = arr[idx + 1];
    return Boolean(prev && prev.kind !== "divider" && next && next.kind !== "divider");
  });

  useEffect(() => {
    if (!open) return;
    const place = () => {
      const r = btn.current?.getBoundingClientRect();
      if (!r) return;
      const menuW = 196;
      const estH = Math.max(48, visibleItems.length * 34 + 12);
      const left = Math.max(8, Math.min(window.innerWidth - menuW - 8, r.right - menuW));
      const below = r.bottom + 6;
      const top = below + estH > window.innerHeight - 8 ? Math.max(8, r.top - estH - 6) : below;
      setPos({ top, left });
    };
    place();
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node;
      if (btn.current?.contains(t) || menu.current?.contains(t)) return;
      setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, visibleItems.length]);

  if (!visibleItems.length) return null;

  return (
    <>
      <button
        ref={btn}
        type="button"
        className={`row-menu-btn${compact ? " compact" : ""}${open ? " on" : ""}`}
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          setOpen((v) => !v);
        }}
      >
        <MoreVertical size={compact ? 13 : 15} />
      </button>
      {open &&
        createPortal(
          <div
            ref={menu}
            className="row-menu-pop"
            role="menu"
            style={{ top: pos.top, left: pos.left }}
            onClick={(e) => e.stopPropagation()}
          >
            {visibleItems.map((item, i) =>
              item.kind === "divider" ? (
                <hr key={`d-${i}`} className="row-menu-sep" />
              ) : (
                <button
                  key={item.label}
                  type="button"
                  role="menuitem"
                  disabled={item.disabled}
                  className={`row-menu-item${item.danger ? " danger" : ""}`}
                  onClick={() => {
                    setOpen(false);
                    void item.onSelect();
                  }}
                >
                  {item.icon && <span className="row-menu-ic">{item.icon}</span>}
                  <span>{item.label}</span>
                </button>
              ),
            )}
          </div>,
          document.body,
        )}
    </>
  );
}
