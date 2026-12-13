"""Offline research only. Does not import the order tool, credentials or portfolio."""
import csv
import hashlib
import json
import os
import re
import sys
from bisect import bisect_left
from datetime import date
from pathlib import Path
from statistics import mean, median, stdev
from math import sqrt
import numpy as np

ROOT = Path(os.environ['USERPROFILE'])/'TradingAI-Research'
HERE = Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/'lib'),str(HERE.parent/'research')]
import duckdb
from engine import rebalance, screen, candidates

START='1996-01-02'
RULES=('Momentum','Low volatility')
BLOCK={'TTWO','NFLX','XIACY','LULU','RNOP','RNO'}
COST=.0025
HORIZONS=(1,5,10,20)
OUT=ROOT/'validation'


def ensure(cond,msg):
    if not cond:
        raise ValueError(msg)


def checksum(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def load_fx(path):
    fx={}
    with path.open() as file:
        for row in csv.DictReader(file):
            val=row['DEXUSUK']
            if val and val!='.':
                rate=float(val)
                ensure(.5<rate<3,'Invalid FX')
                fx[row['observation_date']]=rate
    return fx


def aligned(dates,fx):
    keys=sorted(fx)
    from bisect import bisect_right
    refs=[keys[bisect_right(keys,d)-1] for d in dates]
    ensure(all(0<=(date.fromisoformat(d)-date.fromisoformat(r)).days<=5 for d,r in zip(dates,refs)),'FX gap')
    return np.array([fx[r] for r in refs]),sum(a!=b for a,b in zip(dates,refs))


def load(root):
    fx=load_fx(root/'DEXUSUK.csv')
    with (root/'recycled_tickers.csv').open(encoding='utf-8-sig') as f:
        exclude={row['ticker'] for row in csv.DictReader(f)}
    with duckdb.connect(config={'memory_limit':'1GB','threads':3,'autoinstall_known_extensions':False,
                                'autoload_known_extensions':False}) as db:
        db.execute("""create temp table prices as select ticker,date::date::varchar d,adj_close::double p
                 from read_parquet(?) where date>=date '1995-01-01' and source != 'carried-patch'""",
                 [str(root/'prices.parquet')])
        dates=[row[0] for row in db.execute("select d from prices where ticker='SPY' order by d").fetchall()]
        ensure(len(dates)==len(set(dates)) and START in dates,'Bad calendar')
        ensure(all(0<(date.fromisoformat(b)-date.fromisoformat(a)).days<=8 for a,b in zip(dates,dates[1:])),'Calendar gap')
        intervals=db.execute('''select ticker,start::date::varchar,"end"::date::varchar from read_parquet(?)
                             where "end" is null or "end">=date '1995-01-01' ''',[str(root/'membership_intervals.parquet')]).fetchall()
        names=sorted(({r[0] for r in intervals}-exclude)|{'SPY'})
        ensure(all(re.fullmatch(r'[A-Za-z0-9.-]{1,32}',s) for s in names),'Symbol')
        ids={name:i for i,name in enumerate(names)}
        active=np.zeros((len(dates),len(names)),dtype=bool)
        for name,a,b in intervals:
            if name in ids:
                active[bisect_left(dates,a):bisect_left(dates,b) if b else len(dates),ids[name]]=True
        ensure(np.all((active.sum(1)>=475)&(active.sum(1)<=525)),'Membership coverage')
        db.execute('create temp table tickers as select unnest(?) as ticker,unnest(?) as k',[names,list(range(len(names)))])
        db.execute('create temp table sessions as select unnest(?) as d,unnest(?) as i',[dates,list(range(len(dates)))])
        data=db.execute('select i,k,p from prices join tickers using(ticker) join sessions using(d)').fetchnumpy()
        px=np.full(active.shape,np.nan)
        px[data['i'],data['k']]=data['p']
        valid=np.isfinite(px)&(px>0)
        ensure(int(valid.sum())==len(data['p']),'Bad or duplicate prices')
        ensure(valid[:,ids['SPY']].all(),'SPY missing')
        ensure(np.max((active & ~valid).sum(1))<=15,'Missing prices')
    end=bisect_left(dates,max(fx)+'Z')
    rates,carried=aligned(dates[:end],fx)
    return dates,names,px,active,rates,carried


def rollsum(x,n):
    result=np.nancumsum(x,axis=0)
    result[n:]-=result[:-n]
    result[:n-1]=0
    return result


def rankings(names,px,active,literal=False):
    """Trailing rolling windows. Tie breaks match engine.screen then candidates."""
    ok=active & (rollsum(np.isfinite(px).astype('i'),200)==200)
    ok &= px>rollsum(px,200)/200
    ret=np.full_like(px,np.nan)
    ret[1:]=px[1:]/px[:-1]-1
    vol=np.sqrt(np.maximum(0,(rollsum(ret**2,63)-rollsum(ret,63)**2/63)*252/62))
    ranked=[]
    for i in range(len(px)):
        if i<199:
            ranked.append(([],[],None,None))
            continue
        universe=np.flatnonzero(ok[i])
        m=px[i,universe]/px[i-126,universe]-1
        order=universe[np.argsort(-m,kind='stable')]
        mom=[int(k) for k in order if px[i,k]>px[i-126,k]][:10]
        low=list(map(int,order[np.argsort(vol[i,order],kind='stable')[:10]]))
        picks=[]
        for k in low:
            # A -YYYYMM suffix distinguishes historical listings. It was unknown on the day.
            s=names[k] if literal else re.sub(r'-\d{6}$','',names[k])
            if (re.fullmatch('[A-Z]{1,5}',s) and s not in BLOCK and px[i,k]>px[i-21,k]
                    and px[i,k]>px[i-126,k] and vol[i,k]<=.25):
                picks.append(k)
        k=picks[0] if picks else None
        ranked.append((mom,low,k,float(vol[i,k]) if k is not None else None))
    return ranked


def validate_ranks(names,px,active,ranks):
    count=0
    for i in [*range(250,len(px),127),len(px)-1]:
        members=[names[k] for k in np.flatnonzero(active[i])]
        prices={names[k]:[v if np.isfinite(v) else None for v in px[i-199:i+1,k]] for k in np.flatnonzero(active[i])}
        rows=screen(prices,members,199)
        for j,rule in enumerate(RULES):
            ensure(candidates(rows,rule)==[names[k] for k in ranks[i][j]],f'Rank mismatch {i}')
        count+=1
    return count


def metrics(values):
    a=np.asarray(values)
    dd=a/np.maximum.accumulate(a)-1
    r=a[1:]/a[:-1]-1
    return dict(end=round(float(a[-1]),2),cagr=float((a[-1]/a[0])**(252/len(r))-1),
                worst=float(dd.min()),vol=float(r.std(ddof=1)*sqrt(252)),worstDay=round(float(np.diff(a).min()),2),
                lossDays30=int((np.diff(a)<=-30).sum()),
                maxDropGBP=round(float((a-np.maximum.accumulate(a)).min()),2))


def books(dates,names,usd,active,rates,ranks,first,fee,loss):
    """Ten equal slots. Adjusted price ratios, with no automatic stop or profit target."""
    px=usd[:len(rates)]/rates[:,None]
    start=bisect_left(dates,first)
    result={}
    logs=[]
    for j,rule in enumerate(RULES):
        book,cash,curve,pending,exits,costs={},1000.,[],None,0,0.
        skipped=frozen=0
        for i in range(start,len(px)):
            for k in list(book):
                b=i-1
                while b>=0 and not np.isfinite(px[b,k]):
                    b-=1
                ensure(0<=b and i-b<=15,f'Unpriced {names[k]} on {dates[i]}')
                if np.isfinite(px[i,k]):
                    book[k]*=px[i,k]/px[b,k]
                elif not active[i,k]:
                    payout=book.pop(k)*(1-loss)
                    cash+=payout
                    exits+=1
                    logs.append((rule,dates[i],dates[i],names[k],'estimated exit',round(payout,4),0))
            if pending is not None:
                # No fill at a missing price. Freeze unsellable lots outside the rebalance.
                locked={k:v for k,v in book.items() if not np.isfinite(px[i,k])}
                frozen+=len(locked)
                allowed=[k for k in pending if np.isfinite(px[i,k])]
                skipped+=len(pending)-len(allowed)
                tradable={k:v for k,v in book.items() if k not in locked}
                new,cash,turnover,cost=rebalance(tradable,cash,allowed,fee)
                new.update(locked)
                held=set(book)|set(new)
                costs+=cost
                for k in sorted(held):
                    delta=new.get(k,0)-book.get(k,0)
                    if abs(delta)>1e-7:
                        logs.append((rule,dates[i-1],dates[i],names[k],'buy' if delta>0 else 'sell',round(abs(delta),4),round(abs(delta)*fee,4)))
                book=new
                pending=None
            curve.append(float(sum(book.values())+cash))
            if (i-start)%21==0:
                pending=ranks[i][j]
        result[rule]=dict(nav=curve,estimatedExits=exits,fees=round(costs,2),skipped=skipped,frozen=frozen)
    spy=px[start:,names.index('SPY')]
    result['SPY']=dict(nav=(spy/spy[0]*1000).tolist(),estimatedExits=0,fees=0)
    return result,logs
