"""Deterministic Design 2 static-binary split policy on synthetic observations."""
from .common import canonical, decode, digest, identifier, require, seal_test, verify_test
from .lineage import verify_lineage

PARTITIONS = ('development', 'validation', 'sealed_final_test')


def partition_payload(parsed, ledger, source_id, salt):
    verify_lineage(parsed, ledger)
    identifier(source_id)
    require(type(salt) is str and 1 <= len(salt) <= 128, 'DETERMINISTIC_SALT_REQUIRED')
    groups = {}
    for row in ledger.rows:
        label = decode(row.target_json)
        require(type(label) is int and label in (0, 1), 'BINARY_TARGET_REQUIRED')
        groups.setdefault(row.feature_digest, []).append(row)
    require({decode(r.target_json) for r in ledger.rows} == {0, 1}, 'CLASS_REPRESENTATION_INFEASIBLE')
    assignment = {}
    counts = {}
    for label in (0, 1):
        stratum = [r for r in ledger.rows if decode(r.target_json) == label]
        n = len(stratum)
        targets = [70 * n // 100, 15 * n // 100]
        targets.append(n - sum(targets))
        require(min(targets) >= 1, 'CLASS_REPRESENTATION_INFEASIBLE')
        # Packet section 4.2 places feature duplicate groups in development.
        duplicates = [g for g in groups.values() if len(g) > 1 and decode(g[0].target_json) == label]
        forced = {r.index for g in duplicates for r in g}
        require(len(forced) <= targets[0], 'DUPLICATE_GROUPING_INFEASIBLE')
        ordered = sorted((r for r in stratum if r.index not in forced),
                         key=lambda r: (digest(f'{source_id}:{r.index}:{salt}'.encode()), r.index))
        for index in forced:
            assignment[index] = 'development'
        cursor = 0
        for name, count in zip(PARTITIONS, [targets[0] - len(forced), targets[1], targets[2]]):
            for row in ordered[cursor:cursor + count]:
                assignment[row.index] = name
            cursor += count
        require(cursor == len(ordered), 'INCOMPLETE_PARTITION_COVERAGE')
        counts[str(label)] = dict(zip(PARTITIONS, targets))
    require(set(assignment) == set(range(len(ledger.rows))), 'INCOMPLETE_PARTITION_COVERAGE')
    return {'scope': 'SYNTHETIC_TEST_ONLY', 'source_id': source_id, 'source_digest': ledger.source_digest,
            'schema_digest': ledger.schema_digest, 'chain_head': ledger.chain_head,
            'canonicalization_version': ledger.canonicalization_version,
            'policy': 'design2-static-binary-floor70-floor15-remainder/1', 'salt': salt,
            'membership': [{'row_index': i, 'partition': assignment[i],
                            'physical_digest': ledger.rows[i].physical_digest,
                            'feature_digest': ledger.rows[i].feature_digest} for i in range(len(ledger.rows))],
            'class_counts': counts}


def seal_partitions(parsed, ledger, source_id, salt, authority, private_key):
    payload = partition_payload(parsed, ledger, source_id, salt)
    return seal_test(payload, 'outer-partition', authority, private_key)


def verify_partitions(envelope, authority, parsed, ledger, source_id, expected_salt):
    payload = verify_test(envelope, 'outer-partition', authority)
    require(payload == partition_payload(parsed, ledger, source_id, expected_salt), 'PARTITION_MANIFEST_MISMATCH')
    return payload


def partition_view(envelope, authority, parsed, ledger, source_id, salt, audience):
    """Only authorized synthetic views; final test is never returned to consumers."""
    require(audience in {'worker', 'candidate-selection'}, 'FINAL_TEST_ACCESS_PROHIBITED')
    payload = verify_partitions(envelope, authority, parsed, ledger, source_id, salt)
    wanted = 'development' if audience == 'worker' else 'validation'
    return tuple(m['row_index'] for m in payload['membership'] if m['partition'] == wanted)
