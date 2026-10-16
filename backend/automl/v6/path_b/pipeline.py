"""Integrated non-fitting qualification. No fake fitted-pipeline success path."""
import tempfile
from pathlib import Path
from .contracts import canonical, sha, digest, population
from .fixtures import synthetic_arff
from .source import produce
from .reference import replay_source, replay_partition
from .partition import partition, salt_commitment, view
from .authority import request, SyntheticHost, SCOPE


def qualify_nonfit():
    raw = synthetic_arff()
    source = produce(raw)
    replay_source(raw, source)
    salt = '01'*32
    commitment = salt_commitment(source['source'], salt)
    # Synthetic custodian records first commitment before membership creation.
    with tempfile.TemporaryDirectory(prefix='vixana-path-b-synthetic-') as tmp:
        owner, worker = Path(tmp)/'owner', Path(tmp)/'worker'
        owner.mkdir(); worker.mkdir()
        (owner/'precommit.json').write_bytes(canonical(dict(scope='SYNTHETIC_ONLY', source=source['source'],commitment=commitment)))
        parts = partition(source, salt, commitment)
        replay_partition(source, salt, commitment, parts)
        training = view(parts['development'], 'training')
        validation = view(parts['validation'], 'evaluator')
        body = request(source['source'], training['digest'], 'c_24',
                       sha(Path(__file__).read_bytes()), digest({'fixture_environment':True}))
        decision = canonical(dict(id='synthetic-control-check', scope=SCOPE,
            decision='SYNTHETIC_TEST_PERMISSION', request=digest(body), issued=100, expires=200))
        (owner/'decision.json').write_bytes(decision)
        host = SyntheticHost(owner,worker,sha(decision))
        try:
            claimed = host.claim(body,now=150)
        finally:
            host.close()
    return dict(status='PARTIAL', scope='SYNTHETIC_ONLY', source_replay='PASS',
        full_rows_verified=len(source['rows']), row_manifest=source['rows_digest'],
        independent_partition_replay='PASS', split_counts={k:len(v['payload']['entries']) for k,v in parts.items()},
        training_view=training['digest'], validation_view=validation['digest'],
        synthetic_authority_request=claimed['request'], synthetic_authority_replay='PASS',
        candidates={c:dict(status='NOT_RUN',reason='NATIVE_NO_FIT_NOT_QUALIFIED') for c in population()},
        fitted_models=0, locked_fitted_winner=None, real_admission='BLOCKED', stage3='NOT_AUTHORIZED',
        note='Known-answer artifact/evaluation/ranking integration is tested separately, not a fitted experiment.')

if __name__ == '__main__':
    import json
    print(json.dumps(qualify_nonfit(),indent=2))
