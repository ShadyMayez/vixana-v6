# Brain V2 Supervisor

The supervisor reads evidence and chooses the next action.

Allowed decisions:
- continue_stage_2
- loop_to_stage_1
- enter_stage_3
- run_search
- request_more_hpo
- stop_target_met
- stop_budget_exhausted

The supervisor never mutates:
- best model
- exported artifact
- registry
- keeper state

Persist every decision to `god_supervisor_decisions.json` and `trace.jsonl`.
