# Scope: C, terminal experience (work/c-terminal-experience)

- **What:** the mistakes a new user makes most with `vixana predict/evaluate/info`: giving the data file where the model goes (swapped arguments) and naming a model that does not exist yet.
- **Why:** today a CSV in the model slot ends in "it names code a model never needs (not a readable model file (ValueError))", which reads like a security fault; a missing model says nothing about how to make one.
- **Test:** two new tests in `tests/test_vixana_cli.py`; the 51 other fast CLI tests still pass (the slow fit round trip was not run, to keep RAM free).
- **Risk:** low. Only the message and a pre-check on well-known data extensions; a real model file is loaded as before.
- **Files:** `vixana_cli/cli.py`, `tests/test_vixana_cli.py`.
- **Looked at and left alone:** `--help`, the home screen, `doctor`, usage errors (exit 2) and runtime errors (exit 1) are already clear and consistent.
