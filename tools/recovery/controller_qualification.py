"""Committed-source evidence for a future controller qualification decision.

No V6 module is imported or AST node executed. Static findings are not a permit,
not complete Python call graphs, and not evidence of safe runtime behavior.
"""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
from pathlib import Path
from . import ast_import_boundary as boundary

TARGETS = {
    'bounded_improvement_controller': ('VixanaBudgetedImprovementController', 'SearchBudget', 'FoldEvidenceRecord'),
    'deterministic_coordinator': ('DeterministicCandidateRecord',),
    'empirical_evidence': ('FoldFitEvidenceRecord', 'IndependentNumericalReplayVerifier'),
    'trial_authority': ('_LazyLegacyTrialAuthority',),
}


def describe_source(source):
    """Inventory direct class fields, methods and literal digest dictionary keys."""
    tree=ast.parse(source)
    result={}
    for cls in tree.body:
        if not isinstance(cls,ast.ClassDef):continue
        fields={n.target.id: ast.unparse(n.value) if n.value is not None else None
                for n in cls.body if isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name)}
        methods={}
        for node in cls.body:
            if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):continue
            calls=sorted({ast.unparse(n.func) for n in ast.walk(node) if isinstance(n,ast.Call)})
            keys=sorted({k.value for n in ast.walk(node) if isinstance(n,ast.Dict)
                         for k in n.keys if isinstance(k,ast.Constant) and type(k.value) is str})
            positional=[*node.args.posonlyargs,*node.args.args]
            defaults={a.arg:ast.unparse(v) for a,v in zip(positional[-len(node.args.defaults):],node.args.defaults)} if node.args.defaults else {}
            defaults.update({a.arg:ast.unparse(v) for a,v in zip(node.args.kwonlyargs,node.args.kw_defaults) if v is not None})
            methods[node.name]={'line':node.lineno,'defaults':defaults,'syntactic_calls':calls,
                                'literal_dict_keys':keys,
                                'sha256':hashlib.sha256(ast.get_source_segment(source,node).encode()).hexdigest()}
        result[cls.name]={'field_defaults':fields,'methods':methods}
    return result


def dependency_paths(root, graph):
    parents=boundary.closure(root,graph);result={}
    for target in sorted(parents):
        path=[];node=target
        while node is not None:
            path.append(node);node=parents[node]
        result[target]=list(reversed(path))
    return result


def analyze(repo, ref='HEAD'):
    commit=boundary.git(repo,'rev-parse','--verify',ref+'^{commit}').decode().strip()
    modules=boundary.committed_modules(repo,commit);known=set(modules)
    graph={name:boundary.dependencies(name,ast.parse(raw),known) for name,(_,raw,_) in modules.items()}
    result={}
    for name,classes in TARGETS.items():
        full=boundary.PREFIX+'.'+name
        if full not in modules:raise ValueError('qualification target absent: '+full)
        path,raw,digest=modules[full];described=describe_source(raw.decode())
        if not set(classes)<=set(described):raise ValueError('qualification class absent: '+full)
        result[name]={'path':path,'sha256':digest,'potential_eager_paths':dependency_paths(full,graph),
                      'import_time_calls':boundary.evaluated_calls(ast.parse(raw)),
                      'classes':{cls:described[cls] for cls in classes}}
    coordinator=result['deterministic_coordinator']['potential_eager_paths']
    return {'schema':'vixana.r30.controller-qualification-inventory/1','commit':commit,
            'tree':boundary.git(repo,'rev-parse',commit+'^{tree}').decode().strip(),
            'actual_engine_import':False,'execution_authorized':False,'targets':result,
            'coordinator_boundary':{
                'root':'backend.automl.v6.deterministic_coordinator',
                'potential_eager_module_count':len(coordinator),
                'potential_eager_modules':sorted(coordinator),
                'reaches_modeling_search':'backend.automl.v6.modeling_search' in coordinator,
                'reaches_modeling_executor':'backend.automl.v6.modeling_executor' in coordinator,
                'static_only':True,
            },
            'limits':['Static imports exclude dynamic imports and deferred function-local imports.',
                      'Method call inventories include nested/deferred and unreachable expressions; not a runtime call graph.',
                      'Literal dictionary keys are syntactic evidence, not proof that every field is hashed.',
                      'Separate Science approval must bind import and construction before runtime tests.']}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument('--ref',default='HEAD')
    args=parser.parse_args()
    print(json.dumps(analyze(args.repo,args.ref),indent=2,sort_keys=True))
