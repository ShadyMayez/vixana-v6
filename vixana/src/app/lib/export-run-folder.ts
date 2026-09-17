import { API_BASE } from "./utils";

type FileEntry = { path: string };
type DirectoryPickerWindow = Window &
  typeof globalThis & {
    showDirectoryPicker?: (options?: { mode?: "read" | "readwrite" }) => Promise<FileSystemDirectoryHandle>;
  };

async function writePath(
  root: FileSystemDirectoryHandle,
  relativePath: string,
  blob: Blob
): Promise<void> {
  const parts = relativePath.split("/").filter(Boolean);
  const fileName = parts.pop();
  if (!fileName) return;

  let dir = root;
  for (const part of parts) {
    dir = await dir.getDirectoryHandle(part, { create: true });
  }
  const fileHandle = await dir.getFileHandle(fileName, { create: true });
  const writable = await fileHandle.createWritable();
  await writable.write(blob);
  await writable.close();
}

export async function exportRunToFolder(runId: string): Promise<string> {
  const pickerWindow = window as DirectoryPickerWindow;

  if (!pickerWindow.showDirectoryPicker) {
    const destination = window.prompt(
      "Enter the full folder path where Vixana should copy this run (local machine only):",
      `${window.location.hostname === "localhost" ? "/home" : ""}/vixana-exports`
    );
    if (!destination?.trim()) {
      throw new Error("Export cancelled.");
    }
    const response = await fetch(`${API_BASE}/runs/${runId}/export-to-path`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ destination_dir: destination.trim() }),
    });
    if (!response.ok) {
      const detail = await response.text();
      throw new Error(detail || `Export failed (${response.status})`);
    }
    const payload = (await response.json()) as { exported_to: string };
    return payload.exported_to;
  }

  const listResponse = await fetch(`${API_BASE}/runs/${runId}/files`);
  if (!listResponse.ok) {
    throw new Error(`Could not list run files (${listResponse.status})`);
  }
  const { files } = (await listResponse.json()) as { files: FileEntry[] };

  const parent = await pickerWindow.showDirectoryPicker({ mode: "readwrite" });
  const runDir = await parent.getDirectoryHandle(runId, { create: true });

  for (const entry of files) {
    const encoded = entry.path.split("/").map(encodeURIComponent).join("/");
    const fileResponse = await fetch(`${API_BASE}/download/${runId}/${encoded}`);
    if (!fileResponse.ok) {
      throw new Error(`Failed to download ${entry.path}`);
    }
    const blob = await fileResponse.blob();
    await writePath(runDir, entry.path, blob);
  }

  return `Run copied into the folder you selected (${runId}/)`;
}
