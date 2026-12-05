import argparse, json, queue, sqlite3, time, uuid, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from lab.payment import Pool, pay

def serve(port, db, telemetry, commit):
    pool = Pool(db)
    records = []
    lock = threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def send(self, status, payload, content_type='application/json'):
            body = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
            self.send_response(status); self.send_header('Content-Type',content_type)
            self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path == '/health':
                self.send(200, {'release':commit, 'pool_used':pool.used})
            elif self.path == '/metrics':
                with lock:
                    errors = sum(r['status'] != 200 for r in records)
                    self.send(200, f'payment_requests_total {len(records)}\npayment_errors_total {errors}\npayment_pool_used {pool.used}\npayment_pool_capacity {pool.capacity}\n','text/plain')
            else: self.send(404,{})
        def do_POST(self):
            if self.path != '/pay': self.send(404,{}); return
            started = time.time(); trace_id = uuid.uuid4().hex; status=200; error=None
            try: result=pay(pool, trace_id)
            except queue.Empty: status=503; error='pool_acquire_timeout'; result={'error':error}
            except sqlite3.Error: status=500; error='database_error'; result={'error':error}
            event={'trace_id':trace_id,'span_id':uuid.uuid4().hex[:16],'service_name':'payment','release_id':commit,'git_commit':commit,'observed_at':time.time(),'duration_ms':(time.time()-started)*1000,'status':status,'error':error,'pool_used':pool.used,'operation':'POST /pay'}
            with lock:
                records.append(event)
                with open(telemetry,'a') as f: f.write(json.dumps(event)+'\n')
            self.send(status,dict(result,trace_id=trace_id))
    ThreadingHTTPServer(('127.0.0.1',port),Handler).serve_forever()

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--port',type=int,required=True); p.add_argument('--db',required=True)
    p.add_argument('--telemetry',required=True); p.add_argument('--commit',required=True)
    serve(**vars(p.parse_args()))
