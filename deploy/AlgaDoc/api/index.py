"""Read-only public AlgaDoc API. Personal workspaces remain in the browser."""
import json,os,sys,tempfile,math
from pathlib import Path
from urllib.parse import urlsplit,parse_qsl,urlencode
from http.server import BaseHTTPRequestHandler
BASE=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(BASE))
sys.path.insert(0,str(BASE/'design/globe'))
ROOT=Path(tempfile.gettempdir())/'AlgaDoc'
ROOT.mkdir(parents=True,exist_ok=True)
os.environ['ALGADOC_CACHE_DIR']=str(ROOT)
os.environ['ALGADOC_RESEARCH']=str(ROOT/'research')
os.environ.setdefault('GDAL_HTTP_TIMEOUT','15')
os.environ.setdefault('GDAL_HTTP_CONNECTTIMEOUT','6')
os.environ.setdefault('GDAL_CACHEMAX','40')
import observations,outlook,scenes
from modules.outlook.forecast import read,utc
from modules.weather.provider import weather
from modules.risk.provider import risk
try:
    if sys.platform=='linux':
        import platform,ctypes
        arch='arm64' if platform.machine()=='aarch64' else 'amd64'
        lib=BASE/'lib'/f'libexpat-{arch}.so.1'
        if lib.exists():ctypes.CDLL(str(lib),mode=ctypes.RTLD_GLOBAL)
    from modules.water.provider import water
except (ImportError,OSError) as exc:
    print('Raster dependencies unavailable',str(exc)[:160],flush=True)
    water=None

def invoke(kind,payload):
    if kind=='risk':
        return risk(payload['request'],payload['weather'],payload['water'])
    return {'water':water,'weather':weather}[kind](payload)
observations.invoke=invoke

def route(path,auth=None):
    url=urlsplit(path)
    params=parse_qsl(url.query,keep_blank_values=True,max_num_fields=10)
    hints=[v for k,v in params if k=='route']
    op=hints[-1] if hints else url.path.split('/')[-1]
    qs=urlencode([(k,v) for k,v in params if k!='route'])
    if op in ('health','index','status'):
        flags=observations.status()
        if not water:flags.update(water=False,risk=False)
        flags['risk_snapshot']=flags['risk']
        return 200,dict(**flags,service='AlgaDoc',version='outlook-14',dated_taxa=read('dated-taxa')['totals'],revision=os.getenv('VERCEL_GIT_COMMIT_SHA','')[:12],
                      alpine=read('alpine'),hydrology=read('hydrology'),optical=read('optical-audit'),field_samples=read('station-import'),
                      reference_taxa=len(json.loads((BASE/'modules/risk/species.json').read_text())),
                      server_date=str(utc()),outlook=outlook.enabled,scenes=bool(water),
                      satellite_history=False,workspace='browser',archive=read('support'),measurements=read('observation-audit'))
    if op=='refresh':
        import hmac
        token=os.environ.get('CRON_SECRET')
        if not token or not hmac.compare_digest(auth or '', 'Bearer '+token):return 401,dict(error='Scheduled job only')
        from modules.outlook.live import refresh
        # One bounded rotation. Each lake also refreshes automatically when viewed.
        obs=read('observation-index')
        eligible=sorted(int(k) for k,v in obs.items() if 'olci' in v or 'aqua' in v)
        daily=[1414,eligible[utc().toordinal()%len(eligible)]]
        with __import__('concurrent.futures').futures.ThreadPoolExecutor(2) as jobs:
            result=list(jobs.map(lambda i:refresh(i,ROOT/'outlook',True),daily))
        return 200,dict(sites=daily,status=[v.get('status') for v in result])
    if op=='outlook':
        if any(k=='map' for k,v in params):return 400,dict(error='Satellite processing is scheduled separately.')
        return outlook.lookup(qs,ROOT)
    if op=='coastal':
        from modules.outlook import coastal
        return coastal.lookup(qs,ROOT)
    if op in ('weather','water','history','risk'):
        if op in ('water','risk') and not water:
            return 503,dict(error='Raster service unavailable')
        if op=='risk' and params.count(('snapshot','1'))==1:
            query=urlencode([(k,v) for k,v in params if k!='route' and (k,v)!=('snapshot','1')])
            return observations.lookup(op,query,include_inputs=True)
        return observations.lookup(op,qs)
    if op=='scenes':
        try:
            scene,bounds=scenes.parameters(qs)
        except (TypeError,ValueError):return 400,dict(error='Invalid scene or bounds')
        try:return 200,scenes.render(scene,bounds)
        except Exception:return 502,dict(error='Scene not available')
    if op=='monitoring':return 200,dict(enabled=False,checks=[],history=[],updates=[])
    return 404,dict(error='Unknown route')

class handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        try:
            code,result=route(self.path,self.headers.get("Authorization"))
            data=json.dumps(result,separators=(',',':'),allow_nan=False).encode()
        except (ValueError,TypeError,OverflowError):
            code,data=400,b'{"error":"Invalid request or unsupported data."}'
        except Exception as exc:
            print('AlgaDoc API',type(exc).__name__,flush=True)
            code,data=503,b'{"error":"Data provider temporarily unavailable."}'
        self.send_response(code)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)
