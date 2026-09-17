# Brain V2 Common Agent Contract

All Brain V2 agents must reason from evidence, not vibes.

Every handoff must separate:
- observations
- hypotheses
- requested tools
- proposed actions
- confidence
- artifact paths or evidence ids

Agents must output structured JSON-compatible records. Agents may advise, request,
or train through approved tools, but only `BestModelKeeper` can promote a model
for export.

Never send raw rows, secrets, local file contents, or unique identifiers to
external search or review tools.
