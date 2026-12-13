"""Phase 6. Standalone simulations, no broker dependencies."""
from pathlib import Path
import os,sys,json,math,statistics,csv
from datetime import date,timedelta,datetime,timezone
ROOT=Path(os.environ['USERPROFILE'])/'TradingAI-Research'
OUT=ROOT/'adaptive'
OUT.mkdir(exist_ok=True)
BLOCK={'TTWO','NFLX','XIACY','LULU','RNO','RNOP'}

def size(vol):
    return min(100,10/max(.1,2*vol*math.sqrt(10/252)))

def trend(x,breadth):
    return len(x)>=300 and sum(x[-100:])/100>sum(x[-300:])/300 and breadth>=.5

def initial():
    return dict(cash=1000,book={},peak=1000,nav=1000,halt=False,queue=None,age=21,fees=0,reason='',fills=0)

def step(s,returns,tradable,targets,eligible,day,fee=.0025):
    before=s['nav']
    for k,p in s['book'].items():
        p['value']*=returns[k]
    nav=s['cash']+sum(p['value'] for p in s['book'].values())
    orders=[]
    if s['queue'] is not None:
        desired=s['queue']
        for k in list(s['book']):
            if k not in desired and k in tradable:
                v=s['book'].pop(k)['value']
                s['cash']+=v*(1-fee)
                s['fees']+=v*fee
                orders.append(['exit',k,v])
        for k,v in desired.items():
            if k not in tradable or k in s['book']:continue
            cost=min(s['cash'],v)
            if cost<1:continue
            s['cash']-=cost
            s['book'][k]=dict(value=cost/(1+fee),basis=cost)
            s['fees']+=cost*fee/(1+fee)
            orders.append(['entry',k,cost])
        s['queue']=None
    s['nav']=s['cash']+sum(p['value'] for p in s['book'].values())
    s['peak']=max(s['nav'],s['peak'])
    s['fills']+=len(orders)
    if not s['halt'] and (before-s['nav']>=30 or s['peak']-s['nav']>=100):
        daily=before-s['nav']>=30
        draw=s['peak']-s['nav']>=100
        trigger='both' if daily and draw else ('daily' if daily else 'drawdown')
        s.update(halt=True,reason=day+' '+trigger,trigger=trigger)
    s['age']+=1
    losses={k for k,p in s['book'].items() if p['value']*(1-fee)<=p['basis']-10}
    if s['halt'] or not eligible:
        s['queue']={}
        s['age']=21
    elif s['age']>=21:
        s['queue']={k:v for k,v in targets.items() if k not in losses}
        s['age']=0
    elif losses:
        s['queue']={k:0 for k in s['book'] if k not in losses}
    s.update(day=day,orders=orders)
    return s

def backtest():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'validation'))
    from replay import load,rankings,np,bisect_left
    d,n,p,a,f,_=load(ROOT/'validation'/'inputs')
    r=rankings(n,p,a)
    spy=n.index('SPY')
    out=[]
    for i in range(bisect_left(d,'1997-01-01'),len(f)):
        if d[i][:4]!=d[i-1][:4]:
            states={key:initial() for key in ['fixed','trend','hybrid','stress']}
            start=i
        x=p[i-199:i+1]
        m=a[i]&np.isfinite(x).all(0)
        breadth=(x[-1,m]>x[:,m].mean(0)).mean()
        go=trend(p[i-299:i+1,spy],breadth)
        picks=[k for k in r[i][0] if n[k].split('-')[0] not in BLOCK]
        weighted={k:size(float(np.std(p[i-62:i+1,k]/p[i-63:i,k]-1,ddof=1)*np.sqrt(252))) for k in picks}
        for key,s in states.items():
            ret={}
            for k in s['book']:
                ret[k]=p[i,k]/p[i-1,k]*f[i-1]/f[i] if np.isfinite(p[i,k]) else .95
            # Missing marks are liquidated at a proxy and recorded.
            missing={k for k in s['book'] if not np.isfinite(p[i,k])}
            if missing:
                s['missing']=s.get('missing',0)+len(missing)
                s['queue']={k:0 for k in s['book'] if k not in missing}
            trade=set(np.flatnonzero(np.isfinite(p[i])))|missing
            step(s,ret,trade,weighted if key in ('hybrid','stress') else dict.fromkeys(picks,100),key=='fixed' or go,d[i],.005 if key=='stress' else .0025)
            s['dd']=max(s.get('dd',0),s['peak']-s['nav'])
        if i==len(f)-1 or d[i][:4]!=d[i+1][:4]:
            for key,s in states.items():
                out.append(dict(year=d[i][:4],model=key,profit=round(s['nav']-1000,2),drop=round(s['dd'],2),halt=s['halt'],fills=s['fills'],missing=s.get('missing',0),trigger=s.get('trigger','none'),reason=s['reason']))
    with (OUT/'years.csv').open('w',newline='') as fh:
        w=csv.DictWriter(fh,fieldnames=out[0]);w.writeheader();w.writerows(out)
    for key in states:
        rows=[v for v in out if v['model']==key]
        print(key,len(rows),round(statistics.median(v['profit'] for v in rows),2),sum(v['halt'] for v in rows),max(v['drop'] for v in rows),sum(v['missing'] for v in rows))

if __name__=='__main__':backtest()
