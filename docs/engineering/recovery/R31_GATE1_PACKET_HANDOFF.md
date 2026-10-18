# R31 Gate 1 Science packet and safe R30 continuation

The owner explicitly stated that the independent Science decision is pending
and directed **no Gate 1 execution**. The owner intends a later separate
authorization after Science review; intent is not a runnable decision.
Their reply named superseded proposal `f724bb64…`; the current, requalified
proposal is **`1812670127b8f4ca09cde74e54fa9694792f29f2549107394aebb95e9d6aca32`**.
Any approval of the old digest cannot authorize this current package.

The reviewer should start with `R31_GATE1_INDEPENDENT_SCIENCE_REVIEW.md` and
the machine-readable `R31_GATE1_SCIENCE_PACKET.json` (SHA-256
`6d2a4fbb48422e855e22dbbd3caae79d1b5bcd9101e0ec04ef058603fe926ba6`).
The full proposal, final synthetic qualification, all 20 attempt receipts and
the complete test/evidence ZIP remain at the paths named there. The packet
includes 13 source hashes, five launcher/helper hashes, Python 3.12.3 and
Ubuntu runtime/dependency identities, Bubblewrap hash, exact one-attempt
scope, resource limits, OS denial observations and explicit prohibitions.
`python -m scripts.recovery.build_r31_gate1_packet --check` reproduces its
bytes and revalidates the package, all receipts/log hashes and current
committed launcher/source relation. The packet has null decision fields and
cannot serve as an approving record.

The independent reviewer must issue an attributable approve/reject decision
for the **current digest** and exact import-only scope. Only after that may
the owner issue a separate final authorization. Before a Gate 1 attempt,
verify both decisions' provenance independently; a syntactically valid local
JSON is insufficient. Gate 2 and Gate 3 remain separate decisions. This
session did not import a controller, construct one, touch the lazy authority
proxy, fit, issue tokens, access real data/keys/ledgers or launch a worker.

While awaiting Science, REC-1620's historical AST reviewer was rehashed and
adapted to a current committed-source read-only analyzer. It still observes
six deferred `find_spec` calls and three class-body bridge constructions but
neither reuses the old 37-module R17 matrix nor changes import authorization.
REC-0006's accepted-labeled CXR custody checker was separately reviewed and
left unresolved because its original behavior reads a live durable ledger
and writes to an archive workspace. See `R31_R18_STATIC_ROOTS.md` and
`R31_CONTINUATION_SOURCE_GIT_MAPPING.csv` for the exact original and result
hashes. These are two evidence-backed partial reviews, not two newly approved
operational capabilities.

The register was regenerated after rehashing all **1,191** eligible origins:
all **2,605** IDs remain, with **1,132 unresolved**, including **302** of the
originally accepted-labeled records. The safe combined gate passed in normal
and optimized host Python: **417 passed, 1 intentional skip, 769 subtests**
per mode. The new analyzer's three tests passed in both modes and import no
V6 module. The prior selected Ubuntu/Python 3.12 component gate remains
**107 tests, 1 existing skip** per mode from read-only committed source;
the static analyzer itself has no new Ubuntu clean-export claim because its
current-source entry point intentionally reads committed Git objects.

R30 recovery remains partial and Stage 2 exit is open. No remote push or
protected V6 source change occurred. The earlier R11 in-place transaction,
R28 launcher and R25 human-review/window blocks remain separate and binding.
The comprehensive ignored addendum ZIP is
`artifacts/r31/VIXANA_R31_GATE1_PACKET_CONTINUATION_PARTIAL_20261018.zip`;
verify it with `python -m scripts.recovery.package_r31_evidence --verify PATH`.
Its receipt binds the final accounting HEAD/tree and its SHA-256 manifest
covers the committed packet, mapping, source/tests and bounded logs without
the original private archives or runtime binaries.
