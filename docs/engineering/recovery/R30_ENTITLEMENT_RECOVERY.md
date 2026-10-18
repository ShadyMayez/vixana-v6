# R30 inert subscription entitlement contract

`vixana_commercial/entitlement_contracts.py` separates REC-0488's complete pure
wire model and two negative type-confusion guards from its crypto verifier.
No original operational module is imported. Historical tier names, timestamps,
14-day grace bound, device digest, unsigned feature-list serialization, exact
field parsing and opaque 88/128-character signature shape are preserved.
Caller-owned feature lists are converted to tuples so later list mutation cannot
change the frozen record's unsigned bytes. Non-string tiers fail with Refused
rather than leaking an unhashable-container TypeError. These are data-validation
fixes; no licensing acceptance, signing, time-based active/grace decision or
execution authorization is implemented.

Eight tests use only synthetic data and opaque repeated-character signature
placeholders. They test roundtrip/unsigned identity, mutation isolation, every
required field, extra fields, time/type/bounds refusal and entitlement/grant
confusion. The negative guards reject known incompatible schemas but do not
validate arbitrary input: passing either guard is not authentication.
REC-1007's signature/authority fixture is not run. Both original records remain
partially recovered/unresolved because EntitlementVerifier, signature trust,
active/grace decisions and actual authority refusal behavior are not qualified.
The full source SHA and partial-result Git mapping remain explicit.

The prior local-product source is historical review material, not production
licensing approval. This extraction is authorized by the current owner's
specific inert entitlement recovery instruction. No protected security source
or authority semantics is changed. Run `python -m pytest tests/v6/test_r30_entitlement_contracts.py`
and repeat with `python -O`.
