import hashlib, json, re, subprocess, time
from pathlib import Path
from urllib.request import urlopen

def canonical(obj): return json.dumps(obj,sort_keys=True,separators=(',',':')).encode()
def git(root,*args): return subprocess.check_output(['git','-C',str(root),*args],text=True,timeout=5).strip()

class EvidenceSeal:
    """In-process trust anchor for raw bytes AND their complete evidence envelope.

    The public items are mutable for export/inspection, never authoritative.
    This is tamper detection inside the trusted controller, not a signature or
    an offline attestation. A failed verification is sticky for this run.
    """
    def __init__(self):
        self._raw_hashes = {}
        self._record_hashes = {}
        self._rejected = {}

    def seal(self, key, item, raw):
        digest = hashlib.sha256(raw).hexdigest()
        if key in self._rejected or (key in self._raw_hashes and self._raw_hashes[key] != digest):
            raise ValueError("cannot reseal rejected or changed raw evidence")
        self._raw_hashes[key] = digest
        self._record_hashes[key] = hashlib.sha256(canonical(item)).hexdigest()

    def check(self, key, item, raw_path):
        if key in self._rejected:
            return self._rejected[key]
        if not isinstance(item, dict) or key not in self._record_hashes:
            return "unknown_evidence"
        try:
            raw = raw_path.read_bytes()
        except OSError:
            reason = "raw_artifact_missing"
        else:
            try:
                digest = self._raw_hashes[key]
                if (hashlib.sha256(raw).hexdigest() != digest
                        or item.get("content_hash") != digest
                        or raw != canonical(item["structured_payload"])):
                    reason = "raw_artifact_tampered"
                elif hashlib.sha256(canonical(item)).hexdigest() != self._record_hashes[key]:
                    reason = "evidence_metadata_tampered"
                else:
                    return None
            except (KeyError, TypeError, ValueError, RecursionError):
                reason = "evidence_record_invalid"
        self._rejected[key] = reason
        return reason

class Gateway:
    def __init__(self, root, manifest, raw_dir, endpoint, telemetry, start, end, incident):
        self.root=Path(root); self.manifest=dict(manifest); self.raw=Path(raw_dir); self.raw.mkdir(parents=True,exist_ok=True)
        self.endpoint=endpoint; self.telemetry=Path(telemetry); self.start=start; self.end=end; self.incident=incident; self.items={}; self.calls=[]; self._seal=EvidenceSeal()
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
        item={'evidence_id':key,'incident_id':self.incident,'source':tool,'evidence_type':tool,'query_parameters':{},'observed_at':self.end,'collected_at':time.time(),'time_window':[self.start,self.end],'release_id':self.manifest['git_commit'],'raw_artifact_uri':key+'.json','content_hash':digest,'collection_status':status,'structured_payload':json.loads(raw),'provenance':'local sandbox','limitations':'cumulative isolated metrics; logs and trace-like events share one source'}
        self._seal.seal(key,item,raw)
        self.items[key]=item
        return item
    def validate(self, ids):
        if not isinstance(ids,(list,tuple)) or not ids or not all(isinstance(i,str) for i in ids): return False
        for key in ids:
            e=self.items.get(key)
            if not e: return False
            reason=self._seal.check(key,e,self.raw/(key+'.json'))
            if reason:
                if isinstance(e,dict):
                    e.update(integrity_status="failed",evidence_applicability="rejected",rejection_reasons=[reason])
                return False
            if e['incident_id']!=self.incident or e['release_id']!=self.manifest['git_commit'] or e['collection_status']!='ok': return False
        return True
