import { useState } from "react";

export default function HitlReview({ apiBase, runId, pausedData, onResumed }) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  // Initialize fields from pausedData if present, otherwise defaults
  const initialPlan = pausedData?.hypothesis?.data_instructions || {};

  const [balancing, setBalancing] = useState(initialPlan.balancing || "none");
  const [scaling, setScaling] = useState(initialPlan.scaling || "quantile_normal");
  const [encoding, setEncoding] = useState(initialPlan.encoding || "target");
  const [missingStrategy, setMissingStrategy] = useState(initialPlan.missing_strategy || "median");
  
  const [dropFeatures, setDropFeatures] = useState(
    Array.isArray(initialPlan.drop_features) ? initialPlan.drop_features.join(", ") : ""
  );
  const [numericCols, setNumericCols] = useState(
    Array.isArray(initialPlan.numeric_cols) ? initialPlan.numeric_cols.join(", ") : ""
  );
  const [categoricalCols, setCategoricalCols] = useState(
    Array.isArray(initialPlan.categorical_cols) ? initialPlan.categorical_cols.join(", ") : ""
  );
  const [logTransformCols, setLogTransformCols] = useState(
    Array.isArray(initialPlan.log_transform_cols) ? initialPlan.log_transform_cols.join(", ") : ""
  );

  const [pcaComponents, setPcaComponents] = useState(initialPlan.pca_components || 0);
  const [smoteK, setSmoteK] = useState(initialPlan.smote_k || 5);
  const [augmentationMultiplier, setAugmentationMultiplier] = useState(initialPlan.augmentation_multiplier || 1);
  const [mixupAlpha, setMixupAlpha] = useState(initialPlan.mixup_alpha || 0.3);

  const [polynomial, setPolynomial] = useState(Boolean(initialPlan.polynomial));
  const [addPhysicsFeatures, setAddPhysicsFeatures] = useState(Boolean(initialPlan.add_physics_features));
  const [addMissingnessIndicators, setAddMissingnessIndicators] = useState(Boolean(initialPlan.add_missingness_indicators));
  const [useClassWeight, setUseClassWeight] = useState(Boolean(initialPlan.use_class_weight));

  const handleSubmit = async () => {
    setSubmitting(true);
    setError(null);

    const parseList = (str) =>
      str
        .split(",")
        .map((s) => s.trim())
        .filter((s) => s.length > 0);

    const payload = {
      data_instructions: {
        balancing,
        scaling,
        encoding,
        missing_strategy: missingStrategy,
        drop_features: parseList(dropFeatures),
        numeric_cols: parseList(numericCols),
        categorical_cols: parseList(categoricalCols),
        log_transform_cols: parseList(logTransformCols),
        pca_components: parseInt(pcaComponents) || 0,
        smote_k: parseInt(smoteK) || 5,
        augmentation_multiplier: parseInt(augmentationMultiplier) || 1,
        mixup_alpha: parseFloat(mixupAlpha) || 0.3,
        polynomial,
        add_physics_features: addPhysicsFeatures,
        add_missingness_indicators: addMissingnessIndicators,
        use_class_weight: useClassWeight,
      },
    };

    try {
      const response = await fetch(`${apiBase}/resume/${runId}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      if (!response.ok) {
        const errData = await response.json();
        throw new Error(errData.detail || "Failed to resume run");
      }

      onResumed();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="hitl-review-card">
      <div className="hitl-header">
        <span className="hitl-badge">Paused for Review</span>
        <h3>Swarm Iteration {pausedData?.iteration || 1}</h3>
      </div>
      
      {pausedData?.pause_reason && (
        <div className="hitl-reason">
          <strong>Trigger Reason:</strong>
          <p>{pausedData.pause_reason}</p>
        </div>
      )}

      {error && <div className="hitl-error-alert">{error}</div>}

      <div className="hitl-grid">
        <div className="hitl-group">
          <label>Balancing Strategy</label>
          <select value={balancing} onChange={(e) => setBalancing(e.target.value)}>
            <option value="none">None</option>
            <option value="smote">SMOTE</option>
            <option value="adasyn">ADASYN</option>
            <option value="upsample">Upsample</option>
            <option value="downsample">Downsample</option>
            <option value="class_weight">Class Weight</option>
          </select>
        </div>

        <div className="hitl-group">
          <label>Feature Scaling</label>
          <select value={scaling} onChange={(e) => setScaling(e.target.value)}>
            <option value="none">None</option>
            <option value="standard">Standard</option>
            <option value="robust">Robust</option>
            <option value="quantile_normal">Quantile Normal</option>
          </select>
        </div>

        <div className="hitl-group">
          <label>Categorical Encoding</label>
          <select value={encoding} onChange={(e) => setEncoding(e.target.value)}>
            <option value="target">Target Encoding</option>
            <option value="ordinal">Ordinal Encoding</option>
            <option value="onehot">One-Hot Encoding</option>
          </select>
        </div>

        <div className="hitl-group">
          <label>Imputation Strategy</label>
          <select value={missingStrategy} onChange={(e) => setMissingStrategy(e.target.value)}>
            <option value="median">Median</option>
            <option value="mean">Mean</option>
          </select>
        </div>

        <div className="hitl-group full-width">
          <label>Drop Features (comma-separated)</label>
          <input
            type="text"
            value={dropFeatures}
            placeholder="e.g. id, first_name"
            onChange={(e) => setDropFeatures(e.target.value)}
          />
        </div>

        <div className="hitl-group">
          <label>PCA Components</label>
          <input
            type="number"
            min="0"
            value={pcaComponents}
            onChange={(e) => setPcaComponents(Number(e.target.value))}
          />
        </div>

        <div className="hitl-group">
          <label>SMOTE K Neighbors</label>
          <input
            type="number"
            min="1"
            value={smoteK}
            onChange={(e) => setSmoteK(Number(e.target.value))}
          />
        </div>

        <div className="hitl-group">
          <label>Augment Multiplier</label>
          <input
            type="number"
            min="1"
            value={augmentationMultiplier}
            onChange={(e) => setAugmentationMultiplier(Number(e.target.value))}
          />
        </div>

        <div className="hitl-group">
          <label>Mixup Alpha</label>
          <input
            type="number"
            step="0.1"
            min="0"
            value={mixupAlpha}
            onChange={(e) => setMixupAlpha(Number(e.target.value))}
          />
        </div>

        <div className="hitl-group full-width checkbox-grid">
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={polynomial}
              onChange={(e) => setPolynomial(e.target.checked)}
            />
            <span>Create Polynomial Features</span>
          </label>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={addPhysicsFeatures}
              onChange={(e) => setAddPhysicsFeatures(e.target.checked)}
            />
            <span>Inject Physics/Domain Features</span>
          </label>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={addMissingnessIndicators}
              onChange={(e) => setAddMissingnessIndicators(e.target.checked)}
            />
            <span>Add Missingness Indicators</span>
          </label>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={useClassWeight}
              onChange={(e) => setUseClassWeight(e.target.checked)}
            />
            <span>Use Class Weights in Training</span>
          </label>
        </div>
      </div>

      <button
        className="primary-button resume-button"
        onClick={handleSubmit}
        disabled={submitting}
      >
        {submitting ? "Resuming Swarm..." : "Resume Swarm with Revised Plan"}
      </button>
    </div>
  );
}
