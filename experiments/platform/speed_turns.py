"""Needs running servers of each version, each with a copy of the same data. Versions take turns: two analyses at the same time, a report, a forecast. Seconds and peak memory of the server process. usage: speed_app.py OUT.json RUNS NAME=PORT=PID ...
--short: without the forecast. The password of the test servers is in S."""
import sys,threading
import json,urllib.request,time,sys,http.cookiejar
class S:
    def __init__(s,base,user='admin',pw='Correct-horse-battery-9'):
        s.b=base;s.o=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())).open
        if user: s('/api/auth/login',{'username':user,'password':pw})
    def __call__(s,p,body=None,method=None,raw=False):
        r=urllib.request.Request(s.b+p,None if body is None else json.dumps(body).encode(),{'Content-Type':'application/json','Origin':s.b},method=method)
        try: x=s.o(r,timeout=900).read()
        except urllib.error.HTTPError as e: raise RuntimeError(f'{p} {e.code} {e.read()[:400]}')
        return x if raw else json.loads(x or b'null')
    def wait(s,j,every=1,t=3000):
        t0=time.time()
        while time.time()-t0<t:
            d=s('/api/jobs/'+j)
            if d['status'] not in('queued','running'): return d
            time.sleep(every)
def box(lon,lat,km):
    import math
    a=km/2/110.57;b=km/2/(111.32*math.cos(math.radians(lat)))
    return {'type':'Polygon','coordinates':[[[lon-b,lat-a],[lon+b,lat-a],[lon+b,lat+a],[lon-b,lat+a],[lon-b,lat-a]]]}
AREAS={'Hinjawadi, Pune':(73.72,18.59,5),'Akurdi / Pimpri':(73.77,18.65,5),'Navi Mumbai airport':(73.07,18.99,6),'Ulwe':(73.03,18.97,4),'Baner, Pune':(73.78,18.56,4)}
def body(n,lon,lat,km,**k):
    return dict(roi_name=n,geometry=box(lon,lat,km),start='2019-01-01',end='2025-12-31',strategy='best_per_year',max_observations=7,index='ndvi',extra_indices=['ndbi','mndwi'],detectors=['index','cnn','sar'],auto_season=True,association={'place':'site'})|k

out,runs=sys.argv[1],int(sys.argv[2]); sites=[a.split('=') for a in sys.argv[3:] if '=' in a]
C={n:S(f'http://127.0.0.1:{p}') for n,p,_ in sites}; res={n:[] for n,_,_ in sites}
def rss(pid): return next(int(x.split()[1]) for x in open(f'/proc/{pid}/status') if x.startswith('VmRSS'))/1024
def timed(n,pid,start):
    peak=[rss(pid)];stop=threading.Event()
    def look():
        while not stop.wait(.2): peak[0]=max(peak[0],rss(pid))
    th=threading.Thread(target=look);th.start();t=time.time()
    js=[C[n].wait(j,.3) for j in start()]; stop.set();th.join()
    return [j['status'] for j in js],round(time.time()-t,1),round(peak[0])
for r in range(runs):
    k=r%len(sites)
    for n,port,pid in sites[k:]+sites[:k]:
        s=C[n]; row={}
        b=[body(a,*AREAS[a]) for a in ('Hinjawadi, Pune','Ulwe')]
        row['two analyses']=timed(n,pid,lambda: [s('/api/investigations',x)['investigation_id'] for x in b])
        row['report']=timed(n,pid,lambda: [s('/api/actions/report',{'name':'Hinjawadi, Pune','geometry':b[0]['geometry']})['job_id']])
        if '--short' not in sys.argv: ev=s('/api/events?page_size=30&sort=largest')['items'][r]['event_id']
        if '--short' not in sys.argv: row['forecast']=timed(n,pid,lambda: [s(f'/api/events/{ev}/forecast',{},'POST')['job_id']])
        res[n].append(row); print(n,r,row,flush=True); json.dump(res,open(out,'w'))
