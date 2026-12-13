"""Build a broker-independent market screen and historical experiments."""
import sys
import os
import json
from datetime import datetime, timezone
from pathlib import Path
from bisect import bisect_left

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from feed import ROOT, FILES, download, checksum
sys.path.insert(0,str(ROOT/'lib'))
from engine import START, REVIEW, COST, candidates, load_market, screen, simulate, stats

RULES = ['Momentum','Low volatility']


def output(name, text):
    path = ROOT/name
    tmp = path.with_suffix('.tmp')
    tmp.write_text(text, encoding='utf-8')
    tmp.replace(path)


def encode(value):
    return json.dumps(value, allow_nan=False, separators=(',',':'))


def analyse(dates, prices, members):
    first = bisect_left(dates, START)
    period = dates[first:]
    recent = bisect_left(period, REVIEW)
    latest = screen(prices, members[-1], len(dates)-1)
    if len(latest) < 450:
        raise ValueError('Too few complete histories')
    report = dict(asof=dates[-1], start=START, review=REVIEW, universe=len(members[-1]),
                  covered=len(latest), breadth=sum(r['trend']>0 for r in latest)/len(latest),
                  excluded=sorted(members[-1]-{r['symbol'] for r in latest}),
                  screens={r:candidates(latest,r) for r in RULES},
                  sessions=len(period), fee=COST, results={})
    audit, screens = {}, {}
    # Retain the full daily curves and hypothetical targets for reproducibility.
    for rule in RULES+['SPY']:
        if rule=='SPY':
            curve = [p/prices['SPY'][first] for p in prices['SPY'][first:]]
            stressed, log, exits = curve, [], []
        else:
            curve, log, exits = simulate(dates,prices,members,rule,screens=screens)
            stressed, _, _ = simulate(dates,prices,members,rule,cost=.003,loss=1.,screens=screens)
        report['results'][rule] = dict(full=stats(curve,period,0), recent=stats(curve,period,recent),
            stress=stressed[-1]-1, estimatedExits=len(exits), rebalances=len(log))
        audit[rule] = dict(curve=curve, stressed=stressed, rebalances=log,estimatedExits=exits)
    return report, latest, dict(dates=period,rules=audit)


def main():
    now = datetime.now(timezone.utc)
    if sys.argv[1:] == ['--offline']:
        hashes = {name:checksum(ROOT/name) for name in FILES}
        if hashes != json.loads((ROOT/'summary.json').read_text())['hashes']:
            raise ValueError('Offline data changed')
    elif not sys.argv[1:]:
        hashes = download()
    else:
        raise ValueError('Unknown option')
    report, rows, audit = analyse(*load_market(ROOT, now.date()))
    if (ROOT/'summary.json').exists() and json.loads((ROOT/'summary.json').read_text())['asof'] > report['asof']:
        raise ValueError('Data went backwards')
    report.update(hashes=hashes, generated=now.isoformat())
    chart = {key:values['curve'] for key,values in audit['rules'].items()}
    data = encode(dict(summary=report, rows=rows, dates=audit['dates'], chart=chart))
    html = (HERE/'Research.html').read_text(encoding='utf-8').replace('__RESEARCH__',data.replace('<','\\u003c'))
    output('experiment.json',encode(dict(summary=report,rows=rows,audit=audit)))
    output('Research.html',html)
    output('summary.json',encode(report))
    output('health.json',encode(dict(ok=True,utc=now.isoformat(),asof=report['asof'])))
    print(report['asof'],report['covered'],'covered',report['excluded'],'excluded')
    for rule, res in report['results'].items():
        print(rule, 'total %.2f%% | CAGR %.2f%% | DD %.2f%% | recent %.2f%% | stress %.2f%%' %
              tuple(x*100 for x in (res['full']['total'],res['full']['cagr'],res['full']['drawdown'],
                  res['recent']['total'],res['stress'])))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        output('health.json',encode(dict(ok=False,utc=datetime.now(timezone.utc).isoformat(),
                                         error=type(exc).__name__)))
        raise
