# Vixana Advanced ML Knowledge Base

This knowledge base turns the local research files:
- `Vixana Knowledge Base for Breaking Accuracy Plateaus.docx`
- `docs/legacy/root-material/deep-research-report.md`
- `deep-research-report (1).md`

into a combined executable decision library plus a searchable offline retrieval layer.

It is used by Vixana during:
- Sherlock post-deduction analysis
- feature engineering planning
- model and HPO planning
- model capability failure recovery
- plateau and clue-follow-up escalation
- target-not-met recovery
- export trust review

The cards in `method_cards/` encode:
- problem patterns
- trigger conditions
- diagnostic tests
- interventions
- anti-patterns
- safe validation rules
- experiment templates

The cards in `source_cards/` and `source_registry.json` encode trusted provenance
used to rank stronger official and research guidance above weak community advice.

The second research pack added deeper coverage for:
- scaling and normalization decisions
- imputation strategy selection
- feature-selection and ablation loops
- diagnostics and explainability as experiment drivers
- export format and portability checks

The third research pack strengthened the always-on layer with:
- schema and drift checks before search
- stronger default portfolio priors for tabular, neural, and forecasting models
- calibration and OOF-probability guidance
- ONNX and deployment/runtime knowledge
- richer trusted-source coverage for data validation, monitoring, and model families
