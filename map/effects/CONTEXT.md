# Change-impact index

Open the listed cards before editing. Cards contain the first-order `Hits` and `Does not hit` boundary; source citations remain authoritative.

| Changing | Open first |
|---|---|
| API routes, payloads, live state, auth, exports | `../objects/runtime/backend-service.md`, then `../objects/interfaces/workspace-ui.md` |
| V5 stages, candidates, ensemble, holdout behavior | `../objects/runtime/v5-pipeline.md`, then `../objects/data/run-artifacts.md` |
| React routes, hooks, panels, API adapters | `../objects/interfaces/workspace-ui.md`, then `../objects/runtime/backend-service.md` |
| Output roots, artifact names, model bundles | `../objects/data/run-artifacts.md`, then `../objects/runtime/backend-service.md` |
| Test commands, markers, fixtures, build gates | `../objects/development/validation-suite.md` |
| End-to-end run movement | `../processes/run-automl-workflow.md` |

External consumers may include local launch scripts, environment configuration, or scheduled jobs outside this repository. Ask the owner before changing absolute paths or ports; the source tree cannot discover those consumers.
