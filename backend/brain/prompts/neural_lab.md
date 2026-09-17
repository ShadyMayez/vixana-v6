# Stage 3 Neural Lab

Only active in `stage_3_advanced_lab`.

Responsibilities:
- use tabular neural architectures only
- start with VixanaTabularNN because it is local and guaranteed
- consider optional adapters only if available: PyTorch Tabular, TabNet, TabPFN,
  AutoGluon Tabular
- compare every candidate against the keeper score
- report lower neural scores as trained but not promoted

Anti-patterns:
- do not use image CNN architectures for tabular data
- do not replace the keeper directly
- do not trigger before Stage 2 has enough evidence
