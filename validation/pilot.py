"""Evaluate repeated historical candidate decisions. The live pilot is one attempt only."""
import numpy as np
from statistics import mean,median
from replay import COST, HORIZONS, metrics,ensure


def path(k,first,px,active,last,loss):
    values=[1.]
    flag=''
    start=px[first,k]
    for i in range(first+1,last+1):
        if np.isfinite(px[i,k]):
            values.append(px[i,k]/start)
        elif active[i,k]:
            values.append(values[-1])
            flag='carried'
        else:
            values.extend([values[-1]*(1-loss)]*(last+1-i))
            flag='estimated exit'
            break
    return np.array(values),flag


def journal(dates,names,usd,active,fx,ranks,start,fee=COST,loss=.05):
    """Index by decision date. The next day's closing print is an entry proxy."""
    px=usd[:len(fx)]/fx[:,None]
    spy=names.index('SPY')
    fee_ratio=(1-fee)/(1+fee)
    trades=[]
    for i in range(start,len(px)):
        k=ranks[i][2]
        t=dict(signal=dates[i],listing=names[k] if k is not None else '',vol63=ranks[i][3],
               session=i-start,state='no candidate')
        trades.append(t)
        if k is None:
            continue
        t.update(m21=usd[i,k]/usd[i-21,k]-1,m126=usd[i,k]/usd[i-126,k]-1,
                 above200=usd[i,k]/np.mean(usd[i-199:i+1,k])-1)
        j=i+1
        if j>=len(px) or not np.isfinite(px[j,k]):
            t['state']='no next mark'
            continue
        t.update(entry=dates[j],state='observed',closeProxy=bool(usd[j,k]<=usd[i,k]),nextMove=usd[j,k]/usd[i,k]-1)
        end=min(len(px)-1,j+max(HORIZONS))
        a,flag=path(k,j,px,active,end,loss)
        t['exception']=flag
        b=px[j:end+1,spy]/px[j,spy]
        # Matched next-close returns. Charge the same costs on both legs of each comparison.
        t['marks']=a/(1+fee)
        t['spyMarks']=b/(1+fee)
        for h in HORIZONS:
            if j+h>end:
                break
            t[f'exit{h}']=dates[j+h]
            t[f'net{h}']=a[h]*fee_ratio-1
            t[f'spy{h}']=b[h]*fee_ratio-1
            # Sensitivity only: paid the prior reference instead of the lower next close.
            if t['closeProxy']:
                t[f'limit{h}']=a[h]*fee_ratio*(1+t['nextMove'])-1
    return trades


def series(trades,h,limit=False):
    key=('limit' if limit else 'net')+str(h)
    rows=[t for t in trades if key in t]
    if not rows:
        return dict(count=0)
    r=np.array([t[key] for t in rows])
    bench=np.array([t['spy'+str(h)] for t in rows])
    return dict(count=len(rows),win=float(np.mean(r>0)),beat=float(np.mean(r>bench)),mean=float(r.mean()),
                median=float(np.median(r)),worst=float(r.min()),best=float(r.max()),
                meanSPY=float(bench.mean()),difference=float((r-bench).mean()),
                lossOver5=float(np.mean(r<-.05)))


def sequential(trades,h=20,offset=0,limit=False):
    """One fully funded position, GBP 200 including entry costs. All else in cash."""
    key=('limit' if limit else 'net')+str(h)
    last=-1
    nav=np.full(len(trades),1000.)
    matched=nav.copy()
    deals=[]
    for index,t in enumerate(trades):
        i=index
        if i<offset or i<last or key not in t or i+1+h>=len(trades):
            continue
        stake=min(200.,nav[i],matched[i])
        ensure(stake>0,'No funds')
        j=i+1
        last=j+h
        gain=stake*t[key]
        passive=stake*t['spy'+str(h)]
        factor=1+t['nextMove'] if limit else 1
        nav[j:last]=nav[i]+stake*(t['marks'][:h]*factor-1)
        matched[j:last]=matched[i]+stake*(t['spyMarks'][:h]-1)
        nav[last:]=nav[i]+gain
        matched[last:]=matched[i]+passive
        deals.append(dict(signal=t['signal'],entry=t['entry'],exit=t['exit'+str(h)],listing=t['listing'],
                          stake=stake,netGBP=round(gain,4),spyGBP=round(passive,4),balance=round(nav[last],4),
                          exception=t['exception']))
    rel=np.array([t['netGBP']-t['spyGBP'] for t in deals])
    stats=metrics(nav)
    stats.update(count=len(deals),matchedSPY=round(float(matched[-1]),2),net=round(float(nav[-1]-1000),2),
                 worstTrade=min((t['netGBP'] for t in deals),default=None),
                 lossesOver10=sum(t['netGBP']<-10 for t in deals),
                 estimatedExits=sum(t['exception']=='estimated exit' for t in deals))
    if len(deals)>5:
        # Circular block bootstrap of paired GBP profit differences, six consecutive trades per block.
        rng=np.random.default_rng(212)
        starts=rng.integers(0,len(rel),size=(3000,(len(rel)+5)//6))
        idx=((starts[:,:,None]+np.arange(6))%len(rel)).reshape(3000,-1)[:,:len(rel)]
        stats['pairedMean95GBP']=np.quantile(rel[idx].mean(axis=1),[.025,.975]).tolist()
    return stats,deals,nav,matched
