import { useState } from "react";
import { DatasetPreview, ColumnPreview } from "../types/workspace";
import { analyzeColumn, parseCsvLine } from "../lib/column-heuristics";

export function useDatasetInspector() {
  const [dataset, setDataset] = useState<DatasetPreview>({
    file: null,
    name: "",
    rowCount: 0,
    columns: [],
  });
  const [columnPreviews, setColumnPreviews] = useState<Record<string, ColumnPreview>>({});
  const [error, setError] = useState("");

  const inspectDataset = async (file: File | null) => {
    if (!file) {
      setDataset({ file: null, name: "", rowCount: 0, columns: [] });
      setColumnPreviews({});
      setError("");
      return { dataset: { file: null, name: "", rowCount: 0, columns: [] }, previews: {} as Record<string, ColumnPreview> };
    }
    setError("");
    try {
      const text = await file.text();
      const lines = text.split(/\r?\n/).filter((line) => line.trim().length > 0);
      const columns = lines.length ? parseCsvLine(lines[0]) : [];
      const persistedFile = new File([text], file.name, { type: file.type || "text/csv" });

      const newDataset: DatasetPreview = {
        file: persistedFile,
        name: file.name,
        rowCount: Math.max(0, lines.length - 1),
        columns,
      };

      setDataset(newDataset);

      const sampleSize = Math.min(300, newDataset.rowCount);
      const rows = lines.slice(1, sampleSize + 1).map((line) => parseCsvLine(line));

      const previews: Record<string, ColumnPreview> = {};
      columns.forEach((col, idx) => {
        const colValues = rows.map((r) => r[idx]).filter(Boolean);
        previews[col] = analyzeColumn(col, colValues);
      });

      setColumnPreviews(previews);
      return { dataset: newDataset, previews };
    } catch (err) {
      const message = err instanceof Error ? err.message : "Could not inspect file";
      setError(message);
      throw err;
    }
  };

  return { dataset, setDataset, columnPreviews, inspectDataset, error };
}
