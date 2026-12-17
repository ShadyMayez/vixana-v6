import type { SheetData } from "./api";

export type SpreadsheetHandle = { read: () => SheetData[]; dispose: () => void };
type Cell = string | number | boolean | null;

const BLANK_ROWS = 200;
const BLANK_COLS = 12;

/** Open Univer (an open-source spreadsheet, Apache-2.0) in ``host`` with the file's sheets. The editor is loaded on demand,
 *  so the rest of the Studio does not carry it. ``read`` gives the sheets back with their formulas and computed values. */
export async function openSpreadsheet(host: HTMLElement, sheets: SheetData[], opts: { onChange: () => void }): Promise<SpreadsheetHandle> {
  const [{ createUniver, LocaleType, mergeLocales }, core, filter, sort, coreEn, filterEn, sortEn] = await Promise.all([
    import("@univerjs/presets"),
    import("@univerjs/preset-sheets-core"),
    import("@univerjs/preset-sheets-filter"),
    import("@univerjs/preset-sheets-sort"),
    import("@univerjs/preset-sheets-core/locales/en-US"),
    import("@univerjs/preset-sheets-filter/locales/en-US"),
    import("@univerjs/preset-sheets-sort/locales/en-US"),
    import("@univerjs/preset-sheets-core/lib/index.css"),
    import("@univerjs/preset-sheets-filter/lib/index.css"),
    import("@univerjs/preset-sheets-sort/lib/index.css"),
  ]);
  const { univerAPI, univer } = createUniver({
    locale: LocaleType.EN_US,
    locales: { [LocaleType.EN_US]: mergeLocales(coreEn.default, filterEn.default, sortEn.default) },
    presets: [
      core.UniverSheetsCorePreset({ container: host, workerURL: "" } as Parameters<typeof core.UniverSheetsCorePreset>[0]),
      filter.UniverSheetsFilterPreset(),
      sort.UniverSheetsSortPreset(),
    ],
  });

  const ids = sheets.map((_, i) => `sheet-${i + 1}`);
  const cellData = (s: SheetData) => {
    const data: Record<number, Record<number, { v?: Cell; t?: number; f?: string }>> = {};
    s.rows.forEach((row, r) => row.forEach((value, c) => {
      const f = s.formulas[`${r},${c}`];
      if (value === null && !f) return;
      const cell: { v?: Cell; t?: number; f?: string } = {};
      if (value !== null) {
        cell.v = typeof value === "boolean" ? Number(value) : value;
        cell.t = typeof value === "number" ? 2 : typeof value === "boolean" ? 3 : 1;
      }
      if (f) cell.f = f;
      (data[r] ??= {})[c] = cell;
    }));
    return data;
  };
  const wbSheets: Record<string, unknown> = {};
  sheets.forEach((s, i) => {
    const cols = Math.max(0, ...s.rows.map((r) => r.length));
    wbSheets[ids[i]] = { id: ids[i], name: s.name, rowCount: Math.max(1000, s.rows.length + BLANK_ROWS), columnCount: Math.max(26, cols + BLANK_COLS), cellData: cellData(s) };
  });
  const workbook = univerAPI.createWorkbook({ id: "vixana-sheet", name: "sheet", appVersion: "1", locale: LocaleType.EN_US, styles: {}, sheetOrder: ids, sheets: wbSheets } as never);

  // any edit marks the sheet as changed (the first events are the file loading itself)
  let ready = false;
  const subs = [
    univerAPI.addEvent(univerAPI.Event.CommandExecuted, (e: { id?: string }) => {
      if (ready && e.id && /^sheet\.(mutation|command)\./.test(e.id) && /(set-range-values|insert|remove|delete|move|set-worksheet|sort|filter|rename|clear|copy|paste|auto-fill|add-worksheet)/.test(e.id)) opts.onChange();
    }),
  ];
  window.setTimeout(() => { ready = true; }, 800);

  return {
    read() {
      const book = univerAPI.getActiveWorkbook() ?? workbook;
      return book.getSheets().map((ws) => {
        const source = ids.indexOf(ws.getSheetId());
        const range = ws.getDataRange();
        const values = range.getValues() as (Cell | undefined)[][];
        const formulas = range.getFormulas();
        const rows: Cell[][] = values.map((row) => row.map((v) => (v === undefined || v === "" ? null : (v as Cell))));
        const found: Record<string, string> = {};
        formulas.forEach((row, r) => row.forEach((f, c) => { if (f && f.startsWith("=")) found[`${r},${c}`] = f; }));
        return { name: ws.getSheetName(), rows, formulas: found, source: source >= 0 ? sheets[source].source ?? sheets[source].name : null };
      });
    },
    dispose() {
      subs.forEach((d) => d.dispose());
      window.setTimeout(() => univer.dispose(), 0); // not while React is rendering (it unmounts Univer's own root)
    },
  };
}
