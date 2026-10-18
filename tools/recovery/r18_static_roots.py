"""Current committed-source R18 root-cause inventory; never imports V6.

Adapts REC-1620's two AST observations without its fixed historical import
matrix, absolute archive paths or runtime-safety conclusion.
"""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
from pathlib import Path
from .ast_import_boundary import git

BASELINE='f624a5a8d7247b741ed6757d573b2f00f6ff07a1'
TARGETS=('backend/automl/v6/learner_adapters.py',
         'backend/automl/v6/gate6_orchestration.py')


def scoped_calls(tree, target):
    found=[]
    def visit(node, scope):
        if isinstance(node,ast.Call) and ast.unparse(node.func)==target:
            found.append({'line':node.lineno,'scope':scope})
        next_scope=('function' if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.Lambda))
                    else 'class' if isinstance(node,ast.ClassDef) else scope)
        for child in ast.iter_child_nodes(node):visit(child,next_scope)
    visit(tree,'module')
    return found


def inspect_sources(learner_raw, orchestration_raw):
    learner=ast.parse(learner_raw)
    orchestration=ast.parse(orchestration_raw)
    dynamic=scoped_calls(learner,'importlib.util.find_spec')
    bridges=[node for node in orchestration.body
             if isinstance(node,ast.ClassDef) and node.name=='TierCLockedRefitBridge']
    if len(bridges)!=1:raise ValueError('bridge class absent or ambiguous')
    bridge=bridges[0]
    decorators=[ast.unparse(node) for node in bridge.decorator_list]
    fields={node.target.id:ast.literal_eval(node.value)
            for node in bridge.body if isinstance(node,ast.AnnAssign)
            and isinstance(node.target,ast.Name) and isinstance(node.value,ast.Constant)}
    methods=[node.name for node in bridge.body
             if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef))]
    constructions=scoped_calls(orchestration,'TierCLockedRefitBridge')
    historical_shape=(len(dynamic)==6 and all(row['scope']=='function' for row in dynamic)
        and decorators==['dataclass(frozen=True, slots=True)']
        and fields=={'bridge_id':'TIER_C_LOCKED_REFIT_BRIDGE_V1','version':'1.0.0'}
        and not any(name in ('__init__','__post_init__') for name in methods)
        and len(constructions)==3 and all(row['scope']=='class' for row in constructions))
    return {'learner_find_spec_calls':dynamic,'bridge_construction_calls':constructions,
            'bridge_decorators':decorators,'bridge_literal_fields':fields,
            'bridge_methods':methods,'historical_direct_root_shape_matches':historical_shape}


def analyze(repo: Path, ref='HEAD'):
    repo=repo.resolve()
    commit=git(repo,'rev-parse','--verify',ref+'^{commit}').decode().strip()
    raws={}
    for path in TARGETS:
        raw=git(repo,'show',commit+':'+path)
        if raw!=git(repo,'show',BASELINE+':'+path):
            raise ValueError('accepted R29 source changed: '+path)
        raws[path]=raw
    observation=inspect_sources(*(raws[path].decode() for path in TARGETS))
    return {'schema':'vixana.r31.r18-static-roots/1','source_commit':commit,
        'source_tree':git(repo,'rev-parse',commit+'^{tree}').decode().strip(),
        'source_sha256':{path:hashlib.sha256(raw).hexdigest() for path,raw in raws.items()},
        'observation':observation,'actual_v6_import':False,'runtime_import_approved':False,
        'classification_change':'NONE',
        'limits':['This checks only two syntactic call forms in committed accepted source.',
                  'Function-local calls may run later; class-body calls are import-time expressions.',
                  'It does not revalidate the historical R17 37-module matrix, dependencies or full runtime closure.',
                  'It is not an import, execution or Science permit.']}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument('--ref',default='HEAD')
    args=parser.parse_args()
    print(json.dumps(analyze(args.repo,args.ref),sort_keys=True,indent=2))


if __name__=='__main__':main()
