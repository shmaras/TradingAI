"""Diagnostics only. No live orders, no scheduled trading and no change to existing models."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bots import signals,simulate,score,sma,save,export
from replay import OUT, COST, START, np, duckdb, load_fx,aligned,bisect_left,ensure
from study import DATA
import json


def limited(days,price,buy,sell,start):
    # Once a trade is stopped, wait for a new off/on cycle. No reinvestment above GBP 200.
    balances=[]
    peak=cash=1000.
    position=basis=0.
    trades=[]
    freeze=None
    blocked=False
    order=None
    for i in range(start,len(days)):
        if position:
            position*=price[i]/price[i-1]
        if order=='buy':
            basis=min(200.,cash)
            cash-=basis
            position=basis/(1+COST)
            opened=days[i]
        elif order:
            fill=position*(1-COST)
            trades.append(dict(opened=opened,closed=days[i],exitReason=order,net=round(fill-basis,4)))
            cash+=fill
            position=basis=0.
        order=None
        total=cash+position
        peak=max(total,peak)
        change=total-(balances[-1] if balances else 1000.)
        balances.append(total)
        if not freeze and (change<=-30 or peak-total>=100):
            freeze=days[i]
        if position:
            if freeze:
                order='risk review'
            elif position*(1-COST)-basis<=-10:
                order='loss review'
                blocked=True
            elif sell[i]:
                order='signal'
        elif not freeze:
            if sell[i]:
                blocked=False
            if buy[i] and not blocked:
                order='buy'
    return dict(**score(balances,days[start:]),closed=len(trades),freeze=freeze,
                breaches=sum(r['net']<-10 for r in trades),openAtEnd=bool(position),
                worstTrade=min((r['net'] for r in trades),default=None)),trades,balances


def main():
    study=json.loads((OUT/'study.json').read_text())
    data=duckdb.execute("""select date::date::varchar, adj_close,adj_close*(high+low+close)/(3*close),volume
        from read_parquet(?) where ticker='SPY' and date>=date '1995-01-01' and date<=?::date order by date""",
        [str(DATA/'prices.parquet'),study['last']]).fetchall()
    d,x,mid,volume=map(np.array,zip(*data))
    days=d.tolist()
    first=bisect_left(days,START)
    fx,_=aligned(days,load_fx(DATA/'DEXUSUK.csv'))
    p=x/fx
    rules=signals(x,mid,volume)
    trades=[]
    cases={}
    nav={}
    for name,(buy,sell) in rules.items():
        if name=='SPY':
            continue
        result,log,curve=limited(days,p,buy,sell,first)
        cases[name]=result
        nav[name]=curve
        trades.extend(dict(model=name,**t) for t in log)
        print(name,result['end'],result['freeze'],result['breaches'],result['worstTrade'])
    save('risk_exits.csv',trades)
    save('risk_curves.csv',(dict(date=day,**{k:round(float(v[i]),6) for k,v in nav.items()}) for i,day in enumerate(days[first:])))
    variants=[]
    for fast in [80,100,120]:
        for slow in [250,300,350]:
            m,n=sma(x,fast),sma(x,slow)
            v,log,_=simulate(days,p,m>n,m<n,COST,first)
            variants.append(dict(fast=fast,slow=slow,orders=len(log),**score(v,days[first:])))
    print('neighbours',min(r['cagr'] for r in variants),max(r['cagr'] for r in variants),
          min(r['worst'] for r in variants),max(r['worst'] for r in variants))
    save('robustness.csv',variants)
    export('risk.json',dict(models=cases,variants=variants))


if __name__=='__main__':
    main()
