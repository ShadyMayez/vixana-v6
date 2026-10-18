"""Offline accepted-source reconciliation; no application import or Git mutation."""
import json
from pathlib import Path
from tools.release_engineering import release_engine as r


def verify(here):
    here=Path(here)
    spec=json.loads((here/'accepted_spec.json').read_text())
    att=json.loads((here/'SOURCE_TREE_AND_MODE_ATTESTATION.json').read_text())
    expected=r.contract(spec,att,pinned=True)
    return {'state':'ARCHIVED_ATTESTATION_AND_CANDIDATE_RECONCILED',
            'commit':spec['commit'],'parent':spec['parent'],'merged_tree':r.tree_oid(expected),
            'candidate_tree':spec['candidate_tree'],'source_files':len(expected),
            'candidate_entries':len(spec['files']),
            'host_git_objects_read':False,'host_release_read':False}


if __name__=='__main__':
    print(json.dumps(verify(Path(__file__).resolve().parent),indent=2))
