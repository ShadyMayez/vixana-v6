import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, LoaderCircle, Save } from "lucide-react";
import { api, type CenterObject, type SheetBook, type SheetData } from "../lib/api";
import { askPrompt } from "../components/ConfirmDialog";
import { toast } from "../lib/download";
import { openSpreadsheet, type SpreadsheetHandle } from "../lib/spreadsheet";

const message = (exc: unknown) => (exc instanceof Error ? exc.message : String(exc));

/** The Data Center's spreadsheet: a real open-source spreadsheet (Univer, Apache-2.0) with the file's own sheets, cells,
 *  formulas, sorting and filtering. Saving writes the file back: a new version of the same object, or a new file. */
export function Sheet() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const id = params.get("id") ?? "";
  const host = useRef<HTMLDivElement>(null);
  const grid = useRef<SpreadsheetHandle | null>(null);
  const [book, setBook] = useState<SheetBook | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    let gone = false;
    setBook(null);
    setError(null);
    api.openSheet(id).then((b) => { if (!gone) setBook(b); }).catch((exc) => { if (!gone) setError(message(exc)); });
    return () => { gone = true; };
  }, [id]);

  useEffect(() => {
    if (!book || !host.current) return;
    let handle: SpreadsheetHandle | null = null;
    let gone = false;
    void openSpreadsheet(host.current, book.sheets, { onChange: () => setDirty(true) }).then((h) => {
      if (gone) h.dispose(); else { handle = h; grid.current = h; }
    }).catch((exc) => setError(message(exc)));
    return () => { gone = true; handle?.dispose(); grid.current = null; };
  }, [book]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  async function save(mode: "version" | "new") {
    if (!book || !grid.current) return;
    setSaving(true);
    setError(null);
    try {
      const sheets: SheetData[] = grid.current.read();
      let name = "";
      if (mode === "new") {
        const asked = await askPrompt({ title: "Save as a new file", message: "Name of the new file. The original stays as it is.",
          defaultValue: book.saves_as ? book.name.replace(/\.[^.]+$/, "") + book.saves_as : book.name.replace(/(\.[^.]+)$/, " (edited)$1"), confirmLabel: "Save" });
        if (!asked) return;
        name = asked;
      }
      const saved = await api.saveSheet(id, { sheets, mode, name, base_version: book.editable ? book.version : null });
      setDirty(false);
      toast({ text: mode === "new" ? `Saved as ${saved.name}` : `Saved as version ${saved.version} of ${saved.name}`, tone: "ok" });
      if (mode === "new") navigate(`/data/edit?id=${encodeURIComponent(saved.id)}`, { replace: true });
      else setBook(await api.openSheet(id));
    } catch (exc) {
      setError(message(exc));
    } finally {
      setSaving(false);
    }
  }

  const canVersion = !!book?.editable && !book.saves_as && !book.truncated;
  return (
    <div className="sheet-page">
      <div className="sheet-bar">
        <Link className="icon-btn" to="/data" aria-label="Back to the Data Center" onClick={(e) => { if (dirty && !window.confirm("Leave without saving your changes?")) e.preventDefault(); }}><ArrowLeft size={16} /></Link>
        <div className="sheet-title">
          <strong>{book?.name ?? "Opening…"}</strong>
          {book && <span className="faint"> {book.path}{book.editable ? ` · version ${book.version}` : " · written by Vixana: save a copy to edit it"}</span>}
        </div>
        <span className="spacer" />
        {dirty && <span className="faint" role="status">Unsaved changes</span>}
        {book && <Link className="btn small" to={`/data/prepare?id=${encodeURIComponent(id)}&name=${encodeURIComponent(book.name)}`}
          title="Record cleaning steps that Vixana can repeat on new data">Cleaning steps</Link>}
        <button className="btn small" onClick={() => void save("new")} disabled={saving || !book || book.truncated}>Save as new file</button>
        <button className="btn small primary" onClick={() => void save("version")} disabled={saving || !canVersion || !dirty}>
          {saving ? <LoaderCircle size={14} className="spin" /> : <Save size={14} />} Save
        </button>
      </div>
      {error && <div className="notice error" role="alert" style={{ margin: "0 0 8px" }}>{error}</div>}
      {book?.truncated && <div className="notice" style={{ margin: "0 0 8px" }}>This file is larger than the editor holds (100,000 rows, 300 columns). It opens read only; open it in a notebook to work on all of it.</div>}
      {book && !book.formulas && book.format !== "xls" && <p className="faint sheet-note">{["csv", "tsv", "txt"].includes(book.format) ? "Text files keep values, not formulas: a formula is saved as its result." : "Values only: this format has no formulas."}</p>}
      {!book && !error && <p className="muted"><LoaderCircle size={14} className="spin" /> Opening…</p>}
      <div className="sheet-host" ref={host} data-testid="spreadsheet" />
    </div>
  );
}

export type { CenterObject };
