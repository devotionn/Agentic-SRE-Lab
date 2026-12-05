import hashlib, json, re, subprocess, time
from pathlib import Path
from urllib.request import urlopen

def canonical(obj): return json.dumps(obj,sort_keys=True,separators=(',',':')).encode()
def git(root,*args): return subprocess.check_output(['git','-C',str(root),*args],text=True,timeout=5).strip()

class Gateway:
    def __init__(self, root, manifest, raw_dir, endpoint, telemetry, start, end, incident):
        self.root=Path(root); self.manifest=dict(manifest); self.raw=Path(raw_dir); self.raw.mkdir(parents=True,exist_ok=True)
        self.endpoint=endpoint; self.telemetry=Path(telemetry); self.start=start; self.end=end; self.incident=incident; self.items={}; self.calls=[]
        sha=manifest['git_commit']
        if not re.fullmatch(r'[0-9a-f]{40}',sha) or git(root,'rev-parse',sha+'^{commit}')!=sha: raise ValueError('invalid release')
    def collect(self, tool):
        if len(self.calls)>=16: raise ValueError('budget exhausted')
        if tool not in {'query_metrics','query_logs','query_traces','resolve_release_commit','search_versioned_source'}: raise PermissionError('tool denied')
        try:
            if tool=='query_metrics':
                with urlopen(self.endpoint+'/metrics',timeout=2) as r: payload=r.read(16384).decode()
            elif tool in {'query_logs','query_traces'}:
                payload=[]
                with self.telemetry.open() as f:
                    for line in f:
                        item=json.loads(line)
                        if self.start<=item['observed_at']<=self.end and item['git_commit']==self.manifest['git_commit']: payload.append(item)
                        if len(payload)>=100: break
            elif tool=='resolve_release_commit': payload=self.manifest
            else: payload=git(self.root,'show',self.manifest['git_commit']+':lab/payment.py')
            status='ok'
        except (OSError,ValueError,subprocess.SubprocessError) as e: payload={'error_type':type(e).__name__}; status='failed'
        self.calls.append({'tool':tool,'status':status,'at':time.time()})
        raw=canonical(payload); digest=hashlib.sha256(raw).hexdigest()
        key='E-'+hashlib.sha256(canonical([self.incident,tool,digest,len(self.calls)])).hexdigest()[:20]
        (self.raw/(key+'.json')).write_bytes(raw)
        item={'evidence_id':key,'incident_id':self.incident,'source':tool,'evidence_type':tool,'query_parameters':{},'observed_at':self.end,'collected_at':time.time(),'time_window':[self.start,self.end],'release_id':self.manifest['git_commit'],'raw_artifact_uri':key+'.json','content_hash':digest,'collection_status':status,'structured_payload':payload,'provenance':'local sandbox','limitations':'cumulative isolated metrics; logs and trace-like events share one source'}
        self.items[key]=item
        return item
    def validate(self, ids):
        if not ids: return False
        for key in ids:
            e=self.items.get(key)
            if not e or e['incident_id']!=self.incident or e['release_id']!=self.manifest['git_commit'] or e['collection_status']!='ok': return False
            try: raw=(self.raw/(key+'.json')).read_bytes()
            except OSError: return False
            if hashlib.sha256(raw).hexdigest()!=e['content_hash'] or raw!=canonical(e['structured_payload']): return False
        return True
