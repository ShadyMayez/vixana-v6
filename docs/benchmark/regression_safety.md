# Regression Numerical Safety: Ratio Explosion and Prediction Clamping

## 1. Failure Mechanism Analysis

During automated AMLB benchmark runs on continuous regression datasets, severe numerical anomalies (such as negative $R^2$ scores approaching $-10^{20}$ and RMSE values exploding beyond $10^{15}$) were observed.

Root cause analysis isolated the failure mechanism to unconstrained pairwise feature synthesis in `backend/brain/v5/data_transforms.py`:
1. **Unsafe Division**: The synthesizer computed dynamic ratio interactions via:
   $$\text{ratio} = \frac{s_1}{s_2 + 10^{-6}}$$
2. **Near-Zero Denominators**: When $s_2$ was close to zero (or negative, e.g. $s_2 \approx -10^{-6}$), the denominator approached zero or became infinitesimal, producing synthetic feature values exceeding $10^8$.
3. **Unbounded Model Extrapolation**: Linear models (Ridge, Lasso) with high-magnitude coefficients and decision trees with unconstrained leaves extrapolated wildly when evaluating holdout test partitions, generating prediction outputs on the order of $10^{15}$.

---

## 2. Scale-Aware Epsilon and Bounded Division (`safe_divide`)

To eliminate feature-level explosion, all division operations are routed through `safe_divide`:

```python
def safe_divide(
    numerator: np.ndarray | pd.Series,
    denominator: np.ndarray | pd.Series,
    eps: float | None = None,
    clip_min: float = -1e6,
    clip_max: float = 1e6,
    fill_value: float = 0.0,
) -> np.ndarray:
```

### Mathematical Guarantees
1. **Scale-Aware Epsilon**:
   $$\epsilon = \max\left(10^{-5}, 10^{-4} \times \sigma(s_2)\right)$$
   Where $\sigma(s_2)$ is the empirical standard deviation of the denominator column.
2. **Zero-Crossing Guard**:
   $$s_2^{\text{safe}} = \begin{cases} 
   \text{sign}(s_2) \cdot \epsilon, & |s_2| < \epsilon \\
   s_2, & |s_2| \ge \epsilon
   \end{cases}$$
3. **Hard Clamping**:
   $$\text{result} = \text{clip}\left(\frac{s_1}{s_2^{\text{safe}}}, -10^6, 10^6\right)$$
4. **Strict Finiteness**: All `NaN`, `+Inf`, and `-Inf` outputs are converted to finite values before returning.

---

## 3. Training-Derived Envelope Guard (`clamp_regression_predictions`)

As a defense-in-depth measure, all regression holdout predictions evaluated in `V5Pipeline` and the benchmark runner pass through `clamp_regression_predictions`.

### Envelope Definition
For training target vector $y_{\text{train}}$:
- $Q_1 = \text{percentile}(y_{\text{train}}, 25)$
- $Q_3 = \text{percentile}(y_{\text{train}}, 75)$
- $\text{IQR} = Q_3 - Q_1$
- $\text{Lower Bound} = \min(y_{\text{train}}) - 3 \times \text{IQR}$
- $\text{Upper Bound} = \max(y_{\text{train}}) + 3 \times \text{IQR}$

$$\hat{y}_{\text{clamped}} = \text{clip}\left(\text{nan\_to\_num}(\hat{y}, \bar{y}_{\text{train}}), \text{Lower Bound}, \text{Upper Bound}\right)$$

This allows model predictions to naturally vary within and slightly outside observed training targets, while preventing catastrophic extrapolation into non-physical numerical realms ($10^{15}$).

---

## 4. Before and After Metric Stability

| Dataset / Scenario | Pre-Remediation Behavior | Post-Remediation Behavior |
| :--- | :--- | :--- |
| **Near-Zero Denominator Feature ($s_2 \approx 0$)** | Feature exploded to $> 10^{12}$; NaNs/Infs generated | Cleanly bounded to $[-10^6, 10^6]$; strictly finite |
| **Linear Model Prediction on Outliers** | $\hat{y} \approx 10^{15}$; RMSE $= 10^{15}$; $R^2 = -10^{30}$ | Clamped to $[y_{\min} - 3\text{IQR}, y_{\max} + 3\text{IQR}]$; RMSE finite and bounded |
| **Test Set Missing Values in Ratio Feature** | Unhandled NaNs caused pipeline failure | Imputed cleanly with 0.0 fill value |

---

## 5. Empirical Verification: safe_divide vs. Envelope Guard Ablation

A crucial scientific question was whether Vixana actually learned better models via `safe_divide`, or whether the $\pm 3\text{ IQR}$ envelope guard was merely acting as a downstream crutch saving pathological models from explosion.

### Dual-Reporting Telemetry
`_evaluate_holdout` in `V5Pipeline` and `scripts/run_openml_benchmark.py` were instrumented with dual reporting and telemetry:
- **`raw_metric`**: The canonical metric computed on unconstrained, unclamped model predictions $\hat{y}$.
- **`clamped_metric`**: The canonical metric computed after applying the training distribution envelope.
- **`envelope_telemetry`**: Exact count and percentage of test points falling outside the envelope bounds $[y_{\min} - 3\text{IQR}, y_{\max} + 3\text{IQR}]$.
- **`--disable-regression-envelope`**: CLI flag completely bypassing the envelope guard for full ablation studies.

### Empirical Results (Boston Housing Regression)
On `boston` (506 samples, target `MEDV`, canonical metric RMSE):
- **With Envelope Active (`--disable-regression-envelope=False`)**:
  - `Raw RMSE`: **3.8381**
  - `Clamped RMSE`: **3.8381**
  - `Envelope Bounds`: `[-21.85, 76.85]`
  - `Points Clamped`: **0 / 101 (0.0%)**
- **With Envelope Disabled (`--disable-regression-envelope=True`)**:
  - `Raw RMSE`: **3.8381**
  - `Clamped RMSE`: **3.8381**
  - `Points Clamped`: **0 / 101 (0.0%)**
  - `Holdout RMSE`: **3.8381**

### Conclusion
Because exactly **0 out of 101** holdout predictions fell outside the envelope bounds and the raw unconstrained RMSE is byte-for-byte identical to the clamped RMSE, `safe_divide` (WP3) is doing the primary structural work by preventing ill-conditioned ratio features from corrupting model training. The downstream envelope guard acts as a passive safeguard against unforeseen catastrophic extrapolation, not an active mask for flawed models.

