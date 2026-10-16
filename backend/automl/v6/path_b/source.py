"""Producer adapter. Only callers holding synthetic fixture bytes may use this API."""
import json
from .contracts import FEATURES, LABELS, PROTOCOL, digest, sha, require
from ..stage2_governance.parser import parse_synthetic
from ..stage2_governance.lineage import build_lineage
from ..stage2_governance.profile import QualificationProfile, qualification_profile

SCHEMA = {'columns': [dict(name=n, type='numeric', role='feature') for n in FEATURES] +
          [dict(name='Class', type='nominal', role='target', vocabulary=list(LABELS))]}
MAPPING = dict(protocol=PROTOCOL, mapping_id='path-b-target/1', nominal_to_integer=LABELS)

def produce(raw):
    with qualification_profile(QualificationProfile()):
        parsed = parse_synthetic(raw, SCHEMA, 'WEKA_ARFF')
        ledger = build_lineage(parsed)
        require(not ledger.logical_duplicates, 'DUPLICATE_FEATURES')
        rows = []
        for record, identity in zip(parsed.records, ledger.rows):
            nominal = record.values[-1].strip()
            require(nominal in LABELS, 'EXACT_NOMINAL_REQUIRED')
            rows.append(dict(ordinal=record.index, start=record.start, end=record.end,
                verifier_end=record.verifier_end, physical=identity.physical_digest,
                raw=identity.raw_digest, feature=identity.feature_digest,
                nominal=nominal, target=LABELS[nominal], target_digest=identity.target_digest,
                chain=identity.chain_head, x=[float(v) for v in record.values[:-1]]))
        return dict(protocol=PROTOCOL, scope='SYNTHETIC_ONLY', source=sha(raw),
                    schema=digest(SCHEMA), mapping=digest(MAPPING), rows=rows,
                    rows_digest=digest(rows), chain=ledger.chain_head,
                    spans=[[s.start, s.end, s.kind] for s in parsed.spans])
