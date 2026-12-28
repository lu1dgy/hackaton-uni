"""Single-stream public MOENV historic download form for reservoirs in 2025 and 2026."""
from pathlib import Path
import runpy,sys,os,requests,fcntl,json,datetime as dt,time,hashlib,re,html
R=Path(__file__).resolve().parent
F=runpy.run_path(str(R/'AlgaDoc-fetch.py'))
raw,get=F['raw'],F['get']
url='https://wq.moenv.gov.tw/EWQP/zh/ConService/DownLoad/HistoryData.aspx'
def form(s):
    return {n:html.unescape(v)for n,v in re.findall(r'<input type="hidden" name="([^"]+)"[^>]*?value="([^"]*)"',s)}
def post(expand=True):
    dest="tw-history-full.ods" if expand else "tw-dams.ods"
    if raw(dest).exists():return
    with requests.Session()as sess,raw('network.lock').open('a')as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        sess.headers.update({'User-Agent':'AlgaDoc/1.0 (water quality research)'})
        def handle(k,fields=None):
            rec={'key':k,'url':url,'size':0,'action':'POST' if fields else 'GET'}
            time.sleep(.8)
            try:
                with sess.request(rec['action'],url,data=fields,stream=True,timeout=(10,40))as r:
                    print(k,r.status_code,r.headers.get('Content-Type'),flush=True)
                    rec.update(status=r.status_code,ctype=r.headers.get('Content-Type'))
                    r.raise_for_status()
                    data=bytearray()
                    for part in r.iter_content(65536):
                        rec['size']+=len(part)
                        if rec['size']>8_000_000:raise ValueError('size')
                        data.extend(part)
                    rec['sha256']=hashlib.sha256(data).hexdigest()
                    if k.endswith('ods')and not data.startswith(b'PK'):
                        print('Form response',re.findall(r'alert\([^)]*\)',data.decode(errors='replace'))[-4:])
                        k='tw-response.html'
                    dst=raw(k);tmp=dst.with_suffix('.part');tmp.write_bytes(data);tmp.replace(dst)
                    return data.decode('utf8',errors='replace')
            finally:
                rec['fetched_utc']=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
                with raw('transfer.jsonl').open('a')as f:f.write(json.dumps(rec)+'\n')
        a=handle('tw-history-form.html');d=form(a)
        p='ctl00$CPH1$'
        assert 'value="Dam"' in a and 'rbl_WaterType$2' in a
        d.update({'__EVENTTARGET':p+'rbl_WaterType$2','__EVENTARGUMENT':'',p+'rbl_WaterType':'Dam',p+'ddl_County':'-1',p+'ddl_StartTime':'2026',p+'ddl_EndTime':'2026'})
        s=handle('tw-dams-form.html',d)
        assert re.search('value="Dam" checked',s)
        assert 'value="all"' in s and 'value="2025"' in s
        if expand:
            for k in ['ddl_County','ddl_StartTime']:
                d=form(s)
                d.update({'__EVENTTARGET':p+k,'__EVENTARGUMENT':'',p+'rbl_WaterType':'Dam',p+'ddl_County':'0',p+'lbx_Localtion':'all',p+'ddl_StartTime':'2025',p+'ddl_EndTime':'2026'})
                s=handle('tw-'+k+'.html',d)
        d=form(s)
        d.update({'__EVENTTARGET':'','__EVENTARGUMENT':'',p+'rbl_WaterType':'Dam',p+'ddl_County':'0',p+'lbx_Localtion':'all',p+'ddl_StartTime':'2025',p+'ddl_EndTime':'2026',p+'btn_Download':'下載(ods)'})
        handle(dest,d)
def references():
    source=runpy.run_path(str(R/'AlgaDoc-recent.py'))
    source['complete']()
    # Follow the national catalogue's public CSV links verbatim. No credentials supplied.
    for gov,code,filename in [('tw-sites.html','08','tw-sites.csv'),('tw03-gov.html','03','tw03-current.csv')]:
        s=html.unescape(raw(gov).read_text()).replace('\\u002F','/')
        u=re.search('"encodingFormat":"CSV","contentUrl":"([^"]+)"',s).group(1)
        assert u.startswith('https://data.moenv.gov.tw/api/v2/wqx_p_'+code+'?') and u.endswith('format=CSV')
        try: p=get(filename,u)
        except Exception as error:raise RuntimeError('Source link unavailable, review the public catalogue') from None
        print(filename,p.stat().st_size,flush=True)
if __name__=='__main__':
    references()
    post()
