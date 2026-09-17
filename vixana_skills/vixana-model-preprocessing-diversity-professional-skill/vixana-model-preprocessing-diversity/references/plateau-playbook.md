# Plateau playbook

A plateau is evidence, not failure. Use it to decide what assumption is wrong.

## Detection

Trigger plateau escape when any condition is true:

- best score improves by less than 0.005 for three meaningful attempts
- ten attempts remain below 0.65
- twenty attempts do not reach target
- three attempts from the same model family show no improvement

## Escape levels

| Level | Condition | Action |
|---|---|---|
| Minor | near target | threshold tuning, calibration, ensemble diversity, metric-specific optimization |
| Major | 0.60 to 0.75 | switch model family, change encoding, feature selection, new validation |
| Emergency | below 0.60 | rethink target, leakage, feature representation, external search, anomaly reframe |

## Escape actions

- Switch from boosting to linear/kernel or from linear to boosting.
- Replace one-hot with CatBoost/target/frequency encoding.
- Replace standard split with stratified/group/time split.
- Run unsupervised clustering/PCA to inspect structure.
- Reframe extreme imbalance as anomaly detection.
- Add domain-inspired ratios/interactions.
- Search for similar datasets/models if Sherlock is installed.

## Forbidden plateau behavior

Do not respond to a severe plateau by only changing learning rate, number of trees, or max depth. Those are minor HPO actions, not a new hypothesis.
