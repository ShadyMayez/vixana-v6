import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { FlaskConical } from "lucide-react";
import { inferColumnType, parseCsv } from "../lib/format";
import { useSession } from "../lib/session";
import { PageHead } from "../components/Shell";
import { DatasetPicker } from "../components/DatasetPicker";

type Preview = { header: string[]; rows: string[][]; rowCount: number };

export function Data() {
  const navigate = useNavigate();
  const { stageDataset } = useSession();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);

  useEffect(() => {
    if (!file) return;
    file.slice(0, 1024 * 1024).text().then((text) => setPreview(parseCsv(text, 500)));
  }, [file]);

  const stats = preview?.header.map((h, i) => {
    const values = preview.rows.map((r) => r[i] ?? "");
    const present = values.filter((v) => v.trim() !== "");
    return { name: h, type: inferColumnType(values), missing: values.length - present.length, unique: new Set(present).size };
  });

  return (
    <>
      <PageHead
        title="Data"
        subtitle="Preview a tabular dataset, check column types and missing values, then train on it."
        actions={file && <button className="btn primary" onClick={() => { stageDataset(file); navigate("/automl/create"); }}><FlaskConical size={14} /> Create AutoML experiment</button>}
      />
      <div className="stack">
        <DatasetPicker file={file} onFile={setFile} />
        {preview && stats && (
          <>
            <div className="grid-3">
              <div className="stat"><div className="label">Rows</div><div className="value">{preview.rowCount.toLocaleString()}</div><div className="faint" style={{ fontSize: 12 }}>counted in the first 1 MB</div></div>
              <div className="stat"><div className="label">Columns</div><div className="value">{preview.header.length}</div></div>
              <div className="stat"><div className="label">Cells missing (sample)</div><div className="value">{stats.reduce((n, s) => n + s.missing, 0).toLocaleString()}</div></div>
            </div>
            <div className="panel flush">
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>Column</th><th>Detected type</th><th className="num">Missing (sample)</th><th className="num">Distinct (sample)</th></tr></thead>
                  <tbody>{stats.map((s) => <tr key={s.name}><td className="mono">{s.name}</td><td>{s.type}</td><td className="num">{s.missing}</td><td className="num">{s.unique}</td></tr>)}</tbody>
                </table>
              </div>
            </div>
            <div className="panel flush">
              <div className="table-wrap" style={{ maxHeight: 420 }}>
                <table className="table">
                  <thead><tr>{preview.header.map((h) => <th key={h}>{h}</th>)}</tr></thead>
                  <tbody>{preview.rows.slice(0, 25).map((r, i) => <tr key={i}>{preview.header.map((h, j) => <td key={h}>{r[j]}</td>)}</tr>)}</tbody>
                </table>
              </div>
            </div>
          </>
        )}
      </div>
    </>
  );
}
