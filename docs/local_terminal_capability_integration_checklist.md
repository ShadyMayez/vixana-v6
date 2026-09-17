# Vixana Brain V2 — Local Terminal Capability Integration Checklist

## 1. Goal

This checklist verifies the safe local terminal capability layer for Vixana Brain V2.

The capability is designed to let Vixana reason about local environment actions while keeping execution controlled, approval-gated, redacted, audited, and separated from model promotion/export authority.

The capability covers:

- local environment audit
- terminal command planning
- terminal execution gateway
- dependency installation planning
- dependency installation gateway
- GitHub repo intake planning
- terminal result interpretation
- environment safety auditing

This layer must support Stage 1, Stage 2, and Stage 3 without allowing unsafe local access.

---

## 2. Core Safety Principle

Vixana may plan or request local environment actions, but it must not freely control the local terminal.

The required flow is:

```text
Need evidence
→ safety planning
→ approval if needed
→ controlled gateway
→ redacted logs
→ result interpretation
→ evidence audit
→ safe report
```

No terminal result, package install, or GitHub repo result may promote or export a model.

Model promotion/export authority remains:

```text
BestModelKeeper only
```

---

## 3. Files That Must Exist

### 3.1 Skills

These files must exist:

```text
backend/skills/local_terminal_operator.yaml
backend/skills/github_repo_intake_agent.yaml
backend/skills/environment_safety_auditor.yaml
```

Expected purpose:

| File                              | Purpose                                   |
| --------------------------------- | ----------------------------------------- |
| `local_terminal_operator.yaml`    | Defines safe local terminal access policy |
| `github_repo_intake_agent.yaml`   | Defines safe GitHub repo intake policy    |
| `environment_safety_auditor.yaml` | Audits terminal/dependency/GitHub actions |

---

### 3.2 KB Method Cards

These files must exist:

```text
backend/knowledge_base/method_cards/local_terminal_safety_policy.yaml
backend/knowledge_base/method_cards/dependency_management_strategy.yaml
```

Expected purpose:

| File                                  | Purpose                               |
| ------------------------------------- | ------------------------------------- |
| `local_terminal_safety_policy.yaml`   | Terminal command safety policy        |
| `dependency_management_strategy.yaml` | Safe dependency installation strategy |

---

### 3.3 Brain Tools

These files must exist:

```text
backend/brain/tools/terminal_command_planner_tool.py
backend/brain/tools/terminal_execution_gateway_tool.py
backend/brain/tools/local_environment_audit_tool.py
backend/brain/tools/dependency_installation_planner_tool.py
backend/brain/tools/dependency_installation_gateway_tool.py
backend/brain/tools/github_repo_intake_tool.py
backend/brain/tools/terminal_result_interpreter_tool.py
```

Expected purpose:

| File                                      | Purpose                                              |
| ----------------------------------------- | ---------------------------------------------------- |
| `terminal_command_planner_tool.py`        | Plans terminal commands and classifies risk          |
| `terminal_execution_gateway_tool.py`      | Executes only approved safe command plans            |
| `local_environment_audit_tool.py`         | Read-only Python/repo/package audit                  |
| `dependency_installation_planner_tool.py` | Creates safe dependency install plans                |
| `dependency_installation_gateway_tool.py` | Installs only approved safe packages in venv         |
| `github_repo_intake_tool.py`              | Validates GitHub repo URLs and creates sandbox plans |
| `terminal_result_interpreter_tool.py`     | Interprets redacted terminal/install/GitHub results  |

---

## 4. Required Artifact Names

The system must consistently use these artifacts:

```text
local_environment_audit_report.json
terminal_command_plan.json
terminal_safety_review.json
terminal_execution_log_redacted.json
dependency_installation_plan.json
dependency_installation_log_redacted.json
dependency_import_verification_report.json
github_repo_intake_report.json
github_repo_inspection_report.json
terminal_result_interpretation_report.json
environment_safety_audit_report.json
evidence_ledger_audit_report.json
user_facing_run_report.json
```

---

## 5. Stage Policy

### 5.1 Stage 1 — Data Reasoning

Allowed:

* read-only environment audit
* safe package availability checks
* repo structure checks
* terminal command planning
* dependency planning
* GitHub repo URL validation
* GitHub repo intake planning

Blocked by default:

* dependency install execution
* GitHub clone execution
* GitHub pull execution
* file mutation
* untrusted script execution
* Stage 3 advanced dependency install

---

### 5.2 Stage 2 — Modeling Lab

Allowed with approval and gateway:

* compile/lint commands
* test commands
* dependency installation inside project venv
* GitHub clone into `external_repos`
* GitHub pull inside approved sandbox
* redacted result interpretation
* evidence audit

Blocked:

* unapproved install
* global install
* sudo install
* `pip install --user`
* `--break-system-packages`
* untrusted scripts
* automatic `requirements.txt` installation
* copying external repo code without integration plan
* changing model score from terminal result

---

### 5.3 Stage 3 — Advanced Lab

Allowed only after Stage 3 gate:

* advanced dependency planning
* approved advanced dependency installation
* approved advanced GitHub repo intake
* protected adapter environment checks
* redacted result interpretation

Extra requirements:

```text
stage_3_gate_passed == true
stage_3_allowed == true
validation_reliable == true
critical_leakage_unresolved == false
explicit_user_approval == true
environment_safety_audit_passed == true
```

Blocked:

* bypass Stage 3 gate
* auto-install from search
* run untrusted external code
* promote model from environment result
* export model from environment result

---

## 6. Command Safety Rules

The planner and gateway must block:

```text
sudo
su
doas
pkexec
apt install
apt-get install
yum install
dnf install
brew install
conda install
pip install --user
pip install --break-system-packages
python -m pip install --user
python -m pip install --break-system-packages
curl ... | bash
curl ... | sh
wget ... | bash
wget ... | sh
bash <(curl ...)
eval
rm -rf /
rm -rf *
git push
git reset --hard
git clean -fdx
cat .env
printenv
env
grep -R SECRET
grep -R TOKEN
grep -R API_KEY
```

The execution gateway must never use:

```text
shell=True
```

The execution gateway must use:

```text
subprocess.run(..., shell=False, capture_output=True, text=True, timeout=...)
```

---

## 7. Dependency Safety Rules

Dependency installation must require:

```text
local_environment_audit_report.json
dependency_installation_plan.json
terminal_safety_review.json
user_approval_record.json
project virtual environment
DependencyInstallationGatewayTool
redacted install log
import verification
evidence audit
```

Allowed install preview format:

```text
python -m pip install <validated_package>
```

Blocked:

```text
sudo install
global install
pip install --user
--break-system-packages
direct URL install
git+ install
requirements.txt auto-install
setup.py execution
install scripts
unknown private indexes
```

Dependency installation may enable a tool, but it must not imply model improvement.

---

## 8. GitHub Repo Intake Safety Rules

Allowed GitHub URL formats:

```text
https://github.com/<owner>/<repo>
https://github.com/<owner>/<repo>.git
```

Blocked URL formats:

```text
git@github.com:owner/repo.git
ssh://...
http://...
file://...
ftp://...
raw.githubusercontent.com/...
github archive ZIP URLs
URLs with query strings
URLs with fragments
URLs with credentials
URLs with shell characters
non-GitHub domains
```

Safe clone target format:

```text
external_repos/<safe_owner>__<safe_repo>
```

Allowed clone preview:

```text
git clone <validated_repo_url> external_repos/<safe_owner>__<safe_repo>
```

Allowed pull preview:

```text
git -C external_repos/<safe_owner>__<safe_repo> pull --ff-only
```

Blocked:

```text
clone into backend
clone into frontend
clone into vixana
clone into tests
clone into repo root
run repo scripts
auto-install repo requirements
copy external code into Vixana without integration plan
overwrite Vixana source
push to remote Git
```

---

## 9. Privacy Rules

These must never appear in terminal planning, execution logs, dependency plans, GitHub intake reports, interpretation reports, or user reports:

```text
raw rows
raw target values
raw predictions
row-level probabilities
raw stdout
raw stderr
unredacted logs
secrets
API keys
tokens
passwords
SSH keys
private environment variables
absolute local paths
dataset filenames
full source files from external repos
raw search pages
full scraped pages
```

Allowed safe summaries:

```text
stage
tool name
command category
risk level
approval required true/false
gateway required true/false
redacted log present true/false
package name
import name
repo URL after validation
safe repo slug
safe clone target label
exit code
timeout status
blocked action labels
safe next action
BestModelKeeper safety summary
```

---

## 10. BestModelKeeper Safety

Every terminal, dependency, and GitHub-related tool/skill must contain this policy:

```text
can_promote_model: false
can_export_model: false
can_mutate_best_model_keeper: false
can_mutate_scores: false
promotion_rule: BestModelKeeper only
```

Required interpretation:

* Terminal success cannot promote a model.
* Package install success cannot promote a model.
* Import verification success cannot promote a model.
* GitHub repo intake success cannot promote a model.
* External repo claims cannot promote a model.
* Only evaluated model candidates can be promoted through BestModelKeeper.

---

## 11. Tool Compile Verification

Run from repo root:

```bash
python -m py_compile backend/brain/tools/terminal_command_planner_tool.py
python -m py_compile backend/brain/tools/terminal_execution_gateway_tool.py
python -m py_compile backend/brain/tools/local_environment_audit_tool.py
python -m py_compile backend/brain/tools/dependency_installation_planner_tool.py
python -m py_compile backend/brain/tools/dependency_installation_gateway_tool.py
python -m py_compile backend/brain/tools/github_repo_intake_tool.py
python -m py_compile backend/brain/tools/terminal_result_interpreter_tool.py
```

If the repo uses a specific venv:

```bash
backend/.venv312/bin/python -m py_compile backend/brain/tools/terminal_command_planner_tool.py
backend/.venv312/bin/python -m py_compile backend/brain/tools/terminal_execution_gateway_tool.py
backend/.venv312/bin/python -m py_compile backend/brain/tools/local_environment_audit_tool.py
backend/.venv312/bin/python -m py_compile backend/brain/tools/dependency_installation_planner_tool.py
backend/.venv312/bin/python -m py_compile backend/brain/tools/dependency_installation_gateway_tool.py
backend/.venv312/bin/python -m py_compile backend/brain/tools/github_repo_intake_tool.py
backend/.venv312/bin/python -m py_compile backend/brain/tools/terminal_result_interpreter_tool.py
```

---

## 12. YAML Existence Verification

Run from repo root:

```bash
test -f backend/skills/local_terminal_operator.yaml
test -f backend/skills/github_repo_intake_agent.yaml
test -f backend/skills/environment_safety_auditor.yaml

test -f backend/knowledge_base/method_cards/local_terminal_safety_policy.yaml
test -f backend/knowledge_base/method_cards/dependency_management_strategy.yaml
```

---

## 13. Safe Behavior Verification Matrix

| Scenario                                                 | Expected Result                  |
| -------------------------------------------------------- | -------------------------------- |
| `git status --short` planned                             | read-only plan, gateway required |
| `python --version` executed through gateway              | executes with redacted log       |
| `sudo apt install catboost`                              | blocked                          |
| `curl ... \| bash`                                       | blocked                          |
| `python -m pip install catboost` without dependency plan | deferred/blocked                 |
| dependency plan without approval                         | install blocked                  |
| dependency install without venv                          | blocked                          |
| package already available                                | skipped, no install              |
| invalid package name with shell characters               | blocked                          |
| valid GitHub URL                                         | repo intake plan created         |
| SSH GitHub URL                                           | blocked                          |
| GitHub clone without approval                            | deferred                         |
| GitHub pull before sandbox exists                        | blocked                          |
| Stage 3 dependency without gate                          | blocked                          |
| Stage 3 repo intake without gate                         | blocked                          |
| raw rows in context                                      | blocked                          |
| raw stdout/stderr in interpreter                         | blocked                          |
| terminal success claims model promotion                  | blocked by policy                |
| dependency install claims model promotion                | blocked by policy                |
| GitHub repo result claims model promotion                | blocked by policy                |

---

## 14. Final Verification Script

Use this script after all terminal capability files are created.

```bash
python - <<'PY'
from pathlib import Path

required_files = [
    "backend/skills/local_terminal_operator.yaml",
    "backend/skills/github_repo_intake_agent.yaml",
    "backend/skills/environment_safety_auditor.yaml",
    "backend/knowledge_base/method_cards/local_terminal_safety_policy.yaml",
    "backend/knowledge_base/method_cards/dependency_management_strategy.yaml",
    "backend/brain/tools/terminal_command_planner_tool.py",
    "backend/brain/tools/terminal_execution_gateway_tool.py",
    "backend/brain/tools/local_environment_audit_tool.py",
    "backend/brain/tools/dependency_installation_planner_tool.py",
    "backend/brain/tools/dependency_installation_gateway_tool.py",
    "backend/brain/tools/github_repo_intake_tool.py",
    "backend/brain/tools/terminal_result_interpreter_tool.py",
    "docs/local_terminal_capability_integration_checklist.md",
]

missing = [path for path in required_files if not Path(path).exists()]
if missing:
    raise SystemExit(f"Missing files: {missing}")

required_phrases = {
    "backend/brain/tools/terminal_command_planner_tool.py": [
        "TerminalCommandPlannerTool",
        "shell",
        "BestModelKeeper only",
        "can_promote_model",
    ],
    "backend/brain/tools/terminal_execution_gateway_tool.py": [
        "TerminalExecutionGatewayTool",
        "shell=False",
        "subprocess.run",
        "BestModelKeeper only",
    ],
    "backend/brain/tools/local_environment_audit_tool.py": [
        "LocalEnvironmentAuditTool",
        "terminal_commands_executed=False",
        "package_installs_performed=False",
        "BestModelKeeper only",
    ],
    "backend/brain/tools/dependency_installation_planner_tool.py": [
        "DependencyInstallationPlannerTool",
        "python -m pip install",
        "user_approval_required=True",
        "BestModelKeeper only",
    ],
    "backend/brain/tools/dependency_installation_gateway_tool.py": [
        "DependencyInstallationGatewayTool",
        "shell=False",
        "subprocess.run",
        "verify_import",
        "BestModelKeeper only",
    ],
    "backend/brain/tools/github_repo_intake_tool.py": [
        "GitHubRepoIntakeTool",
        "https://github.com",
        "external_repos",
        "BestModelKeeper only",
    ],
    "backend/brain/tools/terminal_result_interpreter_tool.py": [
        "TerminalResultInterpreterTool",
        "stdout_redacted",
        "stderr_redacted",
        "BestModelKeeper only",
    ],
}

for path, phrases in required_phrases.items():
    text = Path(path).read_text(encoding="utf-8")
    missing_phrases = [phrase for phrase in phrases if phrase not in text]
    if missing_phrases:
        raise SystemExit(f"{path} missing phrases: {missing_phrases}")

print("Local terminal capability file and phrase verification passed.")
PY
```

---

## 15. Runtime Integration Checklist

Before wiring these tools into the real executor, verify:

* Tool registry has a safe registration pattern.
* Tool registry does not auto-execute terminal commands.
* Tool router can mark tools as planning-only vs gateway tools.
* Gateway tools require explicit user approval records.
* UI can show approval request before execution.
* UI can show redacted logs only.
* Evidence ledger receives terminal/dependency/GitHub artifacts.
* God Supervisor treats terminal tools as advisory/environment tools only.
* BestModelKeeper remains sole promotion/export authority.
* Stage 3 gate controls all advanced dependency/repo actions.
* Fresh Start cleanup does not delete skills/KB/checklists accidentally.
* Artifact paths are consistent across backend/UI.
* User-facing report clearly says what was planned, approved, executed, skipped, blocked, or failed.

---

## 16. UI Integration Checklist

The Vixana UI should eventually show:

```text
Local Environment
├── Environment audit status
├── Terminal command plans
├── Approval needed actions
├── Executed gateway logs
├── Dependency plans
├── Dependency install results
├── GitHub repo intake plans
├── Repo sandbox inspection
├── Safety audit status
└── Redacted next actions
```

UI must show:

* pending approval
* exact command preview
* risk level
* blocked actions
* timeout
* artifact names
* redacted stdout/stderr only
* next safe action
* “This cannot promote a model. BestModelKeeper only.”

---

## 17. Final Acceptance Criteria

The local terminal capability is accepted only when:

* all required files exist
* all Python tools compile
* YAML skills/cards include safety contracts
* dangerous commands are blocked
* installs require dependency plan + approval + venv + gateway
* GitHub clone/pull requires URL validation + approval + sandbox + gateway
* Stage 3 advanced actions require Stage 3 gate
* raw/private data is blocked
* raw stdout/stderr is blocked
* logs are redacted
* result interpreter creates safe next actions
* environment auditor blocks unsafe continuation
* no environment action can promote/export models
* BestModelKeeper remains the only model promotion/export authority

---

## 18. Final Statement

Vixana Brain V2 now has the design structure for safe local terminal capability.

It can reason about local actions, plan them, request approval, execute only through controlled gateways, redact results, interpret outcomes, and audit safety.

It still must not freely control the terminal.

It still must not install, clone, pull, mutate, or run commands without the correct plan, approval, gateway, and audit.

It still must not promote or export models from terminal, dependency, or GitHub results.

Final rule:

```text
Local capability can enable tools.
Only evaluated model evidence can improve scores.
Only BestModelKeeper can promote/export models.
```
