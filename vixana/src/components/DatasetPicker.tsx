import { useRef, useState } from "react";
import { UploadCloud } from "lucide-react";

export function DatasetPicker({ file, onFile, label = "Choose a CSV file or drop it here" }: {
  file: File | null;
  onFile: (file: File) => void;
  label?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  return (
    <div
      className={`dropzone${over ? " over" : ""}`}
      role="button"
      tabIndex={0}
      onClick={() => input.current?.click()}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const dropped = e.dataTransfer.files?.[0];
        if (dropped) onFile(dropped);
      }}
    >
      <UploadCloud size={26} style={{ color: "var(--muted)" }} />
      <div style={{ marginTop: 6 }}>{file ? <strong>{file.name}</strong> : label}</div>
      {file && <div className="faint" style={{ fontSize: 12 }}>{(file.size / 1024).toFixed(1)} KB · click to replace</div>}
      <input
        ref={input}
        type="file"
        accept=".csv,text/csv"
        hidden
        data-testid="dataset-input"
        onChange={(e) => {
          const picked = e.target.files?.[0];
          if (picked) onFile(picked);
          e.target.value = "";
        }}
      />
    </div>
  );
}
