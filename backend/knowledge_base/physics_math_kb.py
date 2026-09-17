# Vixana Physics & Mathematics Knowledge Base
# vixana/knowledge_base/physics_math_kb.py
# Imported by PhysicsMathAgent at runtime.
# This is executable knowledge — not documentation.

"""
VIXANA PHYSICS & MATHEMATICS KNOWLEDGE BASE v1.0
=================================================
Purpose: Detect when a dataset has physical or mathematical structure,
and apply the correct physics-informed or mathematics-grounded techniques
to dramatically improve model accuracy beyond what standard ML can achieve.

Core Insight: Many real-world datasets come from physical processes, equations,
or mathematical relationships. Standard ML treats them as black boxes. This KB
teaches Vixana to READ the data's structure and apply domain laws as constraints,
transformations, or features — turning physical knowledge into accuracy.

Sections:
  1. DATASET FINGERPRINTING — how to detect physics/math in raw data
  2. PHYSICS DOMAINS — which physics laws apply to which dataset signatures
  3. MATHEMATICS DOMAINS — algebraic, statistical, geometric patterns in data
  4. PHYSICS-INFORMED TRANSFORMATIONS — how to encode physical laws as features
  5. CONSERVATION LAW CHECKS — validate data against physical constraints
  6. DIMENSIONLESS NUMBER LIBRARY — Reynolds, Mach, Froude, etc.
  7. DIFFERENTIAL EQUATION FEATURES — encode ODE/PDE solutions as features
  8. SYMMETRY AND INVARIANCE — rotational, translational, scale invariance
  9. SIGNAL PROCESSING FEATURES — FFT, wavelets for temporal/spatial physics data
  10. MATHEMATICAL STRUCTURE DETECTION — power laws, exponentials, periodicity
  11. WHEN TO USE WHAT — decision function for SherlockAgent integration
  12. PYTORCH PHYSICS LAYERS — differentiable physics constraints in NNs
"""

import numpy as np
from typing import Optional


# ─── SECTION 1: DATASET FINGERPRINTING ───────────────────────────────────────
# Sherlock calls detect_physics_signature(profile) to check if the dataset
# has physical or mathematical structure before standard ML runs.

PHYSICS_KEYWORDS = {
    # Mechanics
    "velocity", "speed", "acceleration", "force", "mass", "momentum",
    "energy", "power", "torque", "angular", "inertia", "gravity",
    # Thermodynamics
    "temperature", "pressure", "volume", "entropy", "enthalpy", "heat",
    "thermal", "specific_heat", "conductivity", "viscosity",
    # Electromagnetism
    "voltage", "current", "resistance", "capacitance", "inductance",
    "electric", "magnetic", "flux", "field", "charge", "frequency",
    # Fluid dynamics
    "flow", "reynolds", "mach", "drag", "lift", "turbulence",
    "density", "viscous", "laminar", "compressible",
    # Optics / wave
    "wavelength", "amplitude", "phase", "frequency", "spectrum",
    "intensity", "refraction", "diffraction",
    # Chemistry / materials
    "concentration", "molar", "reaction_rate", "ph", "catalyst",
    "stress", "strain", "yield", "modulus", "hardness",
    # Biology / bio-physics
    "growth_rate", "population", "decay", "half_life", "dose",
    # Astronomy
    "luminosity", "magnitude", "redshift", "parallax", "orbital",
    # Sports / biomechanics (athletic datasets like Vixana's Drafted)
    "sprint", "jump", "throw", "height", "weight", "wingspan", "reach",
    "vertical", "broad_jump", "shuttle", "forty", "bench_press",
    "combine", "draft", "position", "nfl", "nba", "mlb", "nhl",
}

MATH_KEYWORDS = {
    "ratio", "rate", "index", "score", "percentile", "rank",
    "log", "exp", "sqrt", "squared", "normalized", "scaled",
    "delta", "diff", "change", "trend", "cumulative", "rolling",
    "fourier", "wavelet", "frequency", "period", "cycle",
    "dimension", "coordinate", "angle", "distance", "area", "volume",
}

PHYSICS_COLUMN_PATTERNS = {
    # Pattern: (unit hint, physical quantity, likely domain)
    r".*_m$|.*_meter|.*_km":         ("length", "mechanics"),
    r".*_s$|.*_sec|.*_time|.*_ms":   ("time", "mechanics"),
    r".*_kg|.*_mass|.*_weight":       ("mass", "mechanics"),
    r".*_k$|.*_kelvin|.*_celsius|.*_temp": ("temperature", "thermodynamics"),
    r".*_pa|.*_pressure|.*_bar":      ("pressure", "thermodynamics"),
    r".*_v$|.*_volt|.*_voltage":      ("voltage", "electromagnetism"),
    r".*_a$|.*_amp|.*_current":       ("current", "electromagnetism"),
    r".*_hz|.*_frequency|.*_freq":    ("frequency", "wave"),
    r".*_db|.*_decibel|.*_sound":     ("sound_level", "acoustics"),
    r".*_rpm|.*_rotation|.*_angular": ("angular_velocity", "mechanics"),
    r".*_mph|.*_kmh|.*_speed|.*_vel": ("velocity", "mechanics"),
    r".*_g$|.*_gravity|.*_accel":     ("acceleration", "mechanics"),
    r".*_mpa|.*_stress|.*_strain":    ("stress_strain", "materials"),
}


def detect_physics_signature(profile: dict) -> dict:
    """
    Analyzes dataset profile from SherlockAgent to detect physics/math structure.
    Returns a detailed signature used by all downstream physics agents.

    Args:
        profile: SherlockAgent output dict with keys:
                 column_names, dtypes, n_rows, n_cols, task_type,
                 numeric_cols, categorical_cols, datetime_cols,
                 data_nature (LLM text), sherlock_summary

    Returns:
        {
          "has_physics": bool,
          "has_math": bool,
          "confidence": float (0-1),
          "detected_domains": list[str],
          "detected_columns": dict,  # col -> {quantity, domain, unit}
          "recommended_techniques": list[str],
          "sports_biomechanics": bool,
          "time_series_physics": bool,
          "conservation_laws_applicable": list[str],
          "dimensionless_numbers_applicable": list[str],
          "power_law_suspected": bool,
          "periodicity_suspected": bool,
          "reason": str,
        }
    """
    import re
    col_names = [c.lower() for c in profile.get("column_names", [])]
    data_nature = profile.get("data_nature", "").lower()
    sherlock_summary = profile.get("sherlock_summary", "").lower()

    matched_physics = set()
    matched_math = set()
    detected_columns = {}
    detected_domains = set()

    # Check column names against keyword sets
    for col in col_names:
        for kw in PHYSICS_KEYWORDS:
            if kw in col:
                matched_physics.add(kw)
        for kw in MATH_KEYWORDS:
            if kw in col:
                matched_math.add(kw)

    # Check column patterns for unit hints
    for col in col_names:
        for pattern, (quantity, domain) in PHYSICS_COLUMN_PATTERNS.items():
            if re.match(pattern, col):
                detected_columns[col] = {"quantity": quantity, "domain": domain}
                detected_domains.add(domain)

    # Check LLM-generated text from Sherlock
    text_all = data_nature + " " + sherlock_summary
    for kw in PHYSICS_KEYWORDS:
        if kw in text_all:
            matched_physics.add(kw)

    # Sports / biomechanics detection (special case — includes Drafted dataset)
    sports_kw = {"sprint", "jump", "throw", "vertical", "broad_jump", "shuttle",
                 "forty", "bench_press", "combine", "draft", "position",
                 "height", "weight", "wingspan", "reach", "nfl", "nba"}
    is_sports = len(matched_physics & sports_kw) >= 2
    if is_sports:
        detected_domains.add("sports_biomechanics")

    # Time series physics
    is_ts_physics = (profile.get("suspected_time_series", False) and
                     len(matched_physics) > 0)

    # Power law detection
    numeric_skews = list(profile.get("numeric_skewness", {}).values())
    power_law_suspected = (len(numeric_skews) > 0 and
                           np.median([abs(s) for s in numeric_skews]) > 1.5)

    # Periodicity detection
    periodicity_suspected = (profile.get("has_datetime_cols", False) or
                             "frequency" in matched_physics or
                             "cycle" in matched_math)

    # Confidence
    n_physics_signals = (len(matched_physics) + len(detected_columns) +
                         (3 if is_sports else 0))
    confidence = min(1.0, n_physics_signals / 10.0)

    has_physics = confidence >= 0.2 or is_sports
    has_math = len(matched_math) >= 3

    # Recommended techniques based on detected domains
    techniques = _recommend_techniques(
        detected_domains, is_sports, is_ts_physics,
        power_law_suspected, periodicity_suspected, profile
    )

    return {
        "has_physics": has_physics,
        "has_math": has_math,
        "confidence": confidence,
        "detected_domains": list(detected_domains),
        "detected_columns": detected_columns,
        "matched_keywords": list(matched_physics | matched_math),
        "recommended_techniques": techniques,
        "sports_biomechanics": is_sports,
        "time_series_physics": is_ts_physics,
        "conservation_laws_applicable": _get_conservation_laws(detected_domains),
        "dimensionless_numbers_applicable": _get_dimensionless_numbers(detected_domains),
        "power_law_suspected": power_law_suspected,
        "periodicity_suspected": periodicity_suspected,
        "reason": (f"Detected {len(matched_physics)} physics keywords, "
                   f"{len(detected_columns)} unit-pattern columns, "
                   f"domains={list(detected_domains)}, sports={is_sports}"),
    }


def _recommend_techniques(domains, is_sports, is_ts, power_law, periodic, profile):
    techniques = []
    n_rows = profile.get("n_rows", 0)

    if is_sports:
        techniques += [
            "SPORTS_COMPOSITE_FEATURES",
            "BODY_MASS_INDEX_FEATURES",
            "POWER_TO_WEIGHT_RATIO",
            "POSITION_SPECIFIC_NORMALISATION",
            "ATHLETIC_EFFICIENCY_METRICS",
            "ALLOMETRIC_SCALING",
        ]
    if "mechanics" in domains:
        techniques += ["KINEMATIC_FEATURES", "ENERGY_FEATURES", "MOMENTUM_FEATURES"]
    if "thermodynamics" in domains:
        techniques += ["THERMODYNAMIC_STATE_FEATURES", "EQUATION_OF_STATE_FEATURES"]
    if "electromagnetism" in domains:
        techniques += ["CIRCUIT_LAW_FEATURES", "POWER_FACTOR_FEATURES"]
    if "fluid_dynamics" in domains:
        techniques += ["REYNOLDS_NUMBER", "DIMENSIONLESS_GROUPS"]
    if "materials" in domains:
        techniques += ["STRESS_STRAIN_FEATURES", "YIELD_CRITERION_FEATURES"]
    if power_law:
        techniques += ["LOG_TRANSFORM", "POWER_LAW_FEATURES", "BOX_COX_TRANSFORM"]
    if periodic:
        techniques += ["FOURIER_FEATURES", "CYCLICAL_ENCODING", "WAVELET_FEATURES"]
    if is_ts:
        techniques += ["PHYSICS_LAG_FEATURES", "DERIVATIVE_FEATURES"]
    if n_rows > 5000:
        techniques += ["PHYSICS_INFORMED_NN"]

    return list(dict.fromkeys(techniques))  # preserve order, remove duplicates


def _get_conservation_laws(domains):
    laws = []
    if "mechanics" in domains:
        laws += ["conservation_of_energy", "conservation_of_momentum",
                 "conservation_of_angular_momentum"]
    if "thermodynamics" in domains:
        laws += ["conservation_of_energy", "first_law_thermodynamics",
                 "ideal_gas_law"]
    if "electromagnetism" in domains:
        laws += ["kirchhoffs_voltage_law", "kirchhoffs_current_law"]
    if "fluid_dynamics" in domains:
        laws += ["continuity_equation", "bernoulli_equation"]
    return laws


def _get_dimensionless_numbers(domains):
    numbers = []
    if "fluid_dynamics" in domains or "mechanics" in domains:
        numbers += ["Reynolds", "Froude", "Mach", "Strouhal"]
    if "thermodynamics" in domains:
        numbers += ["Prandtl", "Nusselt", "Grashof", "Biot"]
    if "electromagnetism" in domains:
        numbers += ["Q_factor", "power_factor"]
    return numbers


# ─── SECTION 2: PHYSICS DOMAINS ──────────────────────────────────────────────

KB_PHYSICS_DOMAINS = {

    "sports_biomechanics": {
        "description": "Human athletic performance data — NFL combine, NBA draft, sports metrics.",
        "trigger_columns": ["height", "weight", "speed", "vertical", "forty", "wingspan",
                             "broad_jump", "shuttle", "bench_press", "reach", "bmi"],
        "governing_principles": [
            "Allometric scaling: athletic performance scales with body mass^(2/3) not linearly.",
            "Power-to-weight ratio: strength must be normalised by body mass for fair comparison.",
            "Biomechanical efficiency: combination metrics reveal performance better than raw numbers.",
            "Position specificity: the same measurement means different things for different positions.",
            "Gaussian mixture: athletes cluster by position/role, not continuous distribution.",
        ],
        "key_transformations": [
            "BMI = weight_kg / height_m^2",
            "power_index = bench_press * weight / height",
            "speed_score = (10.0 / forty_time) * 100  (NFL speed score formula)",
            "burst_score = vertical_inches + broad_jump_inches / 2",
            "relative_speed = forty_time / weight^(1/3)  (allometric)",
            "agility_score = 1 / (shuttle_time + three_cone_time)",
            "wingspan_ratio = wingspan / height",
            "reach_to_height = reach / height",
        ],
        "position_adjustments": {
            "QB":   {"key_metrics": ["arm_strength", "accuracy", "agility"],
                     "normalise_by": "none"},
            "WR":   {"key_metrics": ["speed_score", "burst_score", "wingspan_ratio"],
                     "normalise_by": "weight"},
            "OL":   {"key_metrics": ["bench_press", "power_index", "wingspan"],
                     "normalise_by": "height"},
            "DL":   {"key_metrics": ["power_index", "get_off", "burst_score"],
                     "normalise_by": "weight"},
            "LB":   {"key_metrics": ["speed_score", "agility_score", "burst_score"],
                     "normalise_by": "weight"},
            "DB":   {"key_metrics": ["speed_score", "burst_score", "agility_score"],
                     "normalise_by": "weight"},
            "RB":   {"key_metrics": ["speed_score", "burst_score", "agility_score"],
                     "normalise_by": "weight"},
            "TE":   {"key_metrics": ["speed_score", "burst_score", "wingspan_ratio"],
                     "normalise_by": "weight"},
        },
        "known_derived_metrics": {
            "speed_score": "Bill Barnwell NFL speed score: (200 - weight_lbs) * 0.1 + (100 / forty_40) * 10",
            "burst_score": "Lance Zierlein: vertical + broad_jump / 2",
            "agility_score": "Composite of 3-cone and shuttle",
            "bmi": "Standard BMI",
            "relative_athletic_score": "RAS: normalise all metrics to 0-10 scale by position",
        },
        "physics_insight": (
            "Athletic performance follows allometric scaling laws from biomechanics. "
            "A 300lb lineman and a 180lb receiver cannot be compared on raw strength — "
            "normalise by mass^(2/3) for fair comparison. "
            "Speed and agility metrics follow inverse relationships with mass. "
            "The position column is NOT just a category — it defines which physical "
            "regime the athlete operates in, and metrics should be interpreted differently "
            "for each regime."
        ),
    },

    "classical_mechanics": {
        "description": "Kinematics, dynamics, energy, momentum — any system with position/velocity/force.",
        "trigger_columns": ["position", "velocity", "acceleration", "force", "mass",
                             "time", "displacement", "momentum", "energy", "power"],
        "governing_equations": {
            "kinematics": [
                "v = v0 + a*t",
                "x = x0 + v0*t + 0.5*a*t^2",
                "v^2 = v0^2 + 2*a*(x - x0)",
            ],
            "Newton_second": "F = m * a",
            "kinetic_energy": "KE = 0.5 * m * v^2",
            "potential_energy": "PE = m * g * h  (g = 9.81 m/s^2)",
            "momentum": "p = m * v",
            "work_energy": "W = F * d * cos(theta)",
            "power": "P = F * v = dE/dt",
        },
        "conservation_laws": [
            "total_energy = KE + PE = constant (no friction)",
            "momentum_before = momentum_after (elastic collision)",
        ],
        "derived_features": [
            "KE = 0.5 * mass * velocity^2",
            "PE = mass * 9.81 * height",
            "total_energy = KE + PE",
            "momentum = mass * velocity",
            "power = force * velocity",
            "energy_ratio = KE / (KE + PE)",
            "velocity_from_height = sqrt(2 * 9.81 * height)",
        ],
        "physics_insight": (
            "If you have velocity and mass, compute KE. If you have height and mass, compute PE. "
            "If energy is conserved, total_energy should be constant — its variance is a data quality signal. "
            "Derived energy/momentum features often have much higher predictive power than raw measurements."
        ),
    },

    "thermodynamics": {
        "description": "Heat, temperature, pressure, volume systems — engines, materials, HVAC.",
        "governing_equations": {
            "ideal_gas_law": "P * V = n * R * T  (R = 8.314 J/mol/K)",
            "first_law":     "delta_U = Q - W",
            "entropy":       "delta_S = Q_rev / T",
            "heat_capacity": "Q = m * c * delta_T",
            "efficiency":    "eta = 1 - T_cold / T_hot  (Carnot)",
            "fourier_heat":  "q = -k * dT/dx",
        },
        "derived_features": [
            "pv_product = pressure * volume  (should be constant at fixed T for ideal gas)",
            "specific_volume = volume / mass",
            "reduced_temperature = temperature / T_critical",
            "reduced_pressure = pressure / P_critical",
            "compressibility = P*V / (n*R*T)  (= 1 for ideal gas)",
            "carnot_efficiency = 1 - T_cold / T_hot",
        ],
        "physics_insight": (
            "Pressure * Volume = nRT is a fundamental constraint. Compute PV and compare to nRT. "
            "If they differ significantly, the gas is non-ideal and you need Van der Waals corrections. "
            "Temperature ratios (T_cold/T_hot) are more physically meaningful than absolute temperatures."
        ),
    },

    "electromagnetism": {
        "description": "Circuits, fields, waves — electrical engineering and electronics datasets.",
        "governing_equations": {
            "ohms_law":      "V = I * R",
            "power":         "P = V * I = I^2 * R = V^2 / R",
            "capacitor":     "Q = C * V;  I = C * dV/dt",
            "inductor":      "V = L * dI/dt",
            "resonance":     "f_res = 1 / (2*pi*sqrt(L*C))",
            "kirchhoff_V":   "sum(V) = 0 around any loop",
            "kirchhoff_I":   "sum(I) = 0 at any node",
        },
        "derived_features": [
            "power = voltage * current",
            "resistance = voltage / current  (Ohm's law check)",
            "impedance = sqrt(R^2 + (X_L - X_C)^2)",
            "power_factor = cos(phi) = R / impedance",
            "Q_factor = (1/R) * sqrt(L/C)",
            "energy_stored_capacitor = 0.5 * C * V^2",
            "energy_stored_inductor = 0.5 * L * I^2",
            "resonant_frequency = 1 / (2*pi*sqrt(L*C))",
        ],
        "physics_insight": (
            "If you have voltage and current columns, always compute power = V*I. "
            "Ohm's law V=IR lets you validate data quality: if R varies wildly, check for outliers. "
            "Power factor and impedance are almost always more predictive than raw V, I, R separately."
        ),
    },

    "fluid_dynamics": {
        "description": "Flow, pressure drop, turbulence — pipes, aerodynamics, weather.",
        "governing_equations": {
            "bernoulli":       "P + 0.5*rho*v^2 + rho*g*h = constant",
            "continuity":      "A1 * v1 = A2 * v2  (incompressible)",
            "reynolds_number": "Re = rho*v*L / mu",
            "mach_number":     "Ma = v / c_sound",
            "drag_force":      "F_D = 0.5 * rho * v^2 * C_D * A",
            "lift_force":      "F_L = 0.5 * rho * v^2 * C_L * A",
        },
        "derived_features": [
            "reynolds_number = density * velocity * length / viscosity",
            "mach_number = velocity / speed_of_sound  (340 m/s at 20°C)",
            "dynamic_pressure = 0.5 * density * velocity^2",
            "pressure_coefficient = (P - P_ref) / dynamic_pressure",
            "bernoulli_total = static_pressure + dynamic_pressure",
            "froude_number = velocity / sqrt(g * depth)",
            "strouhal_number = frequency * length / velocity",
        ],
        "flow_regimes": {
            "laminar":     "Re < 2300  (predictable, smooth)",
            "transitional": "2300 < Re < 4000  (unstable)",
            "turbulent":   "Re > 4000  (chaotic, model differently)",
        },
        "physics_insight": (
            "Reynolds number is the single most important dimensionless quantity in fluid dynamics. "
            "It separates laminar from turbulent regimes — add it as a categorical feature. "
            "Bernoulli's equation is a conservation law: if you have P and v, total = P + 0.5*rho*v^2 "
            "should be constant. Its deviation from constant is physically meaningful."
        ),
    },

    "materials_science": {
        "description": "Stress, strain, material properties — structural engineering, manufacturing.",
        "governing_equations": {
            "hookes_law":       "sigma = E * epsilon  (stress = Young's modulus * strain)",
            "yield_criterion":  "von Mises: sqrt(0.5*((s1-s2)^2+(s2-s3)^2+(s3-s1)^2)) >= sigma_yield",
            "fatigue_life":     "N = C / (delta_sigma)^m  (power law)",
            "thermal_stress":   "sigma_thermal = E * alpha * delta_T",
            "poisson_ratio":    "nu = -epsilon_transverse / epsilon_axial",
        },
        "derived_features": [
            "strain = (L - L0) / L0",
            "stress = force / area",
            "young_modulus = stress / strain  (linear region)",
            "von_mises_stress = sqrt(sx^2 - sx*sy + sy^2 + 3*txy^2)",
            "safety_factor = yield_strength / applied_stress",
            "specific_strength = yield_strength / density",
            "specific_stiffness = young_modulus / density",
        ],
        "physics_insight": (
            "Stress and strain are never equally predictive — their ratio (Young's modulus) is. "
            "Safety factor (yield / applied) is almost always more predictive than raw stress. "
            "Fatigue follows a power law: log(N) vs log(stress) is linear. Always log-transform both."
        ),
    },

    "signal_wave_physics": {
        "description": "Sound, light, radio, vibrations — any periodic or oscillatory data.",
        "governing_equations": {
            "wave":          "y(x,t) = A * sin(2*pi*(x/lambda - t/T))",
            "frequency":     "f = 1/T  (T = period)",
            "wave_speed":    "v = f * lambda",
            "energy_wave":   "E ~ A^2  (proportional to amplitude squared)",
            "decibel":       "dB = 20 * log10(A / A_ref)  (sound)",
            "doppler":       "f_obs = f_src * (v + v_obs) / (v + v_src)",
        },
        "derived_features": [
            "angular_frequency = 2 * pi * frequency",
            "period = 1 / frequency",
            "wavelength = wave_speed / frequency",
            "power_db = 10 * log10(power / reference_power)",
            "amplitude_db = 20 * log10(amplitude / reference_amplitude)",
            "phase_velocity = wavelength * frequency",
        ],
        "fourier_insight": (
            "Any periodic signal decomposes into sine/cosine components via Fourier transform. "
            "Apply FFT to time-domain signals and use dominant frequencies as features. "
            "Energy at specific frequencies is almost always more predictive than raw time series."
        ),
    },

    "chemical_kinetics": {
        "description": "Reaction rates, concentrations, equilibria — chemistry and biochemistry.",
        "governing_equations": {
            "arrhenius":     "k = A * exp(-Ea / (R*T))  (reaction rate constant)",
            "first_order":   "C(t) = C0 * exp(-k*t)",
            "half_life":     "t_half = ln(2) / k",
            "equilibrium":   "Keq = products / reactants",
            "michaelis_menten": "v = Vmax * [S] / (Km + [S])",
        },
        "derived_features": [
            "ln_concentration = log(concentration)  (linearises first-order kinetics)",
            "inverse_temperature = 1 / temperature  (Arrhenius plot)",
            "log_rate_constant = log(rate_constant)",
            "half_life = 0.693 / rate_constant",
            "reaction_progress = (C0 - C) / C0",
            "saturation_fraction = concentration / (Km + concentration)",
        ],
        "physics_insight": (
            "Arrhenius equation: log(k) vs 1/T is linear. Always plot/feature this. "
            "First-order reactions: log(C) vs time is linear. Log-transform concentration. "
            "Michaelis-Menten: saturation kinetics — the ratio [S]/(Km+[S]) is the true predictor."
        ),
    },

    "population_dynamics": {
        "description": "Growth, decay, predator-prey — biology, epidemiology, economics.",
        "governing_equations": {
            "exponential_growth": "N(t) = N0 * exp(r*t)",
            "logistic_growth":    "N(t) = K / (1 + ((K-N0)/N0) * exp(-r*t))",
            "sir_model":          "dS/dt = -beta*S*I, dI/dt = beta*S*I - gamma*I, dR/dt = gamma*I",
            "lotka_volterra":     "dx/dt = alpha*x - beta*x*y, dy/dt = delta*x*y - gamma*y",
        },
        "derived_features": [
            "log_population = log(N)  (linearises exponential growth)",
            "growth_rate = (N_t - N_{t-1}) / N_{t-1}",
            "saturation = N / K  (fraction of carrying capacity used)",
            "doubling_time = log(2) / growth_rate",
            "basic_reproduction_number = beta / gamma  (SIR model)",
        ],
        "physics_insight": (
            "Exponential growth: log(N) vs time is linear. Always log-transform population. "
            "Logistic growth: the saturation fraction N/K is far more predictive than raw N. "
            "Growth rate is almost always more important than absolute population level."
        ),
    },
}


# ─── SECTION 3: MATHEMATICS DOMAINS ──────────────────────────────────────────

KB_MATH_DOMAINS = {

    "power_law": {
        "description": "Many natural phenomena follow power laws: y = a * x^b.",
        "detection": [
            "log-log plot is linear",
            "data spans multiple orders of magnitude",
            "skewness > 2 in raw data, near 0 after log transform",
        ],
        "examples": [
            "City populations (Zipf's law)",
            "Income distribution (Pareto)",
            "Earthquake magnitudes (Gutenberg-Richter)",
            "Material fatigue life vs stress",
            "Biological allometry (mass vs metabolic rate)",
        ],
        "transformations": [
            "log_x = log(x + epsilon)  # log-transform both X and y",
            "sqrt_x = sqrt(x)          # moderate power law",
            "x_squared = x^2           # inverse relationship",
            "box_cox = (x^lambda - 1) / lambda  # generalised",
        ],
        "fitting": "After log-transform, fit linear regression: log(y) = b*log(x) + log(a)",
        "feature_engineering": [
            "Always add log(x) for any right-skewed feature",
            "Add x^2 or sqrt(x) as alternatives",
            "Add log(x+1) if x can be zero",
        ],
        "math_insight": (
            "If Sherlock detects skewness > 1.5 in multiple columns, apply log-transform first. "
            "Power-law distributed features interact multiplicatively, not additively. "
            "On a log-log scale, the relationship becomes linear — much easier for any model."
        ),
    },

    "exponential_decay": {
        "description": "Radioactive decay, loan amortisation, signal attenuation: y = a * exp(-b*x).",
        "detection": ["semi-log plot (log(y) vs x) is linear", "y decreases asymptotically to 0"],
        "transformations": ["log_y = log(y) linearises the exponential"],
        "half_life_feature": "half_life = log(2) / decay_rate",
        "math_insight": "Always add log(y) as a target transformation for exponential relationships.",
    },

    "periodicity": {
        "description": "Repeating patterns — seasons, tides, oscillations.",
        "detection": [
            "autocorrelation at lag k > 0",
            "FFT shows dominant frequencies",
            "datetime column present with uniform spacing",
        ],
        "transformations": {
            "cyclical_encoding": [
                "sin_x = sin(2 * pi * x / period)",
                "cos_x = cos(2 * pi * x / period)",
                "Reason: avoids ordinal bias (Jan vs Dec are close, not far apart)",
            ],
            "fourier_features": [
                "For each dominant frequency f: add sin(2*pi*f*t), cos(2*pi*f*t)",
                "Use top K frequencies from FFT spectrum (K=5-20)",
            ],
        },
        "math_insight": (
            "Hour 0 and hour 23 are 1 hour apart, not 23. "
            "Never use raw hour/month/weekday as ordinal — always sin/cos encode. "
            "FFT on the target variable reveals dominant periods that should become features."
        ),
    },

    "geometry_topology": {
        "description": "Spatial data — coordinates, distances, areas, angles.",
        "derived_features": [
            "euclidean_dist = sqrt(sum((x_i - x_j)^2))",
            "manhattan_dist = sum(|x_i - x_j|)",
            "haversine_dist = 2*R*arcsin(sqrt(sin^2(dlat/2) + cos(lat1)*cos(lat2)*sin^2(dlon/2)))",
            "bearing = atan2(sin(dlon)*cos(lat2), cos(lat1)*sin(lat2)-sin(lat1)*cos(lat2)*cos(dlon))",
            "area_triangle = 0.5 * |x1*(y2-y3) + x2*(y3-y1) + x3*(y1-y2)|",
            "angle_between = arccos(dot(a,b) / (|a|*|b|))",
        ],
        "math_insight": (
            "Raw coordinates are rarely predictive. "
            "Distance from a meaningful reference point is almost always better. "
            "Polar coordinates (r, theta) often reveal structure hidden in Cartesian (x, y)."
        ),
    },

    "statistics_probability": {
        "description": "Statistical relationships, distributions, hypothesis testing.",
        "key_transformations": [
            "z_score = (x - mean) / std  (standardisation)",
            "percentile_rank = rank(x) / n  (uniform [0,1])",
            "logit = log(p / (1-p))  (for probabilities)",
            "log_odds_ratio = log(P(event) / P(no_event))",
            "coefficient_of_variation = std / mean  (relative variability)",
            "entropy = -sum(p * log(p))  (for distributions)",
        ],
        "math_insight": (
            "Percentile rank is often more informative than raw value — it captures "
            "the relative standing regardless of the original distribution. "
            "If a column is a probability, logit-transform it before modelling."
        ),
    },

    "linear_algebra": {
        "description": "Matrix structure, PCA, correlations — high-dimensional data.",
        "techniques": [
            "PCA: reduce correlated features to uncorrelated principal components",
            "SVD: matrix factorisation for latent factor extraction",
            "Gram matrix: feature interaction matrix G = X^T * X",
            "Mahalanobis distance: accounts for covariance structure",
            "Cosine similarity: angle between feature vectors",
        ],
        "when_to_apply": [
            "n_cols > 50 and multicollinearity detected",
            "Feature correlation matrix shows clusters of correlated features",
            "PCA retains >90% variance in <20 components",
        ],
        "math_insight": (
            "Correlated features waste model capacity. "
            "PCA whitening forces orthogonality — often improves NN training significantly. "
            "The first few principal components often capture physical modes (vibration modes, etc.)"
        ),
    },
}


# ─── SECTION 4: PHYSICS-INFORMED FEATURE ENGINEERING ─────────────────────────

def build_physics_features(df, physics_signature: dict, profile: dict) -> dict:
    """
    Takes a DataFrame and physics signature, returns a dict of new feature columns.
    Each feature is computed from the KB's governing equations.

    Usage:
        signature = detect_physics_signature(profile)
        new_features = build_physics_features(df, signature, profile)
        for col_name, values in new_features.items():
            df[col_name] = values

    Returns: dict of {feature_name: pd.Series or np.array}
    """
    import pandas as pd
    import numpy as np
    features = {}
    cols = {c.lower(): c for c in df.columns}  # lowercase -> original name map

    # ── SPORTS BIOMECHANICS FEATURES ─────────────────────────────────────────
    is_sports_sig = (
        physics_signature.get("sports_biomechanics")
        or physics_signature.get("add_physics_features")
        or physics_signature.get("physics_features")
        or any(k in cols for k in ["height", "weight", "sprint_40yd", "vertical_jump"])
    )
    if is_sports_sig:
        features.update(_build_sports_features(df, cols, profile.get("physics_unit_policy") or {}))

    # ── MECHANICS FEATURES ────────────────────────────────────────────────────
    if "classical_mechanics" in physics_signature.get("detected_domains", []):
        features.update(_build_mechanics_features(df, cols))

    # ── THERMODYNAMICS FEATURES ────────────────────────────────────────────────
    if "thermodynamics" in physics_signature.get("detected_domains", []):
        features.update(_build_thermo_features(df, cols))

    # ── ELECTROMAGNETISM FEATURES ─────────────────────────────────────────────
    if "electromagnetism" in physics_signature.get("detected_domains", []):
        features.update(_build_em_features(df, cols))

    # ── FLUID DYNAMICS FEATURES ───────────────────────────────────────────────
    if "fluid_dynamics" in physics_signature.get("detected_domains", []):
        features.update(_build_fluid_features(df, cols))

    # ── MATERIALS SCIENCE FEATURES ────────────────────────────────────────────
    if "materials" in physics_signature.get("detected_domains", []):
        features.update(_build_materials_features(df, cols))

    # ── SIGNAL / WAVE FEATURES ────────────────────────────────────────────────
    if "signal_wave_physics" in physics_signature.get("detected_domains", []):
        features.update(_build_signal_features(df, cols))

    # ── CHEMISTRY FEATURES ────────────────────────────────────────────────────
    if "chemical_kinetics" in physics_signature.get("detected_domains", []):
        features.update(_build_chemistry_features(df, cols))

    # ── POWER LAW / PERIODICITY FEATURES ─────────────────────────────────────
    if physics_signature.get("power_law_suspected"):
        features.update(_build_power_law_features(df, profile))

    if physics_signature.get("periodicity_suspected"):
        features.update(_build_periodicity_features(df, profile))

    return features


def _first_available(getter, *names):
    for name in names:
        series = getter(name)
        if series is not None:
            return series
    return None


def _build_sports_features(df, cols, unit_policy=None):
    """
    NFL/NBA/sports biomechanics features.
    Based on known scouts' metrics and biomechanics research.
    """
    import pandas as pd
    feats = {}

    def get(name):
        """Get column by fuzzy name match."""
        for k, v in cols.items():
            if name in k:
                return df[v]
        return None

    # Weight and height
    weight = get("weight")
    height = get("height")
    forty = _first_available(get, "forty", "40")
    vertical = _first_available(get, "vertical", "vert")
    broad = _first_available(get, "broad", "broad_jump")
    bench = _first_available(get, "bench", "bench_press")
    shuttle = _first_available(get, "shuttle", "short_shuttle")
    three_cone = _first_available(get, "cone", "three_cone")
    wingspan = get("wingspan")
    reach = _first_available(get, "reach", "arm")

    unit_policy = unit_policy or {}
    if weight is not None and height is not None:
        # BMI
        height_in_inches = unit_policy.get("height_in_inches")
        weight_in_pounds = unit_policy.get("weight_in_pounds")
        h_m = height / 12 * 0.3048 if (height.mean() > 10 if height_in_inches is None else height_in_inches) else height
        w_kg = weight * 0.453592 if (weight.mean() > 50 if weight_in_pounds is None else weight_in_pounds) else weight
        feats["phys_bmi"] = w_kg / (h_m ** 2)

        # Relative mass (allometric scaling)
        feats["phys_weight_cuberoot"] = weight ** (1/3)

    if forty is not None and weight is not None:
        # Bill Barnwell Speed Score: measures speed relative to weight
        feats["phys_speed_score"] = (10.0 / forty) * 100 - (weight - 200) * 0.1
        # Weight-adjusted forty
        feats["phys_allometric_speed"] = forty * (weight ** (1/3))

    if vertical is not None and broad is not None:
        # Lance Zierlein Burst Score
        feats["phys_burst_score"] = (vertical + broad) / 2
        # Explosive power index
        feats["phys_explosion_index"] = vertical * broad

    if bench is not None and weight is not None:
        # Power-to-weight ratio
        feats["phys_power_to_weight"] = bench / weight
        # Relative strength
        feats["phys_relative_strength"] = bench / (weight ** (2/3))

    if shuttle is not None and three_cone is not None:
        # Agility composite
        feats["phys_agility_score"] = 1.0 / (shuttle + three_cone)
        feats["phys_agility_composite"] = shuttle + three_cone  # lower = better

    if wingspan is not None and height is not None:
        feats["phys_wingspan_ratio"] = wingspan / height

    if reach is not None and height is not None:
        feats["phys_reach_ratio"] = reach / height

    if forty is not None and vertical is not None:
        # Linear speed vs explosive power balance
        feats["phys_speed_explosion_ratio"] = vertical / (forty + 1e-6)

    # Overall athleticism index (unscaled row-wise mean across available athletic metrics)
    available = [f for f in ["phys_speed_score", "phys_burst_score",
                              "phys_agility_score", "phys_power_to_weight"]
                 if f in feats]
    if len(available) >= 2:
        df_vals = pd.DataFrame({k: feats[k] for k in available}).fillna(0)
        feats["phys_athleticism_index"] = df_vals.mean(axis=1)

    # Note: Position group z-scores and empirical percentiles are isolated into Pass B (GroupStatTransformer)
    # per Decision 5 to ensure fold-isolated CV training.
    return feats


def _build_mechanics_features(df, cols):
    feats = {}
    G = 9.81  # gravity

    def get(name):
        for k, v in cols.items():
            if name in k:
                return df[v]
        return None

    mass = _first_available(get, "mass", "weight")
    velocity = _first_available(get, "velocity", "speed")
    height = _first_available(get, "height", "altitude")
    force = get("force")
    acceleration = _first_available(get, "acceleration", "accel")

    if mass is not None and velocity is not None:
        feats["phys_kinetic_energy"] = 0.5 * mass * velocity**2
        feats["phys_momentum"] = mass * velocity

    if mass is not None and height is not None:
        feats["phys_potential_energy"] = mass * G * height

    if mass is not None and velocity is not None and height is not None:
        feats["phys_total_mechanical_energy"] = (
            0.5 * mass * velocity**2 + mass * G * height
        )

    if force is not None and mass is not None:
        feats["phys_acceleration_from_f_m"] = force / (mass + 1e-8)

    if velocity is not None:
        feats["phys_velocity_squared"] = velocity**2
        feats["phys_log_velocity"] = np.log1p(velocity.clip(lower=0))

    return feats


def _build_thermo_features(df, cols):
    feats = {}
    R = 8.314  # universal gas constant

    def get(name):
        for k, v in cols.items():
            if name in k:
                return df[v]
        return None

    pressure = get("pressure")
    volume = get("volume")
    temperature = _first_available(get, "temperature", "temp")
    moles = _first_available(get, "mole", "amount")

    if pressure is not None and volume is not None:
        feats["phys_pv_product"] = pressure * volume

    if pressure is not None and volume is not None and temperature is not None:
        feats["phys_pv_over_t"] = (pressure * volume) / (temperature + 273.15 + 1e-8)

    if temperature is not None:
        feats["phys_temperature_kelvin"] = temperature + 273.15
        feats["phys_inverse_temperature"] = 1.0 / (temperature + 273.15 + 1e-8)
        feats["phys_log_temperature"] = np.log1p(temperature.clip(lower=0))

    return feats


def _build_power_law_features(df, profile):
    """Add log transforms for all right-skewed numeric columns."""
    feats = {}
    skewness = profile.get("numeric_skewness", {})

    for col, skew in skewness.items():
        if abs(skew) > 1.5 and col in df.columns:
            series = df[col]
            if (series > 0).all():
                feats[f"phys_log_{col}"] = np.log(series)
            else:
                feats[f"phys_log1p_{col}"] = np.log1p(series.clip(lower=0))
            if abs(skew) > 2.0:
                feats[f"phys_sqrt_{col}"] = np.sqrt(series.clip(lower=0))

    return feats


def _build_periodicity_features(df, profile):
    """Add sin/cos cyclical features for any column with known period."""
    feats = {}
    for col in df.columns:
        c = col.lower()
        if "hour" in c:
            feats[f"phys_sin_hour"] = np.sin(2 * np.pi * df[col] / 24)
            feats[f"phys_cos_hour"] = np.cos(2 * np.pi * df[col] / 24)
        elif "day" in c and "day_of_week" in c:
            feats[f"phys_sin_dow"] = np.sin(2 * np.pi * df[col] / 7)
            feats[f"phys_cos_dow"] = np.cos(2 * np.pi * df[col] / 7)
        elif "month" in c:
            feats[f"phys_sin_month"] = np.sin(2 * np.pi * df[col] / 12)
            feats[f"phys_cos_month"] = np.cos(2 * np.pi * df[col] / 12)
    return feats


# ─── SECTION 5: DIMENSIONLESS NUMBER LIBRARY ──────────────────────────────────

KB_DIMENSIONLESS_NUMBERS = {
    "Reynolds": {
        "formula": "Re = rho * v * L / mu",
        "variables": {"rho": "density", "v": "velocity", "L": "length", "mu": "dynamic_viscosity"},
        "interpretation": {
            "Re < 2300": "laminar flow",
            "2300 < Re < 4000": "transitional",
            "Re > 4000": "turbulent",
        },
        "why_useful": "Predicts flow regime. Different regimes need different models.",
        "compute": lambda rho, v, L, mu: rho * v * L / (mu + 1e-12),
    },
    "Mach": {
        "formula": "Ma = v / c  (c = 340 m/s at sea level, 20°C)",
        "interpretation": {
            "Ma < 0.3": "incompressible",
            "0.3 < Ma < 1": "subsonic compressible",
            "Ma = 1": "sonic",
            "Ma > 1": "supersonic",
        },
        "compute": lambda v, c=340: v / c,
    },
    "Froude": {
        "formula": "Fr = v / sqrt(g * L)  (g = 9.81)",
        "interpretation": {"Fr < 1": "subcritical", "Fr > 1": "supercritical"},
        "compute": lambda v, L: v / np.sqrt(9.81 * L + 1e-12),
    },
    "Prandtl": {
        "formula": "Pr = mu * Cp / k  (viscosity * heat capacity / thermal conductivity)",
        "interpretation": {"Pr << 1": "thermal diffusion dominates", "Pr >> 1": "momentum diffusion dominates"},
    },
    "Nusselt": {
        "formula": "Nu = h * L / k  (convective / conductive heat transfer)",
    },
    "Q_factor": {
        "formula": "Q = (1/R) * sqrt(L/C)",
        "interpretation": {"Q > 10": "sharp resonance", "Q < 1": "overdamped"},
        "compute": lambda R, L, C: (1/R) * np.sqrt(L / (C + 1e-12)),
    },
    "BMI": {
        "formula": "BMI = mass_kg / height_m^2",
        "interpretation": {
            "< 18.5": "underweight",
            "18.5-25": "normal",
            "25-30": "overweight",
            "> 30": "obese",
        },
        "sports_note": "For athletes, BMI is not a health indicator but a size/power index.",
        "compute": lambda mass_kg, height_m: mass_kg / (height_m**2 + 1e-12),
    },
}


# ─── SECTION 6: PHYSICS-INFORMED NEURAL NETWORK LAYER ────────────────────────

KB_PHYSICS_NN_LAYERS = {
    "description": (
        "Physics-informed constraints added as differentiable PyTorch layers. "
        "These enforce physical laws during training — the model cannot violate them."
    ),

    "EnergyConservationLayer": {
        "purpose": "Penalise predictions that violate energy conservation.",
        "pytorch_code": '''
import torch
import torch.nn as nn

class EnergyConservationLoss(nn.Module):
    """
    Additional loss term that penalises energy non-conservation.
    Add to main loss: total_loss = main_loss + lambda * conservation_loss
    lambda = 0.01 to 0.1 (start small)
    """
    def __init__(self, mass_col_idx: int, velocity_col_idx: int,
                 height_col_idx: int, g: float = 9.81):
        super().__init__()
        self.m_idx = mass_col_idx
        self.v_idx = velocity_col_idx
        self.h_idx = height_col_idx
        self.g = g

    def forward(self, x_batch: torch.Tensor) -> torch.Tensor:
        m = x_batch[:, self.m_idx]
        v = x_batch[:, self.v_idx]
        h = x_batch[:, self.h_idx]
        total_energy = 0.5 * m * v**2 + m * self.g * h
        # Total energy should be constant — penalise its variance
        energy_variance = total_energy.var()
        return energy_variance
''',
    },

    "PhysicsResidualLayer": {
        "purpose": "Encode residual from a known physical equation as an additional feature.",
        "pytorch_code": '''
class PhysicsResidualLayer(nn.Module):
    """
    Computes residual from known equation and appends to feature vector.
    Example: Ohm's law residual = V - I*R
    If data follows the law perfectly, residual = 0.
    Deviation from 0 is informative.
    """
    def __init__(self, v_idx, i_idx, r_idx):
        super().__init__()
        self.v_idx = v_idx
        self.i_idx = i_idx
        self.r_idx = r_idx

    def forward(self, x):
        residual = x[:, self.v_idx] - x[:, self.i_idx] * x[:, self.r_idx]
        return torch.cat([x, residual.unsqueeze(1)], dim=1)
''',
    },

    "AllometricScalingLayer": {
        "purpose": "Apply allometric scaling as a differentiable transformation.",
        "pytorch_code": '''
class AllometricScalingLayer(nn.Module):
    """
    Applies learnable allometric scaling: y = x^alpha
    alpha is a learned parameter (initialised near biomechanics literature value 2/3).
    Use for mass-normalisation in sports/biology data.
    """
    def __init__(self, n_features: int, init_alpha: float = 0.667):
        super().__init__()
        self.alpha = nn.Parameter(torch.ones(n_features) * init_alpha)

    def forward(self, x):
        x_pos = torch.clamp(x, min=1e-6)  # avoid negative base
        return torch.pow(x_pos, self.alpha.unsqueeze(0))
''',
    },
}


# ─── SECTION 7: DECISION FUNCTION ─────────────────────────────────────────────

def should_apply_physics_math(profile: dict, physics_signature: dict) -> dict:
    """
    Called by VixanaSupervisor. Decides whether and how to apply physics/math.

    Returns:
      {
        "apply": bool,
        "priority": "before_ml" | "alongside_ml" | "after_plateau",
        "techniques": list[str],
        "n_new_features_expected": int,
        "reason": str,
        "confidence": float,
      }
    """
    if not physics_signature.get("has_physics") and not physics_signature.get("has_math"):
        return {"apply": False, "reason": "No physics or math structure detected"}

    confidence = physics_signature.get("confidence", 0.0)
    techniques = physics_signature.get("recommended_techniques", [])
    domains = physics_signature.get("detected_domains", [])
    is_sports = physics_signature.get("sports_biomechanics", False)

    # High confidence: apply BEFORE standard ML
    if confidence >= 0.5 or is_sports:
        priority = "before_ml"
        reason = (f"High confidence physics structure detected "
                  f"(confidence={confidence:.2f}, sports={is_sports}). "
                  f"Apply physics features before standard ML pipeline.")

    # Medium confidence: apply alongside ML as additional features
    elif confidence >= 0.2:
        priority = "alongside_ml"
        reason = (f"Moderate physics signals detected (confidence={confidence:.2f}). "
                  f"Add physics features to existing feature set.")

    # Low confidence or math only: apply if ML plateaus
    else:
        priority = "after_plateau"
        reason = (f"Weak physics signals (confidence={confidence:.2f}). "
                  f"Apply only if standard ML accuracy plateaus below target.")

    # Estimate how many new features will be created
    n_features = len(techniques) * 2  # rough estimate: 2 features per technique

    return {
        "apply": True,
        "priority": priority,
        "techniques": techniques,
        "n_new_features_expected": n_features,
        "domains": domains,
        "reason": reason,
        "confidence": confidence,
    }
