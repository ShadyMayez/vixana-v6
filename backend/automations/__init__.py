"""Vixana automations: workflows of triggers, data steps and trained-model steps, run by the desktop app's backend.

See ``docs/architecture/AUTOMATIONS.md``. ``nodes`` (the node types), ``engine`` (running one workflow),
``service`` (storage and the scheduler), ``router`` (the HTTP API).
"""

# The core and AI nodes build on the helpers in ``nodes``; registering them here (the package loads first, whatever
# module is imported) keeps ``nodes.CATALOG`` / ``SPECS`` / ``RUNNERS`` complete without a circular import.
from . import nodes as _nodes  # noqa: E402
from .ai_nodes import AI_CATALOG as _AI, AI_RUNNERS as _AI_RUN  # noqa: E402
from .core_nodes import CORE_CATALOG as _CORE, CORE_RUNNERS as _CORE_RUN  # noqa: E402

if not any(spec["type"] == "flow.if" for spec in _nodes.CATALOG):
    _nodes.CATALOG.extend(_CORE + _AI)
    _nodes.SPECS.update({spec["type"]: spec for spec in _CORE + _AI})
    _nodes.RUNNERS.update({**_CORE_RUN, **_AI_RUN})
assert set(_nodes.RUNNERS) == set(_nodes.SPECS)
