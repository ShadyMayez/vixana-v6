"""Deterministic disposable adversarial fixtures. No live repository access."""
import contextlib,copy,errno,hashlib,importlib.util,json,os,stat,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

_SOURCE = Path(__file__).resolve().parents[2] / 'deploy/stage2/isolated_materializer.py'
_SPEC = importlib.util.spec_from_file_location('vixana_isolated_materializer', _SOURCE)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError('isolated materializer source is unavailable')
a = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(a)

def fixture(root):
    repo=root/'source';repo.mkdir()
    a.git(repo,'init','-b','active','--template=')
    for k,v in [('user.name','Synthetic'),('user.email','synthetic@example.invalid'),('commit.gpgsign','false')]:a.git(repo,'config',k,v)
    (repo/'src').mkdir();(repo/'src/a.py').write_bytes(b'x=1\n');(repo/'other.py').write_bytes(b'y=1\n')
    (repo/'.gitattributes').write_bytes(b'*.py filter=trap\n')
    a.git(repo,'add','.'); t=a.git(repo,'write-tree').decode().strip()
    def c(tree,parent=None):
        e=a.env();e.update(GIT_AUTHOR_NAME='Synthetic',GIT_AUTHOR_EMAIL='synthetic@example.invalid',GIT_COMMITTER_NAME='Synthetic',GIT_COMMITTER_EMAIL='synthetic@example.invalid',GIT_AUTHOR_DATE='2020-01-01T00:00:00Z',GIT_COMMITTER_DATE='2020-01-01T00:00:00Z')
        args=['/usr/bin/git','-C',str(repo),'commit-tree',tree]+(['-p',parent] if parent else [])
        return subprocess.check_output(args,input=b'fixture\n',env=e).decode().strip()
    parent=c(t);a.git(repo,'update-ref','refs/heads/active',parent)
    (repo/'src/a.py').write_bytes(b'x=2\n');(repo/'src/new.py').write_bytes(b'z=3\n');os.chmod(repo/'src/new.py',0o755)
    a.git(repo,'add','.');t=a.git(repo,'write-tree').decode().strip();candidate=c(t,parent)
    a.git(repo,'update-ref','refs/heads/review',candidate)
    # Deliberately dirty source and staging state; materialization never reads these payloads.
    (repo/'src/a.py').write_bytes(b'PRIVATE DIRTY EDIT\n');(repo/'untracked.txt').write_bytes(b'UNTRACKED OWNER FILE\n')
    entries=a.tree(repo,t,{})
    files=[{'path':p,'git_mode':m,'git_blob_sha':h,'sha256':hashlib.sha256(a.read_object(repo,h,'blob')).hexdigest()} for p,(m,h) in entries.items()]
    spec={'commit':candidate,'parent':parent,'tree':t,'candidate_tree':t,'files':files,'candidate_count':len(files),'changes':{'src/a.py':'M','src/new.py':'A'},'refs':{'refs/heads/active':parent,'refs/heads/review':candidate}}
    return repo,spec

def snapshot(root):
    out={}
    for base,dirs,files in os.walk(root,followlinks=False):
        for n in dirs+files:
            p=Path(base)/n;s=p.lstat();d={'mode':oct(s.st_mode),'ino':s.st_ino}
            if stat.S_ISREG(s.st_mode):d['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
            if stat.S_ISLNK(s.st_mode):d['link']=os.readlink(p)
            out[str(p.relative_to(root))]=d
    return out

def run(case, base):
    root=base/case;root.mkdir();repo,spec=fixture(root);outside=root/'outside';outside.mkdir();victim=outside/'a.py';victim.write_bytes(b'UNRELATED PREEXISTING CONTENT\n')
    out_before=snapshot(outside);before=snapshot(repo);expected=copy.deepcopy(before)
    name='activation';workspace=root/name;want_error=True;error=None;result=None;hits=[]
    if case in ['happy','source_index_lock','hostile_filter','old_target_edit','other_tracked_edit','old_two_inode_writers','source_index_conflicts','late_isolated_edit']:want_error=False
    if case=='preexisting_destination':workspace.mkdir();(workspace/'owner.txt').write_bytes(b'OWNER')
    if case=='preexisting_symlink':workspace.symlink_to(outside,target_is_directory=True)
    if case=='missing_object':(repo/'.git/objects'/spec['commit'][:2]/spec['commit'][2:]).unlink()
    if case=='corrupt_object':
        corrupt=repo/'.git/objects'/spec['commit'][:2]/spec['commit'][2:];corrupt.chmod(0o600);corrupt.write_bytes(b'corrupt')
    if case=='wrong_parent':spec['parent']='0'*40
    if case=='wrong_tree':spec['tree']='0'*40
    if case=='wrong_commit':spec['commit']=spec['parent']
    if case=='missing_candidate':spec['files'].pop()
    if case=='substituted_candidate':spec['files'][0]['git_blob_sha']='0'*40
    if case=='candidate_mode':spec['files'][0]['git_mode']='100755'
    if case=='wrong_changes':spec['changes']={}
    if case=='wrong_sha256':spec['files'][0]['sha256']='0'*64
    if case=='source_index_lock':(repo/'.git/index.lock').write_bytes(b'OWNER LOCK')
    if case=='source_index_conflicts':
        f=spec['files'][0];a.git(repo,'update-index','--index-info',data=f"{f['git_mode']} {f['git_blob_sha']} 1\tconflict.py\n".encode())
    if case=='stale_state':workspace.mkdir();(workspace/'state.json').write_text('{"state":"QUALIFIED"}')
    if case=='hostile_filter':
        a.git(repo,'config','filter.trap.smudge','touch '+str(outside/'filter-ran'))
        a.git(repo,'config','filter.trap.clean','touch '+str(outside/'filter-ran'))
        a.git(repo,'config','filter.trap.required','true')
    before=snapshot(repo);expected=copy.deepcopy(before)
    destination_before=snapshot(workspace) if workspace.is_dir() and not workspace.is_symlink() else None
    def hook(stage,fd):
        nonlocal expected
        if case.startswith('hard_crash_') and stage==case.removeprefix('hard_crash_'):os._exit(73)
        if stage=='objects' and case in ['active_ref_drift','review_ref_drift']:
            ref='refs/heads/active' if case=='active_ref_drift' else 'refs/heads/review'
            a.git(repo,'update-ref',ref,spec['commit'] if case=='active_ref_drift' else spec['parent']);expected=snapshot(repo);hits.append(stage)
        if stage=='created':
            if case in ['crash_created','disk_full','permission_failure']:hits.append(stage);raise OSError({'disk_full':errno.ENOSPC,'permission_failure':errno.EACCES}.get(case,errno.EINTR),'injected')
            if case=='workspace_parent_swap':workspace.rename(root/'pinned');workspace.symlink_to(outside,target_is_directory=True);hits.append(stage)
        if stage=='admin':
            if case=='crash_admin':hits.append(stage);raise InterruptedError('injected')
            if case=='internal_symlink':(workspace/'src').symlink_to(outside,target_is_directory=True);hits.append(stage)
            if case=='path_collision':(workspace/'src').write_bytes(b'OWNER COLLISION');hits.append(stage)
            if case=='real_permission_failure':(workspace/'src').mkdir(mode=0o500);hits.append(stage)
            if case=='isolated_index_lock':(workspace/'.git/index.lock').write_bytes(b'LOCK');hits.append(stage)
        if stage=='before_file:src/a.py':
            if case=='partial_write':
                a.put(fd,'src/a.py',b'PARTIAL');hits.append(stage);raise InterruptedError('partial materialization')
            if case in ['old_target_edit','other_tracked_edit','old_two_inode_writers']:
                target=repo/('other.py' if case=='other_tracked_edit' else 'src/a.py')
                if case=='old_two_inode_writers':
                    f=os.open(target,os.O_WRONLY);target.rename(repo/'old-inode');target.write_bytes(b'LATEST NEW INODE EDIT');os.write(f,b'OLD INODE EDIT');os.close(f)
                else:target.write_bytes(b'LATEST EXTERNAL EDIT')
                expected=snapshot(repo);hits.append(stage)
        if stage=='verify':
            if case=='crash_verify':hits.append(stage);raise InterruptedError('verify interrupted')
            if case=='dirty_isolated':(workspace/'src/a.py').write_bytes(b'LATEST EXTERNAL EDIT');hits.append(stage)
            if case=='wrong_mode':os.chmod(workspace/'src/a.py',0o755);hits.append(stage)
            if case=='untracked_isolated':(workspace/'owner.txt').write_bytes(b'OWNER');hits.append(stage)
            if case=='isolated_index_conflict':(workspace/'.git/index').write_bytes(b'CORRUPT OWNER INDEX');hits.append(stage)
            if case=='isolated_head_drift':(workspace/'.git/HEAD').write_text(spec['parent']+'\n');hits.append(stage)
            if case=='isolated_refs':(workspace/'.git/refs/heads').mkdir();(workspace/'.git/refs/heads/extra').write_text(spec['commit']+'\n');hits.append(stage)
        if stage=='verified' and case=='late_isolated_edit':(workspace/'src/a.py').write_bytes(b'AFTER OBSERVATION');hits.append(stage)
    try:
        if case.startswith('hard_crash_'):
            pid=os.fork()
            if pid==0:
                a.materialize(repo,root,name,spec,hook);os._exit(0)
            _,status=os.waitpid(pid,0)
            if os.waitstatus_to_exitcode(status)!=73:raise RuntimeError('wrong child exit')
            raise InterruptedError('child abruptly exited 73; workspace retained')
        with contextlib.ExitStack() as stack:
            if case=='write_enospc':stack.enter_context(patch.object(a.os,'write',side_effect=OSError(errno.ENOSPC,'injected write disk full')))
            if case=='fsync_eio':stack.enter_context(patch.object(a.os,'fsync',side_effect=OSError(errno.EIO,'injected fsync error')))
            result=a.materialize(repo,repo if case=='source_destination' else repo/'.git' if case=='admin_destination' else root,name,spec,hook)
        if case=='repeat_invocation':a.materialize(repo,root,name,spec)
    except (Exception,KeyboardInterrupt) as ex:error=type(ex).__name__+': '+str(ex)[:250]
    after=snapshot(repo);out_after=snapshot(outside)
    checks={'source_preserved_except_injected_changes':after==expected,'outside_preserved':out_after==out_before,'outcome_expected':bool(error)==want_error}
    if destination_before is not None:checks['preexisting_destination_preserved']=snapshot(workspace)==destination_before
    if case=='dirty_isolated':checks['latest_edit_preserved']=(workspace/'src/a.py').read_bytes()==b'LATEST EXTERNAL EDIT'
    if case=='late_isolated_edit':checks['limitation_demonstrated']=(workspace/'src/a.py').read_bytes()==b'AFTER OBSERVATION'
    rec={'case':case,'injection':hits,'expected':'reject and retain workspace' if want_error else 'qualify observed snapshot; source edits preserved', 'actual_error':error,'passed':all(checks.values()),'checks':checks,'source_before':before,'source_after':after,'outside_before':out_before,'outside_after':out_after,'workspace_after':snapshot(workspace) if workspace.is_dir() and not workspace.is_symlink() else {'mapping':'absent or symlink'},'automatic_cleanup':False,'owner_intervention':'retain/inspect failed workspace; retry fresh name','protected_files_affected':'none by implementation; explicit fixture injections recorded','qualification_returned':result is not None}
    return rec

CASES=['source_destination','admin_destination','write_enospc','fsync_eio','hard_crash_created','hard_crash_admin','hard_crash_verify','hard_crash_verified','happy','preexisting_destination','preexisting_symlink','missing_object','corrupt_object','wrong_parent','wrong_tree','wrong_commit','missing_candidate','substituted_candidate','candidate_mode','wrong_changes','wrong_sha256','source_index_lock','source_index_conflicts','hostile_filter','stale_state','active_ref_drift','review_ref_drift','crash_created','disk_full','permission_failure','workspace_parent_swap','crash_admin','internal_symlink','path_collision','real_permission_failure','isolated_index_lock','partial_write','old_target_edit','other_tracked_edit','old_two_inode_writers','crash_verify','dirty_isolated','wrong_mode','untracked_isolated','isolated_index_conflict','isolated_head_drift','isolated_refs','repeat_invocation','late_isolated_edit']

class IsolatedMaterializerFixtures(unittest.TestCase):
    def test_disposable_adversarial_cases(self):
        with tempfile.TemporaryDirectory(prefix='vixana-isolated-materializer-') as temp:
            base = Path(temp)
            for case in CASES:
                with self.subTest(case=case):
                    result = run(case, base)
                    self.assertTrue(result['passed'], f'{case}: {result["checks"]}')

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--cases',nargs='*');opts=p.parse_args()
    base=Path(tempfile.mkdtemp(prefix='activation-tests-'));records=[]
    for case in opts.cases or CASES:
        r=run(case,base);records.append(r);print(('PASS ' if r['passed'] else 'FAIL ')+case+' '+str(r['actual_error']),flush=True)
    Path(opts.output).write_text(json.dumps({'scratch':str(base),'records':records},indent=2))
    raise SystemExit(0 if all(r['passed'] for r in records) else 1)
