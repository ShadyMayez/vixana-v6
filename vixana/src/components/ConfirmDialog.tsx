import { useEffect, useRef, useState } from "react";
import { AlertTriangle, HelpCircle, X } from "lucide-react";

export type ConfirmOptions = {
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
};

export type PromptOptions = {
  title: string;
  message?: string;
  defaultValue?: string;
  placeholder?: string;
  confirmLabel?: string;
  cancelLabel?: string;
};

type Pending =
  | { kind: "confirm"; opts: ConfirmOptions; resolve: (v: boolean) => void }
  | { kind: "prompt"; opts: PromptOptions; resolve: (v: string | null) => void };

type Listener = (req: Pending) => void;
const listeners = new Set<Listener>();

/** Centered in-app confirmation modal (replaces browser `window.confirm`). */
export function askConfirm(opts: ConfirmOptions): Promise<boolean> {
  if (!listeners.size) return Promise.resolve(true);
  return new Promise((resolve) => {
    listeners.forEach((fn) => fn({ kind: "confirm", opts, resolve }));
  });
}

/** Centered in-app input modal (replaces browser `window.prompt`). */
export function askPrompt(opts: PromptOptions): Promise<string | null> {
  if (!listeners.size) return Promise.resolve(opts.defaultValue ?? null);
  return new Promise((resolve) => {
    listeners.forEach((fn) => fn({ kind: "prompt", opts, resolve }));
  });
}

export function ConfirmHost() {
  const [req, setReq] = useState<Pending | null>(null);
  const [value, setValue] = useState("");
  const dialogRef = useRef<HTMLDialogElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const confirmBtnRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const onReq: Listener = (next) => {
      setReq((prev) => {
        if (prev) {
          if (prev.kind === "confirm") prev.resolve(false);
          else prev.resolve(null);
        }
        return next;
      });
      setValue(next.kind === "prompt" ? (next.opts.defaultValue ?? "") : "");
    };
    listeners.add(onReq);
    return () => {
      listeners.delete(onReq);
    };
  }, []);

  useEffect(() => {
    const dlg = dialogRef.current;
    if (!dlg) return;
    if (req) {
      if (typeof dlg.showModal === "function" && !dlg.open) {
        dlg.showModal();
      }
      window.setTimeout(() => {
        if (req.kind === "prompt") {
          inputRef.current?.focus();
          inputRef.current?.select();
        } else {
          confirmBtnRef.current?.focus();
        }
      }, 20);
    } else if (typeof dlg.close === "function" && dlg.open) {
      dlg.close();
    }
  }, [req]);

  const cancel = () => {
    if (!req) return;
    const cur = req;
    setReq(null);
    if (cur.kind === "confirm") cur.resolve(false);
    else cur.resolve(null);
  };

  const submit = () => {
    if (!req) return;
    const cur = req;
    const out = value;
    setReq(null);
    if (cur.kind === "confirm") cur.resolve(true);
    else cur.resolve(out);
  };

  if (!req) return null;

  const isDanger = req.kind === "confirm" && Boolean(req.opts.danger);

  return (
    <dialog
      ref={dialogRef}
      className="vx-modal"
      aria-modal="true"
      aria-labelledby="vx-modal-title"
      onCancel={(e) => {
        e.preventDefault();
        cancel();
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current) cancel();
      }}
    >
      <form
        className="vx-modal-card"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div className="vx-modal-head">
          <span className={`vx-modal-icon${isDanger ? " danger" : ""}`}>
            {isDanger ? <AlertTriangle size={17} /> : <HelpCircle size={17} />}
          </span>
          <h2 id="vx-modal-title">{req.opts.title}</h2>
          <button type="button" className="icon-btn" aria-label="Close" onClick={cancel}>
            <X size={15} />
          </button>
        </div>
        {req.opts.message && <p className="vx-modal-msg">{req.opts.message}</p>}
        {req.kind === "prompt" && (
          <input
            ref={inputRef}
            className="input vx-modal-input"
            value={value}
            placeholder={req.opts.placeholder}
            onChange={(e) => setValue(e.target.value)}
            spellCheck={false}
          />
        )}
        <div className="vx-modal-actions">
          <button type="button" className="btn" onClick={cancel}>
            {req.opts.cancelLabel ?? "Cancel"}
          </button>
          <button
            ref={confirmBtnRef}
            type="submit"
            className={`btn ${isDanger ? "danger-solid" : "primary"}`}
          >
            {req.opts.confirmLabel ?? (isDanger ? "Delete" : "Confirm")}
          </button>
        </div>
      </form>
    </dialog>
  );
}
