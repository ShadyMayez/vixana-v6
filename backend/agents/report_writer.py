from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import nbformat
from jinja2 import Template
from backend.llm import AgentModelRole, SharedOllamaClient, get_default_reasoning_model


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return str(value)


class ReportWriter:
    def __init__(self, ollama_url: str = "http://localhost:11434/api/generate", model_name: str | None = None) -> None:
        self.ollama_url = ollama_url
        self.model_name = model_name or get_default_reasoning_model()
        self.ollama_client = SharedOllamaClient(ollama_url=ollama_url, timeout=10.0)

    def write(
        self,
        run_dir: str | Path,
        profile: dict[str, Any],
        pipeline: dict[str, Any],
        metrics: dict[str, Any],
        history: list[dict[str, Any]],
        artifact_paths: dict[str, str],
        feature_names: list[str],
        sherlock_summary: str = "",
        search_recommendations: dict[str, Any] | None = None,
        plateau_escapes: list[dict[str, Any]] | None = None,
        time_series_profile: dict[str, Any] | None = None,
        trust_status: dict[str, Any] | None = None,
        feature_hypotheses: list[dict[str, Any]] | None = None,
        feature_ablation: list[dict[str, Any]] | None = None,
        encoding_report: dict[str, Any] | None = None,
        model_availability: dict[str, Any] | None = None,
        baseline_report: dict[str, Any] | None = None,
        outcome_status: dict[str, Any] | None = None,
        clue_report: dict[str, Any] | None = None,
        knowledge_used: list[str] | None = None,
        target_not_met_summary: dict[str, Any] | None = None,
        kb_next_experiments: list[dict[str, Any]] | None = None,
        missing_capabilities: list[str] | None = None,
    ) -> tuple[str, str]:
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        notebook = nbformat.v4.new_notebook()
        search_recommendations = search_recommendations or {}
        plateau_escapes = plateau_escapes or []
        time_series_profile = time_series_profile or {}
        trust_status = trust_status or {}
        feature_hypotheses = feature_hypotheses or []
        feature_ablation = feature_ablation or []
        encoding_report = encoding_report or {}
        model_availability = model_availability or {}
        baseline_report = baseline_report or {}
        outcome_status = outcome_status or {}
        clue_report = clue_report or {}
        knowledge_used = knowledge_used or []
        target_not_met_summary = target_not_met_summary or {}
        kb_next_experiments = kb_next_experiments or []
        missing_capabilities = missing_capabilities or []
        dumps = self._json

        conclusion = self._conclusion(profile, pipeline, metrics)
        replay_setup = self._replay_setup_code(run_dir)
        persisted_eval = self._persisted_model_eval_code()
        retrain_eval = self._retrain_eval_code()
        notebook.cells = [
            nbformat.v4.new_markdown_cell("# Vixana AutoML Report"),
            nbformat.v4.new_markdown_cell("## Sherlock Understanding\n" + (sherlock_summary or "No Sherlock summary recorded.")),
            nbformat.v4.new_markdown_cell("## Dataset Overview\n" + dumps(profile)),
            nbformat.v4.new_markdown_cell("## Time-Series Reasoning\n" + dumps(time_series_profile)),
            nbformat.v4.new_markdown_cell("## Selected Pipeline\n" + dumps(pipeline)),
            nbformat.v4.new_markdown_cell("## Validation Metrics\n" + dumps(metrics)),
            nbformat.v4.new_markdown_cell("## Search Findings\n" + dumps(search_recommendations)),
            nbformat.v4.new_markdown_cell("## Model Availability\n" + dumps(model_availability)),
            nbformat.v4.new_markdown_cell("## Feature Hypotheses\n" + dumps(feature_hypotheses)),
            nbformat.v4.new_markdown_cell("## Feature Ablation\n" + dumps(feature_ablation)),
            nbformat.v4.new_markdown_cell("## Encoding Tournament\n" + dumps(encoding_report)),
            nbformat.v4.new_markdown_cell("## Baseline Suite\n" + dumps(baseline_report)),
            nbformat.v4.new_markdown_cell("## Plateau Escapes\n" + dumps(plateau_escapes)),
            nbformat.v4.new_markdown_cell("## Clue-Aware Learning Path\n" + dumps(clue_report)),
            nbformat.v4.new_markdown_cell("## Knowledge Used\n" + dumps(knowledge_used)),
            nbformat.v4.new_markdown_cell("## Why Target Was Not Met\n" + dumps(target_not_met_summary)),
            nbformat.v4.new_markdown_cell("## Next Experiments From Knowledge Base\n" + dumps(kb_next_experiments)),
            nbformat.v4.new_markdown_cell("## Missing Capability\n" + dumps(missing_capabilities)),
            nbformat.v4.new_markdown_cell("## Final Status\n" + dumps(outcome_status)),
            nbformat.v4.new_markdown_cell("## Training Curve"),
            nbformat.v4.new_code_cell(f"history = {dumps(history)}\nhistory"),
            nbformat.v4.new_markdown_cell("## SHAP Feature Importance"),
            nbformat.v4.new_markdown_cell(f"Saved chart: `report_assets/{Path(artifact_paths.get('shap_summary', '')).name}`"),
            nbformat.v4.new_markdown_cell("## SHAP Trust Check\n" + dumps(trust_status)),
            nbformat.v4.new_markdown_cell(
                "## Reproducibility Replay\n"
                "This notebook ships with the saved train/validation split, the run configuration, and the persisted model artifact. "
                "Running the cells below will first reproduce the saved validation score from the persisted model and then retrain the configured pipeline from settings."
            ),
            nbformat.v4.new_code_cell(replay_setup),
            nbformat.v4.new_code_cell(persisted_eval),
            nbformat.v4.new_code_cell(retrain_eval),
            nbformat.v4.new_markdown_cell("## Kaggle / Colab Portable Inference"),
            nbformat.v4.new_code_cell(self._kaggle_portable_cell_code()),
            nbformat.v4.new_markdown_cell("## Conclusion\n" + conclusion),
            nbformat.v4.new_markdown_cell("## Feature Names\n" + dumps(feature_names[:100])),
        ]

        notebook_path = run_dir / "report.ipynb"
        notebook_path.write_text(nbformat.writes(notebook), encoding="utf-8")

        html_path = run_dir / "report.html"
        html_path.write_text(
            self._render_html(
                profile,
                pipeline,
                metrics,
                history,
                artifact_paths,
                conclusion,
                sherlock_summary,
                search_recommendations,
                plateau_escapes,
                time_series_profile,
                trust_status,
                feature_hypotheses,
                feature_ablation,
                encoding_report,
                model_availability,
                baseline_report,
                outcome_status,
                clue_report,
                knowledge_used,
                target_not_met_summary,
                kb_next_experiments,
                missing_capabilities,
            ),
            encoding="utf-8",
        )
        return str(notebook_path), str(html_path)

    def _json(self, payload: Any) -> str:
        return json.dumps(payload, indent=2, default=_json_default)

    def _replay_setup_code(self, run_dir: Path) -> str:
        return f"""from pathlib import Path
import json
import sys

import joblib
import pandas as pd

RUN_DIR = Path(r"{run_dir.resolve()}")
REPO_ROOT = RUN_DIR.parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.agents import build_estimator, compute_metrics
from backend.agents.feature_engineer import FeatureEngineer

config = json.loads((RUN_DIR / "reproducibility_config.json").read_text(encoding="utf-8"))
profile = json.loads((RUN_DIR / "profile.json").read_text(encoding="utf-8"))
pipeline_config = json.loads((RUN_DIR / "pipeline_config.json").read_text(encoding="utf-8"))

X_train = pd.read_csv(config["train_features_path"])
X_val = pd.read_csv(config["val_features_path"])
y_train = pd.read_csv(config["y_train_path"])[config["target_col"]]
y_val = pd.read_csv(config["y_val_path"])[config["target_col"]]

print("Loaded replay assets for", config["run_id"])
print("Model:", config["model"])
print("Preprocessor:", config["preprocessor"])
print("Validation strategy:", config["validation_strategy"])
print("Saved metrics:", config["saved_metrics"])"""

    def _persisted_model_eval_code(self) -> str:
        return """saved_model = joblib.load(config["model_artifact_path"])

persisted_predictions = saved_model.predict(X_val)
persisted_probabilities = None
if config["task_type"] == "classification" and hasattr(saved_model, "predict_proba"):
    try:
        if y_val.nunique() == 2:
            persisted_probabilities = saved_model.predict_proba(X_val)[:, 1]
    except Exception:
        persisted_probabilities = None

persisted_metrics = compute_metrics(
    config["task_type"],
    y_val,
    persisted_predictions,
    persisted_probabilities,
)
persisted_metrics"""

    def _retrain_eval_code(self) -> str:
        return """if config["model"] == "Ensemble":
    raise RuntimeError("This run selected an ensemble. Use the persisted-model cell above for exact reproduction.")

engineer = FeatureEngineer()
preprocessor = engineer._get_preprocessing_pipeline(config["preprocessor"], X_train, y_train, profile)
X_train_prepared = preprocessor.fit_transform(X_train, y_train)
X_val_prepared = preprocessor.transform(X_val)
feature_names = []
try:
    feature_names = list(preprocessor.get_feature_names_out())
except Exception:
    feature_names = []

if hasattr(X_train_prepared, "toarray"):
    X_train_prepared = X_train_prepared.toarray()
if hasattr(X_val_prepared, "toarray"):
    X_val_prepared = X_val_prepared.toarray()
if feature_names:
    X_train_prepared = pd.DataFrame(X_train_prepared, columns=feature_names)
    X_val_prepared = pd.DataFrame(X_val_prepared, columns=feature_names)

retrained_model = build_estimator(config["model"], config["task_type"], config["best_params"])
retrained_model.fit(X_train_prepared, y_train)
retrained_predictions = retrained_model.predict(X_val_prepared)
retrained_probabilities = None
if config["task_type"] == "classification" and hasattr(retrained_model, "predict_proba"):
    try:
        if y_val.nunique() == 2:
            retrained_probabilities = retrained_model.predict_proba(X_val_prepared)[:, 1]
    except Exception:
        retrained_probabilities = None

retrained_metrics = compute_metrics(
    config["task_type"],
    y_val,
    retrained_predictions,
    retrained_probabilities,
)
print("Saved metrics:", config["saved_metrics"])
print("Persisted model metrics:", persisted_metrics)
print("Retrained metrics:", retrained_metrics)
retrained_metrics"""

    def _kaggle_portable_cell_code(self) -> str:
        return """# Kaggle / Colab portable inference cell
!pip -q install joblib scikit-learn pandas xgboost lightgbm catboost

from pathlib import Path
import joblib
import pandas as pd

MODEL_BUNDLE = Path("model_bundle")
model = joblib.load(MODEL_BUNDLE / "model.joblib")
test_df = pd.read_csv("test.csv")
predictions = model.predict(test_df)
pd.DataFrame({"prediction": predictions}).to_csv("submission.csv", index=False)
print("Saved submission.csv")"""

    def _conclusion(self, profile: dict[str, Any], pipeline: dict[str, Any], metrics: dict[str, Any]) -> str:
        prompt = (
            "Write a short plain-English conclusion for a local AutoML report. "
            f"Task={profile['task_type']}, model={pipeline.get('model')}, metrics={metrics}."
        )
        try:
            response = self.ollama_client.generate_text(
                prompt=prompt,
                role=AgentModelRole.DEFAULT_REASONING,
                caller_name="ReportWriter.conclusion",
                preferred_model=self.model_name,
                temperature=0.2,
                max_tokens=256,
                request_timeout=10,
            )
            text = response.text.strip()
            if text:
                return text
        except Exception:
            pass
        metric_name = "accuracy" if profile["task_type"] == "classification" else "r2"
        metric_value = metrics.get(metric_name, next(iter(metrics.values()), 0.0))
        return (
            f"Vixana trained a {pipeline.get('model', 'model')} pipeline for a {profile['task_type']} task. "
            f"The best validation {metric_name} was {metric_value:.4f}, and the generated artifacts capture the training history and feature importance for review."
        )

    def _render_html(
        self,
        profile: dict[str, Any],
        pipeline: dict[str, Any],
        metrics: dict[str, Any],
        history: list[dict[str, Any]],
        artifact_paths: dict[str, str],
        conclusion: str,
        sherlock_summary: str,
        search_recommendations: dict[str, Any],
        plateau_escapes: list[dict[str, Any]],
        time_series_profile: dict[str, Any],
        trust_status: dict[str, Any],
        feature_hypotheses: list[dict[str, Any]],
        feature_ablation: list[dict[str, Any]],
        encoding_report: dict[str, Any],
        model_availability: dict[str, Any],
        baseline_report: dict[str, Any],
        outcome_status: dict[str, Any],
        clue_report: dict[str, Any],
        knowledge_used: list[str],
        target_not_met_summary: dict[str, Any],
        kb_next_experiments: list[dict[str, Any]],
        missing_capabilities: list[str],
    ) -> str:
        template = Template(
            """
            <!doctype html>
            <html lang="en">
            <head>
              <meta charset="utf-8">
              <title>Vixana Report</title>
              <style>
                body { font-family: system-ui, sans-serif; margin: 2rem; background: #0f172a; color: #e2e8f0; }
                section { background: #111827; border: 1px solid #334155; border-radius: 16px; padding: 1rem 1.25rem; margin-bottom: 1rem; }
                pre { white-space: pre-wrap; }
                img { max-width: 100%; border-radius: 12px; }
              </style>
            </head>
            <body>
              <h1>Vixana AutoML Report</h1>
              <section><h2>Sherlock Understanding</h2><pre>{{ sherlock_summary }}</pre></section>
              <section><h2>Dataset Overview</h2><pre>{{ profile }}</pre></section>
              <section><h2>Time-Series Reasoning</h2><pre>{{ time_series_profile }}</pre></section>
              <section><h2>Selected Pipeline</h2><pre>{{ pipeline }}</pre></section>
              <section><h2>Validation Metrics</h2><pre>{{ metrics }}</pre></section>
              <section><h2>Search Findings</h2><pre>{{ search_recommendations }}</pre></section>
              <section><h2>Model Availability</h2><pre>{{ model_availability }}</pre></section>
              <section><h2>Feature Hypotheses</h2><pre>{{ feature_hypotheses }}</pre></section>
              <section><h2>Feature Ablation</h2><pre>{{ feature_ablation }}</pre></section>
              <section><h2>Encoding Tournament</h2><pre>{{ encoding_report }}</pre></section>
              <section><h2>Baseline Suite</h2><pre>{{ baseline_report }}</pre></section>
              <section><h2>Plateau Escapes</h2><pre>{{ plateau_escapes }}</pre></section>
              <section><h2>Clue-Aware Learning Path</h2><pre>{{ clue_report }}</pre></section>
              <section><h2>Knowledge Used</h2><pre>{{ knowledge_used }}</pre></section>
              <section><h2>Why Target Was Not Met</h2><pre>{{ target_not_met_summary }}</pre></section>
              <section><h2>Next Experiments From Knowledge Base</h2><pre>{{ kb_next_experiments }}</pre></section>
              <section><h2>Missing Capability</h2><pre>{{ missing_capabilities }}</pre></section>
              <section><h2>Final Status</h2><pre>{{ outcome_status }}</pre></section>
              <section><h2>Training Curve</h2><img src="{{ training_curve_path }}" alt="Training curve"><pre>{{ history }}</pre></section>
              <section><h2>SHAP Feature Importance</h2><img src="{{ shap_path }}" alt="SHAP summary"></section>
              <section><h2>SHAP Trust Check</h2><pre>{{ trust_status }}</pre></section>
              <section><h2>Conclusion</h2><p>{{ conclusion }}</p></section>
            </body>
            </html>
            """
        )
        return template.render(
            profile=self._json(profile),
            sherlock_summary=sherlock_summary,
            time_series_profile=self._json(time_series_profile),
            pipeline=self._json(pipeline),
            metrics=self._json(metrics),
            search_recommendations=self._json(search_recommendations),
            model_availability=self._json(model_availability),
            feature_hypotheses=self._json(feature_hypotheses),
            feature_ablation=self._json(feature_ablation),
            encoding_report=self._json(encoding_report),
            baseline_report=self._json(baseline_report),
            plateau_escapes=self._json(plateau_escapes),
            clue_report=self._json(clue_report),
            knowledge_used=self._json(knowledge_used),
            target_not_met_summary=self._json(target_not_met_summary),
            kb_next_experiments=self._json(kb_next_experiments),
            missing_capabilities=self._json(missing_capabilities),
            history=self._json(history),
            training_curve_path=f"report_assets/{Path(artifact_paths.get('training_curve', '')).name}" if artifact_paths.get("training_curve") else "",
            shap_path=f"report_assets/{Path(artifact_paths.get('shap_summary', '')).name}",
            trust_status=self._json(trust_status),
            outcome_status=self._json(outcome_status),
            conclusion=conclusion,
        )
