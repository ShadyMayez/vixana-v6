"""V6.0 / G6.0 enhancements (``docs/research/vixana_v6_enhancement_plan.md`` §§3-4, owner 2026-12-16): the pieces
both cores call when one of the enhancement options is on. Every option defaults to off; with all of them off the
cores never call anything here that changes a prediction (equivalence: ``tests/vixana_engine/test_v6_enhance_equivalence.py``).

- Data layer (``datalayer.py``): ``oafe_member`` / ``catprep_member`` add a ``<family>~oafe`` / ``<family>~catprep``
  member on fold-fitted TabPrep features (as ``lightgbm~rsfc``); ``auto_typing``, ``freq_encoding`` and
  ``probe_select`` act on every level-1 member's frames through ``DataLayer``.
- CPU members (``models/pytabkit_members.py``): ``tabm_member`` / ``realmlp_member`` with their own family labels.
- Level 2: ``l2_tabm`` (a TabM stacker on features + level-1 predictions, n <= 20,000) and ``l2_catboost``.
- Policy options: ``best_of_family`` (H2O AutoML's "best of family" ensemble as a cross-fitted safety choice on small
  tables) and ``sample_first`` (FLAML's sample-size growth in the screen, above 30,000 rows).

H2O-3 (Apache-2.0) and FLAML (MIT) are idea sources only; no code is copied from them. The best-of-family blend uses
the engine's Caruana selection instead of H2O's non-negative GLM metalearner (TabArena and our stacking cycle favour
greedy selection); the sample-first stage orders promotions by screen rank instead of FLAML's estimated cost for
improvement (ECI), because the screen has one configuration per learner.
RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

from typing import Any, Callable, Sequence

import numpy as np

from . import datalayer
from .config import ENHANCEMENT_FIELDS
from .ensemble import _caruana
from .metrics import _Metric

NN_FAMILIES = ("mlp", "tabm", "realmlp")  # no cost estimate before their first fit: the neural minimum share applies
NEW_NN_MAX_ROWS = 20000                     # as NEURAL_MAX_ROWS (version plan, lever 1 limits)
L2_TABM_MAX_ROWS = 20000                    # plan §4: TabM stacker with original features where n <= 20,000
SF_GROWTH = 4                               # sample-first: the second stage uses 4x the screen's rows
SF_KEEP = 0.5                               # sample-first: the better half of the screen is promoted
BOF_HALVES_OFFSET = 4111                    # the same cross-fit halves as levers.xfit_select / l3_select


def enabled(config: Any) -> list[str]:
    """Enhancement options that are on (differ from their defaults)."""
    from dataclasses import fields
    out = []
    for f in fields(config):
        if f.name in ENHANCEMENT_FIELDS and getattr(config, f.name) != f.default:
            out.append(f.name)
    return out


# ---------------------------------------------------------------------------------------------------- members
def member_items(config: Any, n: int, p: int, notes: list[str]) -> list[dict]:
    """Extra level-1 items for the enabled member options (empty when all are off)."""
    items: list[dict] = []
    fam = getattr(config, "prep_view_family", "lightgbm")
    if getattr(config, "oafe_member", False) and p >= 2:
        items.append({"name": f"{fam}~oafe", "family": fam, "params": {}, "view": "oafe"})
    if getattr(config, "catprep_member", False):
        items.append({"name": f"{fam}~catprep", "family": fam, "params": {}, "view": "catprep"})
    for flag, name in (("tabm_member", "tabm"), ("realmlp_member", "realmlp")):
        if getattr(config, flag, False):
            if n <= NEW_NN_MAX_ROWS:
                items.append({"name": name, "family": name, "params": {}, "screen": True})
            else:
                notes.append(f"{name} skipped: {n} rows > {NEW_NN_MAX_ROWS}")
    return items


def apply_view(view: str, Xr: Any, y_rows: np.ndarray, parts: Sequence[Any], k: int, regression: bool, seed: int
               ) -> tuple[Any, list, str]:
    """The member's feature view, fitted on ``Xr``'s rows only."""
    if view == "oafe":
        return datalayer.oafe(Xr, y_rows, parts, k, regression, seed)
    if view == "catprep":
        return datalayer.catprep(Xr, y_rows, parts, k, regression, seed)
    raise ValueError(view)


def data_layer(config: Any, k: int, regression: bool, seed: int, threads: int) -> datalayer.DataLayer | None:
    if not datalayer.DataLayer.active(config):
        return None
    return datalayer.DataLayer(auto_typing=config.auto_typing, freq_encoding=config.freq_encoding,
                               probe_select=config.probe_select, probe_min_cols=config.probe_min_cols,
                               k=k, regression=regression, seed=seed, threads=threads)


# ---------------------------------------------------------------------------------------------------- level 2
def l2_stackers(config: Any, n: int) -> tuple:
    """Extra level-2 stackers ``(name, family, params, with_x)``; the final Caruana selection weighs them."""
    out = []
    if getattr(config, "l2_tabm", False) and n <= L2_TABM_MAX_ROWS:
        out.append(("l2~tabm", "tabm", {}, True))
    if getattr(config, "l2_catboost", False):
        out.append(("l2~catboost", "catboost", {}, True))
    return tuple(out)


def l2_select(done: Sequence[Any], family: dict[str, str], higher: bool, per_family: int, limit: int) -> list:
    """The frozen level-2 input rule (top ``limit`` by OOF score, at most ``per_family`` per family label), as both
    cores apply it inline; here for the family-label test."""
    per: dict[str, int] = {}
    out = []
    for c in sorted(done, key=lambda c: -c.score if higher else c.score):
        f = family[c.learner]
        if per.get(f, 0) < per_family:
            per[f] = per.get(f, 0) + 1
            out.append(c)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------------------------------- lever 5
def _halves(y: np.ndarray, regression: bool, seed: int) -> tuple[np.ndarray, np.ndarray]:
    from .levers import _halves as halves
    return halves(y, regression, seed)


def _best_per_family(oos: dict[str, np.ndarray], y: np.ndarray, metric: _Metric, family: dict[str, str]) -> list[str]:
    score = {nm: metric(y, p) for nm, p in oos.items()}
    best: dict[str, str] = {}
    for nm in sorted(oos, key=lambda nm: (-score[nm] if metric.higher else score[nm], nm)):
        best.setdefault(family.get(nm, nm), nm)
    return sorted(best.values())


def best_of_family(oos: dict[str, np.ndarray], y: np.ndarray, metric: _Metric, rounds: int, family: dict[str, str],
                   regression: bool, seed: int) -> tuple[dict[str, float], float, str]:
    """H2O "best of family" as a safety choice: Caruana over all candidates against Caruana over the best candidate
    of each family, chosen by a cross-fit on two halves of the OOF rows (the family winners are picked on the fitting
    half). Best of family only on a strictly better mean; ties go to the frozen selector."""
    w_all, s_all = _caruana(oos, y, metric, rounds)
    bof = _best_per_family(oos, y, metric, family)
    if len(bof) == len(oos):
        return w_all, s_all, "bof: one candidate per family, Caruana(all)"
    a, b = _halves(y, regression, seed + BOF_HALVES_OFFSET)
    cross: dict[str, list[float]] = {"all": [], "bof": []}
    for fit_rows, test_rows in ((a, b), (b, a)):
        fit = {nm: p[fit_rows] for nm, p in oos.items()}
        test = {nm: p[test_rows] for nm, p in oos.items()}
        for kind, names in (("all", list(oos)), ("bof", _best_per_family(fit, y[fit_rows], metric, family))):
            w, _ = _caruana({nm: fit[nm] for nm in names}, y[fit_rows], metric, rounds)
            cross[kind].append(metric(y[test_rows], sum(v * test[nm] for nm, v in w.items())))
    m_all, m_bof = float(np.mean(cross["all"])), float(np.mean(cross["bof"]))
    pick = m_bof > m_all if metric.higher else m_bof < m_all
    w_bof, s_bof = _caruana({nm: oos[nm] for nm in bof}, y, metric, rounds)
    note = (f"bof: pick {'best-of-family' if pick else 'all'} ({len(bof)} of {len(oos)}); cross-fit all {m_all:.6g}, "
            f"bof {m_bof:.6g}")
    return (w_bof, s_bof, note) if pick else (w_all, s_all, note)


# ---------------------------------------------------------------------------------------------------- lever 4
def sample_first_rows(tr0: np.ndarray, full: np.ndarray, seed: int) -> np.ndarray:
    """Stage-2 rows: the screen's rows plus random further rows of the same fold's training rows, up to
    ``SF_GROWTH`` times as many (a superset, as FLAML grows its sample)."""
    want = min(len(full), SF_GROWTH * len(tr0))
    rest = np.setdiff1d(full, tr0, assume_unique=False)
    extra = np.random.default_rng((seed + 1) % (2**32)).choice(rest, max(0, min(len(rest), want - len(tr0))),
                                                                replace=False)
    return np.sort(np.concatenate([tr0, extra]))


def sample_first(screened: dict[str, float], higher: bool, fit_score: Callable[[str, float], float],
                 stage_end: float, now: Callable[[], float]) -> tuple[list[str], str]:
    """FLAML-style second screening stage on a larger sample: the better ``SF_KEEP`` of the screened learners are
    refitted (best first, each capped by a fair share of the time to ``stage_end``) and lead the order by their
    stage-2 score; the rest follow in screen order. A learner whose stage-2 fit fails keeps its stage-1 place."""
    ranked = sorted(screened, key=lambda nm: (-screened[nm] if higher else screened[nm], nm))
    promote = ranked[:max(1, int(np.ceil(SF_KEEP * len(ranked))))]
    stage2: dict[str, float] = {}
    for j, nm in enumerate(promote):
        cap = (stage_end - now()) / (len(promote) - j)
        if cap < 0.5:
            break
        try:
            stage2[nm] = fit_score(nm, now() + cap)
        except Exception:  # noqa: BLE001 - the learner keeps its stage-1 place
            continue
    lead = sorted(stage2, key=lambda nm: (-stage2[nm] if higher else stage2[nm], nm))
    order = lead + [nm for nm in ranked if nm not in stage2]
    note = "sample_first: stage 2 " + ", ".join(f"{nm} {stage2[nm]:.5g}" for nm in lead)
    return order, note


# ---------------------------------------------------------------------------------------------------- persistence
def replay_guard(config: Any) -> None:
    """Saved predictors replay the frozen eval path; the enhancement views are not replayed yet."""
    on = enabled(config)
    if on:
        raise NotImplementedError(f"replay of V6.0 enhancement options is not implemented: {on}")
