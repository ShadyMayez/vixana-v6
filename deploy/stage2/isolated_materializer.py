"""Disposable detached materialization. No activation/cutover authority.
Linux/POSIX, trusted caller owns sandbox; no arbitrary same-UID exclusion claim.
"""
import hashlib, json, os, re, stat, struct, subprocess, zlib
from pathlib import Path

class Rejected(RuntimeError): pass

def require(ok, reason):
    if not ok: raise Rejected(reason)

def env():
    return {'PATH':'/usr/bin:/bin','HOME':'/nonexistent','LC_ALL':'C',
            'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null',
            'GIT_OPTIONAL_LOCKS':'0','GIT_NO_REPLACE_OBJECTS':'1',
            'GIT_NO_LAZY_FETCH':'1','GIT_TERMINAL_PROMPT':'0','GIT_ALLOW_PROTOCOL':''}

def git(repo,*args, data=None, fd=None):
    return subprocess.run(['/usr/bin/git','--no-optional-locks','-c','core.fsmonitor=false',
        '-c','core.hooksPath=/dev/null','-c','core.attributesFile=/dev/null',
        '-c','core.untrackedCache=false','-C',str(repo),*args],input=data,
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env(),check=True,
        pass_fds=(() if fd is None else (fd,))).stdout

def oid(kind, data):
    return hashlib.sha1(kind.encode()+b' '+str(len(data)).encode()+b'\0'+data).hexdigest()

def read_object(repo, ident, kind):
    require(bool(re.fullmatch('[0-9a-f]{40}',ident)), 'invalid object id')
    raw=git(repo,'cat-file',kind,ident)
    require(oid(kind,raw)==ident,'object identity mismatch')
    return raw

def tree(repo, ident, objects, prefix=''):
    raw=read_object(repo,ident,'tree');objects[ident]=('tree',raw)
    result={}; at=0
    while at<len(raw):
        sep=raw.index(b' ',at); end=raw.index(b'\0',sep)
        mode=raw[at:sep].decode(); name=raw[sep+1:end].decode('utf-8')
        require(name not in ('','.','..') and '/' not in name and '\\' not in name
                and name.lower()!='.git', 'unsafe path')
        child=raw[end+1:end+21].hex(); require(len(child)==40,'truncated tree');at=end+21
        path=prefix+name
        if mode=='40000': result.update(tree(repo,child,objects,path+'/'))
        else:
            require(mode in ('100644','100755'),'nonregular tree entry')
            require(path not in result,'duplicate path');result[path]=(mode,child)
    return result

def commit(repo, ident, objects):
    raw=read_object(repo,ident,'commit');objects[ident]=('commit',raw)
    headers=raw.split(b'\n\n',1)[0].decode().splitlines()
    return [s[5:] for s in headers if s.startswith('tree ')][0], [s[7:] for s in headers if s.startswith('parent ')]

def open_dir(path):
    p=Path(path);require(p.is_absolute(),'absolute sandbox parent required')
    fd=os.open('/',os.O_RDONLY|os.O_DIRECTORY)
    try:
        for c in p.parts[1:]:
            require(c not in ('.','..'),'unsafe parent')
            new=os.open(c,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd);fd=new
        return fd
    except BaseException: os.close(fd);raise

def put(rootfd, path, body, mode=0o644):
    parts=path.split('/');require(all(x not in ('','.','..') for x in parts),'unsafe write')
    fd=os.dup(rootfd)
    try:
        for c in parts[:-1]:
            try: os.mkdir(c,0o700,dir_fd=fd);os.fsync(fd)
            except FileExistsError: pass
            new=os.open(c,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd);fd=new
        f=os.open(parts[-1],os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode,dir_fd=fd)
        try:
            view=memoryview(body)
            while view:
                n=os.write(f,view);require(n>0,'short write');view=view[n:]
            os.fchmod(f,mode);os.fsync(f)
        finally: os.close(f)
        os.fsync(fd)
    finally: os.close(fd)

def index_bytes(entries):
    result=b'DIRC'+struct.pack('!II',2,len(entries))
    for path,(mode,ident) in sorted(entries.items()):
        name=path.encode(); entry=struct.pack('!10I',0,0,0,0,0,0,int(mode,8),0,0,0)
        entry+=bytes.fromhex(ident)+struct.pack('!H',min(len(name),4095))+name+b'\0'
        result+=entry+b'\0'*((-len(entry))%8)
    return result+hashlib.sha1(result).digest()

def manifest_tree(entries):
    root={}
    for path,(mode,ident) in entries.items():
        parts=path.split('/');node=root
        require(all(p not in ('','.','..') and p.lower()!='.git' and '\\' not in p for p in parts),'unsafe manifest path')
        for p in parts[:-1]:
            require(not isinstance(node.get(p),tuple),'manifest path collision')
            node=node.setdefault(p,{})
        require(parts[-1] not in node,'manifest duplicate/collision');node[parts[-1]]=(mode,ident)
    def build(node):
        raw=b''
        for name,value in sorted(node.items(),key=lambda kv:(kv[0]+('/' if isinstance(kv[1],dict) else '')).encode()):
            mode,ident=('40000',build(value)) if isinstance(value,dict) else value
            require(mode in ('40000','100644','100755'),'manifest mode')
            raw+=mode.encode()+b' '+name.encode()+b'\0'+bytes.fromhex(ident)
        return oid('tree',raw)
    return build(root)

def source(repo, spec):
    objects={};ct,parents=commit(repo,spec['commit'],objects)
    require(ct==spec['tree'] and parents==[spec['parent']],'commit ancestry/tree mismatch')
    pt,_=commit(repo,spec['parent'],objects)
    entries=tree(repo,ct,objects);old=tree(repo,pt,objects)
    expected={x['path']:(x['git_mode'],x['git_blob_sha']) for x in spec['files']}
    require(len(expected)==len(spec['files'])==spec['candidate_count'] and manifest_tree(expected)==spec['candidate_tree'],'candidate manifest mismatch')
    require(all(entries.get(p)==e for p,e in expected.items()),'candidate substitution')
    changes={p:('A' if p not in old else 'D' if p not in entries else 'M')
             for p in sorted(set(old)|set(entries)) if old.get(p)!=entries.get(p)}
    require(changes==spec['changes'],'parent-relative changes mismatch')
    for path,(mode,ident) in list(entries.items())+list(old.items()):
        # Only accepted commit objects are read; never current worktree payloads.
        raw=read_object(repo,ident,'blob');objects[ident]=('blob',raw)
    for f in spec['files']:
        require(hashlib.sha256(objects[f['git_blob_sha']][1]).hexdigest()==f['sha256'], 'candidate sha256 mismatch')
    return entries,objects

def refs(repo, spec):
    return {r:git(repo,'rev-parse','--verify',r).decode().strip() for r in spec['refs']}

def verify(fd, spec, entries):
    root=f'/proc/self/fd/{fd}'
    git(root,'fsck','--full','--no-reflogs',fd=fd)
    require(not os.path.lexists(root+'/.git/index.lock'),'isolated index lock')
    require(Path(root+'/.git/HEAD').read_text()==spec['commit']+'\n','not exact detached HEAD')
    require(git(root,'rev-parse','HEAD',fd=fd).decode().strip()==spec['commit'],'HEAD mismatch')
    require(not git(root,'for-each-ref',fd=fd),'unexpected isolated refs')
    require(git(root,'ls-files','--stage','-z',fd=fd)==b''.join(
        f'{mode} {ident} 0\t{path}'.encode()+b'\0' for path,(mode,ident) in sorted(entries.items())), 'index mismatch')
    att=[]
    for path,(mode,ident) in sorted(entries.items()):
        parent=os.dup(fd)
        try:
            parts=path.split('/')
            for c in parts[:-1]:
                new=os.open(c,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=parent);os.close(parent);parent=new
            f=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=parent)
            try:
                s=os.fstat(f);require(stat.S_ISREG(s.st_mode) and s.st_nlink==1,'nonregular/hardlinked file')
                chunks=[]
                while True:
                    b=os.read(f,1024*1024)
                    if not b:break
                    chunks.append(b)
                raw=b''.join(chunks)
                require(oid('blob',raw)==ident and stat.S_IMODE(s.st_mode)==int(mode,8)&0o777,'file content/mode drift')
                att.append({'path':path,'mode':mode,'blob':ident,'sha256':hashlib.sha256(raw).hexdigest()})
            finally:os.close(f)
        finally:os.close(parent)
    require(not git(root,'status','--porcelain=v1','--untracked-files=all','--ignored',fd=fd),'dirty isolated workspace')
    return att

def materialize(repo, parent, name, spec, hook=lambda *a:None):
    require(re.fullmatch('[A-Za-z0-9_-]+',name) is not None,'unsafe workspace name')
    destination=Path(parent)/name
    protected=[Path(repo).resolve(),Path(git(repo,'rev-parse','--absolute-git-dir').decode().strip()).resolve(),
               Path(git(repo,'rev-parse','--path-format=absolute','--git-common-dir').decode().strip()).resolve()]
    require(not any(destination.resolve().is_relative_to(p) for p in protected),'destination overlaps source repository/admin')
    before=refs(repo,spec);require(before==spec['refs'],'source ref drift')
    entries,objects=source(repo,spec);hook('objects',None)
    pfd=open_dir(parent);fd=None
    try:
        os.mkdir(name,0o700,dir_fd=pfd);os.fsync(pfd)
        fd=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=pfd)
        identity=os.fstat(fd);hook('created',fd)
        for ident,(kind,raw) in objects.items():
            put(fd,'.git/objects/'+ident[:2]+'/'+ident[2:],zlib.compress(kind.encode()+b' '+str(len(raw)).encode()+b'\0'+raw))
        put(fd,'.git/HEAD',(spec['commit']+'\n').encode())
        put(fd,'.git/config',b'[core]\nrepositoryformatversion = 0\nbare = false\nfilemode = true\nlogallrefupdates = false\n')
        put(fd,'.git/shallow',(spec['parent']+'\n').encode())
        # A valid empty refs directory, with no branch checkout or branch ref.
        gfd=os.open('.git',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
        try:os.mkdir('refs',0o700,dir_fd=gfd);os.fsync(gfd)
        finally:os.close(gfd)
        put(fd,'.git/index',index_bytes(entries));hook('admin',fd)
        for path,(mode,ident) in sorted(entries.items()):
            hook('before_file:'+path,fd);put(fd,path,objects[ident][1],int(mode,8)&0o777)
        hook('verify',fd);att=verify(fd,spec,entries);hook('verified',fd)
        require(refs(repo,spec)==before,'source refs changed during qualification')
        current_parent=open_dir(parent)
        try:
            old_parent=os.fstat(pfd);new_parent=os.fstat(current_parent)
            require((old_parent.st_dev,old_parent.st_ino)==(new_parent.st_dev,new_parent.st_ino),'parent mapping changed')
        finally:os.close(current_parent)
        now=os.stat(name,dir_fd=pfd,follow_symlinks=False)
        require((now.st_dev,now.st_ino)==(identity.st_dev,identity.st_ino) and stat.S_ISDIR(now.st_mode),'workspace mapping changed')
        return {'state':'QUALIFIED_AT_OBSERVATION_ONLY','commit':spec['commit'],'tree':spec['tree'],
                'candidate_count':len(spec['files']),'change_count':len(spec['changes']), 'files':att,
                'cleanup':'No automatic deletion or repair; failed workspaces retained; restart in a fresh name.'}
    finally:
        if fd is not None:os.close(fd)
        os.close(pfd)

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('parent');p.add_argument('name');p.add_argument('spec')
    a=p.parse_args();print(json.dumps(materialize(a.source,a.parent,a.name,json.loads(Path(a.spec).read_text())),indent=2))
