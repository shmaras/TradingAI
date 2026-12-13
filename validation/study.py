"""Frozen retrospective study. Run from the project with the private research runtime."""
from pathlib import Path
import sys, csv, json, shutil, os
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replay import (OUT, ROOT, HERE, START, COST, RULES, HORIZONS, bisect_left, checksum, np, load,
                    books, rankings, metrics, validate_ranks, ensure)
from pilot import journal, series, sequential

DATA=OUT/'inputs'
def freeze():
    DATA.mkdir(parents=True,exist_ok=True)
    for name in ['summary.json','experiment.json','membership_intervals.parquet','prices.parquet','recycled_tickers.csv','DEXUSUK.csv']:
        if not (DATA/name).exists():
            shutil.copyfile(ROOT/name,DATA/name)
    manifests=json.loads((DATA/'summary.json').read_text())['hashes']
    for name,sha in manifests.items():
        ensure('sha256:'+checksum(DATA/name)==sha,'Frozen file mismatch')
    manifests['DEXUSUK.csv']='sha256:'+checksum(DATA/'DEXUSUK.csv')
    ensure(manifests['DEXUSUK.csv']=='sha256:29b69e28aa675b84835bfa7e7d591522a3bc7ec6a502d831e757940480acd5cf',
           'FX file differs from the frozen research snapshot')
    return manifests


def save(name,rows):
    rows=list(rows)
    keys=dict.fromkeys(key for row in rows for key in row)
    with (OUT/name).open('w',newline='',encoding='utf-8') as fp:
        w=csv.DictWriter(fp,keys)
        w.writeheader()
        w.writerows(rows)


def export(name,data):
    (OUT/name).write_text(json.dumps(data,default=lambda v:v.item(),indent=2,allow_nan=False),encoding='utf-8')


def score(nav,dates):
    data=metrics(nav)
    nav=np.array(nav)
    monthly=nav[20:]/nav[:-20]-1
    if len(monthly):
        data.update(loss20=float((monthly<0).mean()),p05=float(np.percentile(monthly,5)),
                    p50=float(np.median(monthly)),p95=float(np.percentile(monthly,95)))
    for label,mask in [('firstDaily30',np.diff(nav,prepend=nav[0])<=-30),('firstDrawdown100',nav<=np.maximum.accumulate(nav)-100)]:
        hits=np.flatnonzero(mask)
        data[label]=dates[int(hits[0])] if len(hits) else None
    return data


def main():
    hashes=freeze()
    dates,names,px,active,fx,carried=load(DATA)
    ranks=rankings(names,px,active)
    checked=validate_ranks(names,px,active,ranks)
    start=bisect_left(dates,START)
    days=dates[start:len(fx)]
    # Check *every* daily USD paper NAV against the saved production experiment.
    ref=json.loads((DATA/'experiment.json').read_text())['audit']
    usd,_=books(dates,names,px,active,np.ones(len(px)),ranks,ref['dates'][0],.001,.05)
    for rule in [*RULES,'SPY']:
        ensure(np.allclose(np.array(usd[rule]['nav'])/1000,ref['rules'][rule]['curve'],atol=1e-9,rtol=1e-9),rule+' USD mismatch')
    out=dict(first=days[0],last=days[-1],days=len(days),uniqueMembers=int(active[start:len(fx)].any(0).sum()),
             crosschecks=checked,usdDates=len(ref['dates']),fxCarried=carried,hashes=hashes)
    models,logs=books(dates,names,px,active,fx,ranks,START,COST,.05)
    save('rebalances.csv',(dict(zip(('model','signal','fill','listing','type','valueGBP','costGBP'),x)) for x in logs))
    navs={rule:val.pop('nav') for rule,val in models.items()}
    out['models']={rule:dict(**score(nav,days),**models[rule]) for rule,nav in navs.items()}
    out['sensitivity']={}
    out['signals']={}
    for label,fee,haircut in [('base',COST,.05),('flatExit',COST,0),('fxOnly',.0015,0),('free',0.,0),('stress',.005,.10)]:
        t=journal(dates,names,px,active,fx,ranks,start,fee,haircut)
        if label!='base':
            alternative,_=books(dates,names,px,active,fx,ranks,START,fee,haircut)
            for rule in RULES:
                out['models'][rule][label]=metrics(alternative[rule]['nav'])['cagr']
        stats,deals,nav,passive=sequential(t)
        out['sensitivity'][label]=stats
        if label!='base':
            continue
        out['candidateDays']=sum(bool(row['listing']) for row in t)
        out['missingEntry']=sum(row['state']=='no next mark' for row in t)
        out['signals']={h:series(t,h) for h in HORIZONS}
        out['limitSignals']={h:series(t,h,True) for h in HORIZONS}
        out['holdingPeriods']={h:sequential(t,h)[0] for h in HORIZONS}
        out['limitScenario']=sequential(t,limit=True)[0]
        out['pilot']=score(nav,days)
        out['periods']={}
        for yr,cut in [('1996','2006'),('2006','2016'),('2016','2021'),('2021','2027')]:
            period=t[bisect_left(days,yr):bisect_left(days,cut)]
            # Never let a trade exit beyond its reporting interval.
            out['periods'][yr]=sequential(period)[0]
        navs['Pilot']=nav
        navs['Matched SPY']=passive
        save('decisions.csv',({k:v for k,v in r.items() if k not in ('marks','spyMarks')} for r in t))
        save('single_position.csv',deals)
    literal=rankings(names,px,active,literal=True)
    out['literalDiagnostic']=sequential(journal(dates,names,px,active,fx,literal,start))[0]
    save('curves.csv',(dict(date=d,**{key:round(float(v[i]),8) for key,v in navs.items()}) for i,d in enumerate(days)))
    export('study.json',out)
    print('Validated',out['days'],'sessions,',out['uniqueMembers'],'index listings through',days[-1])
    print('Model CAGR, drawdown, flat exit CAGR')
    for key,r in out['models'].items():
        print(key,*(round(r.get(v,0)*100,2) for v in ['cagr','worst','flatExit']))
    for key,r in {**out['sensitivity'],**out['periods'],'literal':out['literalDiagnostic']}.items():
        print(key,r['count'],r['end'],r['matchedSPY'],r['estimatedExits'])


if __name__=='__main__':
    main()
