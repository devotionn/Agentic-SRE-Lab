import json, os, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from psycopg_pool import ConnectionPool, PoolTimeout
from psycopg import Error
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from payment import pay

SHA=os.environ["RELEASE_COMMIT"]
provider=TracerProvider(resource=Resource.create({"service.name":"payment","service.version":SHA,"deployment.environment":"sre-lab"}))
provider.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter(endpoint=os.environ["OTLP_ENDPOINT"],timeout=2)))
trace.set_tracer_provider(provider)
tracer=trace.get_tracer("payment")
pool=ConnectionPool(os.environ["DATABASE_URL"],min_size=4,max_size=4,timeout=0.3,kwargs={"autocommit":True},open=True)
pool.wait(timeout=30)
lock=threading.Lock()
requests=errors=0
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,code,payload,kind="application/json"):
        body=(payload if isinstance(payload,str) else json.dumps(payload)).encode()
        self.send_response(code); self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path=="/health": self.send(200,{"release":SHA}); return
        if self.path=="/metrics":
            stats=pool.get_stats()
            with lock:
                self.send(200,f"payment_requests_total {requests}\npayment_errors_total {errors}\npayment_pool_used {stats['pool_size']-stats['pool_available']}\npayment_pool_capacity 4\n","text/plain; version=0.0.4")
            return
        self.send(404,{})
    def do_POST(self):
        global requests,errors
        if self.path!="/pay": self.send(404,{}); return
        started=time.time()
        with tracer.start_as_current_span("POST /pay") as span:
            span.set_attribute("git.commit",SHA)
            code=200; error=None
            try: result=pay(pool)
            except PoolTimeout: code=503; error="pool_acquire_timeout"; result={"error":error}
            except Error: code=500; error="database_error"; result={"error":error}
            span.set_attribute("http.response.status_code",code)
            if error:
                span.set_status(trace.Status(trace.StatusCode.ERROR,error))
            ctx=span.get_span_context()
            trace_id=f"{ctx.trace_id:032x}"
            event={"trace_id":trace_id,"span_id":f"{ctx.span_id:016x}","service_name":"payment","git_commit":SHA,"observed_at":time.time(),"duration_ms":(time.time()-started)*1000,"status":code,"error":error}
            with lock:
                requests+=1; errors+=int(code!=200)
                print(json.dumps(event),flush=True)
        self.send(code,dict(result,trace_id=trace_id))
ThreadingHTTPServer(("0.0.0.0",8080),Handler).serve_forever()
