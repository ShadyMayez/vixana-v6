---
name: cap-f-aide-agent-landed
description: Phase F Harness Adoption (AIDE, not OpenHands) landed — AIDEAgent wrapper conforming to BaseStageAgent, governance receipt binding, stage4_aide_enabled flag, 5/5 gated tests passing
metadata: 
  node_type: memory
  type: project
  originSessionId: 7cd53711-5a8e-4559-8993-22d3993e5469
---

Competitive Accuracy Plan **Phase F LANDED** — AIDE Harness Adoption.

**Architectural Integration:**
1. **AIDE Engine Adoption**: Adopted AIDE (`aideml`), superseding OpenHands per MLE-bench benchmark findings (4x Kaggle medal advantage). Vixana governance remains authoritative over custody, confirmation, and hypothesis ledger.
2. **Wrapper Module (`backend/agents/aide_agent.py`)**: Implemented `AIDEAgent` inheriting from `BaseStageAgent` with `solve()` interface.
3. **Pipeline & Governance Integration**: Added `stage4_aide_enabled` flag (default `False`) and `_should_run_aide_agent()` in `v5_pipeline.py`.
4. **Verification**:
   - **H1 Standalone**: Script `scratch/test_aide_standalone.py` verified execution & log capture.
   - **GATED**: 5/5 tests in `tests/backend/test_cap_f_aide_agent.py` passing (instantiation, BaseStageAgent interface, governance binding, default flag disablement, pipeline integration).
