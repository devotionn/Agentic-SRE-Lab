import queue, time, types
import pytest
from lab.payment import Pool, pay
from lab.evidence import Gateway, git
from lab.experiment import ROOT, RELEASES, run

def test_pool_regression(tmp_path):
    pool=Pool(tmp_path/'db'); [pay(pool,str(i)) for i in range(8)]; assert pool.used==0

def test_historical_regression(tmp_path):
    for ref, expected in [('v1',True),('v2',False),('v3',True)]:
        module=types.ModuleType('payment_fixture'); exec(git(ROOT,'show',RELEASES[ref]+':lab/payment.py'),module.__dict__)
        pool=module.Pool(tmp_path/(ref+'.db'))
        def assertion():
            for i in range(8): module.pay(pool,str(i))
            assert pool.used==0
        if expected: assertion()
        else:
            with pytest.raises(queue.Empty): assertion()

def test_gateway(tmp_path):
    g=Gateway(ROOT,{'git_commit':RELEASES['v2']},tmp_path/'raw','http://127.0.0.1:1',tmp_path/'missing',0,time.time(),'test')
    e=g.collect('search_versioned_source'); assert 'pass  # regression' in e['structured_payload']; assert g.validate([e['evidence_id']]); assert not g.validate(['fake'])
    with pytest.raises(PermissionError): g.collect('execute_shell')
    failure=g.collect('query_logs'); assert failure['collection_status']=='failed'; assert not g.validate([failure['evidence_id']])
    (g.raw/e['raw_artifact_uri']).write_text('tampered'); assert not g.validate([e['evidence_id']])

def test_live_http_infrastructure(tmp_path):
    assert run(tmp_path)['passed']

def test_missing_model_configuration(tmp_path, monkeypatch):
    from lab.agent import investigate
    for name in ('SRE_MODEL_API_KEY','SRE_MODEL_URL','SRE_MODEL_ID'): monkeypatch.delenv(name,raising=False)
    assert investigate(None)['status']=='BLOCKED'
