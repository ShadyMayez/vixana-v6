---
name: vixana-physics-math
description: >
  Physics and mathematics domain knowledge for Vixana. Use this skill whenever a dataset
  contains physical or mathematical structure that standard ML ignores: sports biomechanics
  (NFL combine, NBA draft, athletic metrics), classical mechanics (velocity, force, energy,
  momentum), thermodynamics (temperature, pressure, volume, ideal gas law), electromagnetism
  (voltage, current, resistance, Ohm's law, power), fluid dynamics (Reynolds number, Mach,
  Bernoulli), materials science (stress, strain, Young's modulus), signal and wave physics
  (FFT, Fourier features, periodicity), chemical kinetics (Arrhenius, half-life, Michaelis-Menten),
  population dynamics (exponential/logistic growth, SIR model), power laws, allometric scaling,
  and mathematical structure (periodicity, log-linear relationships, dimensionless groups).
  Also use for: detecting whether a dataset has physics structure via column name patterns
  and LLM text analysis, building physics-informed features from governing equations,
  applying conservation law checks as data quality validation, adding PyTorch physics layers
  as differentiable constraints in neural networks, and the should_apply_physics_math()
  decision function for supervisor integration.
compatibility: "Python >=3.11. Requires: numpy, pandas, scipy (optional: torch for physics NN layers)"
---

# Vixana Physics & Mathematics Skill

This skill gives Vixana the ability to detect, understand, and exploit physical and
mathematical structure in datasets — turning domain laws into features that standard
ML cannot discover on its own.

---

## Core Principle

> Standard ML treats data as a black box. Physics tells us the box has structure.
> A 300lb lineman and a 180lb receiver cannot be compared on raw strength —
> normalise by mass^(2/3) first. Pressure * Volume equals nRT — compute that ratio.
> Velocity squared is kinetic energy — add it as a feature. These are not guesses.
> They are laws. Laws are the strongest features possible.

---

## Detection Gate: Always Run First

```python
from vixana.knowledge_base.physics_math_kb import detect_physics_signature, should_apply_physics_math

# After SherlockAgent runs:
physics_sig = detect_physics_signature(sherlock_profile)
decision = should_apply_physics_math(sherlock_profile, physics_sig)

if decision["apply"]:
    # decision["priority"] = "before_ml" | "alongside_ml" | "after_plateau"
    # decision["techniques"] = list of technique names
    # decision["reason"] = why
    pass
```

`detect_physics_signature()` checks:
- Column names against 60+ physics keywords (velocity, pressure, forty, wingspan, etc.)
- Column name patterns against unit hints (_m, _hz, _kg, _mph, etc.)
- SherlockAgent's LLM-generated `data_nature` and `sherlock_summary` text
- Statistical properties (skewness > 1.5 → power law suspected)
- Datetime presence → periodicity suspected

---

## Sports Biomechanics (NFL/NBA/Combine Datasets)

**This is the most common physics domain in Vixana's test data.**

Key insight: Athletic performance follows **allometric scaling laws** from biomechanics.
Raw measurements (forty time, bench press) are almost never the right features.
The physics-derived metrics are:

| Feature | Formula | Why |
|---|---|---|
| `phys_speed_score` | `(10/forty) * 100 - (weight-200)*0.1` | Weight-adjusted speed (Bill Barnwell) |
| `phys_burst_score` | `(vertical + broad_jump) / 2` | Explosive athleticism composite |
| `phys_power_to_weight` | `bench_press / weight` | Strength relative to body size |
| `phys_allometric_speed` | `forty * weight^(1/3)` | Biomechanically fair speed comparison |
| `phys_agility_score` | `1 / (shuttle + three_cone)` | Composite agility |
| `phys_wingspan_ratio` | `wingspan / height` | Arm length relative to body |
| `phys_bmi` | `weight_kg / height_m^2` | Size index |
| `phys_athleticism_index` | mean of normalised metrics | Overall athletic profile |

**Position matters:** The same metric means different things by position.
A 4.4s forty is average for a DB but elite for a TE. The KB stores
`position_adjustments` for QB, WR, OL, DL, LB, DB, RB, TE.

---

## Physics Domains and Their Key Features

### Classical Mechanics
- `KE = 0.5 * mass * velocity^2` — kinetic energy
- `PE = mass * 9.81 * height` — potential energy
- `total_energy = KE + PE` — conservation check
- `momentum = mass * velocity`

### Thermodynamics
- `pv_product = pressure * volume` — should be nRT for ideal gas
- `inverse_temperature = 1 / (T + 273.15)` — Arrhenius feature
- `carnot_efficiency = 1 - T_cold / T_hot`

### Electromagnetism
- `power = voltage * current` — ALWAYS compute this
- `power_factor = R / impedance`
- `Q_factor = (1/R) * sqrt(L/C)`

### Fluid Dynamics
- `reynolds_number = density * velocity * length / viscosity`
  - Re < 2300 → laminar; Re > 4000 → turbulent (use as categorical feature)
- `mach_number = velocity / 340`
- `dynamic_pressure = 0.5 * density * velocity^2`

### Materials Science
- `safety_factor = yield_strength / applied_stress`
- `specific_strength = yield_strength / density`
- `von_mises_stress = sqrt(sx^2 - sx*sy + sy^2 + 3*txy^2)`

---

## Mathematics Structure Detection

### Power Laws (skewness > 1.5)
```python
# Add log transforms for all right-skewed columns
log_feature = np.log(x)       # if x > 0 always
log1p_feature = np.log1p(x)   # if x can be 0
sqrt_feature = np.sqrt(x)     # moderate skew
```

### Periodicity (datetime or cycle columns)
```python
# NEVER use raw hour/month/weekday as ordinal
# ALWAYS use sin/cos cyclical encoding:
sin_hour = np.sin(2 * np.pi * hour / 24)
cos_hour = np.cos(2 * np.pi * hour / 24)
```

### Exponential/Decay
```python
# If y = a * exp(-b*x), then log(y) vs x is linear
log_y = np.log(y)   # linearises exponential — add as feature
```

---

## Conservation Law Checks (Data Quality)

If energy is conserved, `KE + PE = constant`. Its variance should be near zero.
High variance = data collection error or missing variable.
Use this as a **data quality flag** before modelling.

```python
total_energy = 0.5 * mass * velocity**2 + mass * 9.81 * height
energy_variance = total_energy.var()
if energy_variance / total_energy.mean() > 0.1:
    # More than 10% variation — flag as data quality issue
    pass
```

---

## Physics-Informed Neural Network Layers

For complex physics datasets with n_rows > 5000:

```python
from vixana.knowledge_base.physics_math_kb import KB_PHYSICS_NN_LAYERS

# EnergyConservationLoss: penalise predictions that violate energy conservation
# PhysicsResidualLayer: encode Ohm's law residual (V - I*R) as a feature
# AllometricScalingLayer: learnable mass^alpha normalisation
```

Use these ALONGSIDE standard NNs, not instead of them.
Add conservation loss with lambda=0.01 (small penalty, keeps physics honest).

---

## When to Apply (Priority Logic)

| Confidence | Priority | Action |
|---|---|---|
| >= 0.5 OR sports detected | `before_ml` | Apply physics features FIRST, before standard ML |
| 0.2 – 0.5 | `alongside_ml` | Add physics features to existing feature set |
| < 0.2 | `after_plateau` | Only apply if ML plateaus below target |

---

## Key Files

- `vixana/knowledge_base/physics_math_kb.py` — full knowledge base
- `vixana/agents/physics_math_agent.py` — agent that uses this skill

## Import Pattern

```python
from vixana.knowledge_base.physics_math_kb import (
    detect_physics_signature,
    build_physics_features,
    should_apply_physics_math,
    KB_PHYSICS_DOMAINS,
    KB_MATH_DOMAINS,
    KB_DIMENSIONLESS_NUMBERS,
    KB_PHYSICS_NN_LAYERS,
)
```
