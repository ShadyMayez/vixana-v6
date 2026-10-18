# R30 — R24 documentary and reference assertions

REC-1743 is recovered byte-identically as
`tools/recovery/r24_document_validator.py`. It only validates the **historical**
R24 schema, Git `6aa5827`, tree and R22 image/argv. It checks document completeness
and distinct reviewers and always returns false for actual import and live
cutover authorization. It does not authenticate external approvals, dates,
receipts, source availability or current host suitability. Its old pins are not
current release pins; no container command in its data was executed.

REC-1748 is adapted as `tools/recovery/r24_reference.py`. Historical simple
fixture identities remain exact, including metric/task/split/decision hashes.
The old implicit hard-coded checkout/Git fallback is removed. `fixture()`
returns static historical expectations and explicitly reports that source pins
were not verified by that call. `source_check(source_bytes)` separately requires
an explicit complete mapping with the four historical source hashes. It neither
imports V6 nor reads the current checkout implicitly. The reference's old
`allowed=True` decision is serialized expected data, never a real permit.

REC-1750's nine assertions are recovered in
`test_r30_r24_documentary.py`, with four additional boundary tests. Imports now
use repository modules; the existing no-replace transition helper is exercised
only on two temporary synthetic files. The fail-closed assertion uses the
reference's explicit ValueError guard. Historical owner template and container
observation support fixtures are separately traced (R30-SUP-0003/0004). The old
container errno values are checked as **archived documentary observations**, not
new kernel-denial observations or present-day runtime results. The aggregate
suite may import other approved inert V6 modules, so reference import isolation
is asserted in a fresh subprocess rather than against global pytest state.

All 13 tests run without archives, Git history or a container image. R24 history
remains provenance; it does not satisfy R25's independent reviewer and fresh
owner execution window, current scientific exit or runtime authorization.

A separate recovery receipt verifies all four original source hashes by reading
Git blobs at `185f2ad`. No old module is imported, and normal fixture tests do
not depend on that Git history or equate those pins with current R29 source.
