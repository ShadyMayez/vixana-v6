# Data hub: one place for everything Vixana keeps (plan, 2026-11-28)

Status: plan, waiting for the owner's approval. Requested by the owner: "the Data section should have everything about
Vixana: the models, the notebooks, the Excel data, everything saved for Vixana, and all of it reachable from the rest
of the app (notebooks, automations, …)."

## What is there today

- **Data page** (`vixana/src/pages/Data.tsx`): previews one CSV picked from disk. Nothing is kept, and Excel does not
  open (no `openpyxl` in the requirements).
- **Where things are kept** (`<VIXANA_HOME>/studio/`, e.g. `~/.local/share/vixana/studio/`):

  | What | Where now | Seen in the app |
  |---|---|---|
  | Dataset used to train | copied into each experiment folder, `outputs/run_*/<name>.csv` | only as the experiment's "dataset" name |
  | Trained models | `data/model_registry.db` + `outputs/run_*` | Models page |
  | Notebooks | `<user>/notebooks/*.ipynb`, plus one per experiment in `outputs/run_*` | Notebooks page |
  | Predictions | `outputs/scoring/*_predictions.csv` | a download link after scoring |
  | Automation files | `automations/<user>/files/` | nowhere |
  | Leaderboards, out-of-fold predictions | `outputs/run_*/*.csv` | experiment page |

So there is no library of datasets, and each page knows only its own kind of thing.

## The plan

### 1. A dataset library (new)

- Kept in `<VIXANA_HOME>/studio/datasets/<user>/`, one file per dataset plus a small `.json` beside it: name, rows,
  columns, types, source (uploaded, an experiment, a prediction, an automation), and when.
- Files: **CSV, Excel (.xlsx, .xls), Parquet, JSON**. Excel needs `openpyxl` (and `xlrd` for old .xls): added to
  the requirements. The desktop app installs them on its next start, the same way it installs the engine.
- API under `/api/studio/data/`: list, upload, preview (first rows + column stats), rename, delete, download.
  For Excel, choose the sheet.
- **Nothing is moved or deleted for you.** Existing files show up where they are, as "found":
  - experiment datasets;
  - prediction files;
  - files written by automations.

  They can be **kept** in the library with one click, which makes a copy.

### 2. The Data page becomes the hub

Tabs, with a count and size on each:

- **Datasets:** the library and the found files. Each row has:
  - preview and column stats;
  - **Train on it** (opens a new experiment with it);
  - **Open in a notebook** (a new notebook whose first cell loads it);
  - **Use in an automation** (copies the step to paste);
  - download and delete.
- **Models:** every trained model, with its score, target and experiment.
  - Predict on a dataset from the library.
  - Use in an automation.
  - Download the `.vixana` file.
- **Notebooks:** your notebooks and the experiments' notebooks. Open, new, delete.
- **Predictions and outputs:** scoring results, and files written by automations. Preview, keep as a dataset,
  download.
- **Automations:** each automation, with its state and last run (a link to the list, no second editor).

A storage bar at the top shows what uses the space.

### 3. Reachable everywhere

- **Notebooks:** a `vixana` helper inside every kernel:
  - `vixana.datasets()` lists the library;
  - `vixana.load("customers")` returns a DataFrame, for CSV, Excel and the rest;
  - `vixana.save(df, "name")` keeps a result as a dataset;
  - `vixana.model("run_…")` loads a trained model to predict. It never refits.
- **Automations:**
  - **Read file** gets a source, *Vixana data*, with a dataset picker;
  - **Write file** can save into the library;
  - the folder trigger can watch a library folder.
- **New experiment:** pick a dataset from the library, or upload one, which keeps it.
- **Predictions:** score a library dataset, and keep the result there.
- **The assistant:** tools to list and preview datasets, so it can say "use customers.xlsx" in a notebook or an
  automation.

### Not in this round

- Databases and cloud drives (Postgres, Google Drive, S3, …). They need their own connections, like app integrations
  in automations.
- Sharing data between users on a server. Each user keeps their own library.

## Order of work

1. Backend library: storage, API and Excel support, with tests.
2. Data page tabs: Datasets, Models, Notebooks, Predictions and outputs, Automations.
3. Connections:
   - the notebook helper;
   - the Read and Write file steps;
   - the experiment and prediction dataset pickers;
   - the assistant tools.
4. Browser check, then tests and the gate. Then rebuild and reinstall the local app.
