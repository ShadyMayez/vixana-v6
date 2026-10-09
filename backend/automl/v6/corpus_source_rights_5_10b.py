"""Resolve ambiguous OpenML declarations only through explicitly linked UCI dataset pages."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
from urllib.parse import unquote,urlsplit
import requests
from .corpus_acquisition_5_10 import sha_file,write_json
from .corpus_acquisition_5_10b import fetch_json,DEV,LICENSES,BASELINE,unsupported_source,family,PILOT

AMBIGUOUS={'Public','public','Publicly available','Unknown','See source','Free','Undefined'}
LINK=re.compile(r'https?://(?:www\.)?archive\.ics\.uci\.edu/(?:ml/datasets/[^\s<>\]\"#?]+|dataset/\d+(?:/[^\s<>\]\"#?]*)?)',re.I)


def normalize(text):return re.sub('[^a-z0-9]','',unquote(text).lower())


def linked_id(description,index):
    primary=description.get('original_data_url') or ''
    text=description.get('description','')
    links=(LINK.findall(primary) if isinstance(primary,str) else []) or (LINK.findall(text) if isinstance(text,str) else [])
    found=set()
    for link in links:
        path=urlsplit(link).path.rstrip('.,/')
        numeric=re.search(r'/dataset/(\d+)',path)
        if numeric:found.add(int(numeric.group(1)))
        else:
            key=normalize(path.split('/datasets/',1)[-1])
            if key in index:found.add(index[key])
    return next(iter(found)) if len(found)==1 else None


def resolve(root=DEV):
    out=root/'licensing';out.mkdir(exist_ok=True)
    rows=fetch_json('https://archive.ics.uci.edu/api/datasets/list',out/'uci_catalog.json')['data']
    index={normalize(r['name']):int(r['id']) for r in rows}
    metadata=[json.loads(p.read_text())['data_set_description'] for p in (root/'acquisition').glob('metadata_*.json')]
    # Prefer the already-frozen pilot's canonical families, then curated OpenML source names.
    doi_families={}
    for d in sorted(metadata,key=lambda d:int(d['id'])):
        url=str(d.get('original_data_url',''))
        if 'doi.org/' in url:doi_families[url.split('doi.org/',1)[-1].lower()]=family(d['name'])
    for base in (PILOT,PILOT/'heldout_extension'):
        for d in json.loads((base/'acquisition_manifest.json').read_text())['datasets']:
            url=str(d.get('attribution',{}).get('original_data_url',''))
            if 'doi.org/' in url:doi_families[url.split('doi.org/',1)[-1].lower()]=family(d['dataset_name'])
    candidates=[];failed=[]
    for d in metadata:
        if d.get('licence') not in AMBIGUOUS or not d.get('default_target_attribute') or BASELINE.search(d['name']) or unsupported_source(d):continue
        uid=linked_id(d,index)
        if uid is not None:candidates.append((d,uid))
    # Fetch each primary identity once; metadata never substitutes a repository-code license.
    identities={}
    def fetch(uid):
        try:
            api=fetch_json(f'https://archive.ics.uci.edu/api/dataset?id={uid}',out/f'uci_{uid}.json')['data']
            if int(api['uci_id'])!=uid:raise ValueError('UCI dataset identity mismatch')
            if BASELINE.search(api['name']) or unsupported_source({'name':api['name'],'description':api.get('abstract','')+' '+str(api.get('additional_info',''))}):raise ValueError('UCI source outside corpus scope')
            page=out/f'uci_{uid}.html'
            if not page.exists():
                response=requests.get(api['repository_url'],timeout=(10,35));response.raise_for_status();page.write_text(response.text)
            text=page.read_text()
            if not re.search(r'This dataset is licensed under a\s*<a href="https://creativecommons.org/licenses/by/4.0/legalcode"',text):raise ValueError('No explicit dataset CC BY 4.0 declaration')
            return uid,{'uci_id':uid,'uci_name':api['name'],'uci_api_url':f'https://archive.ics.uci.edu/api/dataset?id={uid}',
              'uci_api_sha256':sha_file(out/f'uci_{uid}.json'),'license':'CC BY 4.0','license_source':api['repository_url'],
              'license_page_sha256':sha_file(page),'dataset_doi':api.get('dataset_doi'),
              'canonical_family':doi_families.get(str(api.get('dataset_doi','')).lower(),family(api['name']))}
        except (requests.RequestException,ValueError,KeyError) as e:return uid,{'error':f'{type(e).__name__}: {e}'}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for uid,result in pool.map(fetch,sorted({uid for _,uid in candidates})):identities[uid]=result;print('UCI_RIGHTS',uid,result.get('license',result.get('error')),flush=True)
    resolutions={}
    for d,uid in candidates:
        record=identities[uid]
        if 'error' in record:failed.append({'dataset_id':str(d['id']),'reason':record['error']});continue
        resolutions[str(d['id'])]=dict(record,original_openml_license=d.get('licence'),
            openml_metadata_sha256=sha_file(root/'acquisition'/f"metadata_{d['id']}.json"),
            identity_binding='Explicit UCI dataset locator in original_data_url or unambiguous source description',
            scope='Original linked dataset license declaration; preserve attribution and OpenML transformation provenance')
    write_json(out/'resolutions.json',{'datasets':resolutions,'quarantine':failed,'official_catalog_sha256':sha_file(out/'uci_catalog.json')})
    print('RIGHTS_RESOLVED',len(resolutions),'PRIMARY_DATASETS',len(identities),flush=True)

if __name__=='__main__':resolve()
