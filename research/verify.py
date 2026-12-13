"""Independent post-run checks on persisted daily NAVs and target ledgers."""
import json
import math
import os
import sys
from itertools import accumulate
from pathlib import Path

root = Path(os.environ['USERPROFILE'])/'TradingAI-Research'
sys.path.insert(0,str(root/'lib'))
import duckdb

report = json.loads((root/'experiment.json').read_text())
summary, daily = report['summary'], report['audit']
assert summary == json.loads((root/'summary.json').read_text())
dates = daily['dates']
assert dates[-1] == summary['asof']
with duckdb.connect() as db:
    spy = db.execute("""SELECT date::date::varchar, adj_close FROM read_parquet(?)
        WHERE ticker='SPY' AND date>=DATE '2021-01-04' ORDER BY date""",
        [str(root/'prices.parquet')]).fetchall()
    assert [x[0] for x in spy] == dates
    assert all(math.isclose(v, px/spy[0][1]) for (_,px),v in zip(spy,daily['rules']['SPY']['curve'],strict=True))
    # Recreate the latest screen in SQL, independently of the Python ranker.
    results = db.execute("""
        WITH observations AS (
          SELECT p.ticker, p.date, p.adj_close AS x,
            row_number() OVER (PARTITION BY p.ticker ORDER BY p.date DESC) AS n
          FROM read_parquet(?) p JOIN read_parquet(?) m ON p.ticker=m.ticker
          WHERE m.start <= ?::date AND (m.end IS NULL OR m.end > ?::date)
            AND p.date>=?::date AND p.date<=?::date AND source!='carried-patch'
            AND p.ticker NOT IN (SELECT ticker FROM read_csv_auto(?, all_varchar=true))
        ), changes AS (
          SELECT *, x/lag(x) OVER(PARTITION BY ticker ORDER BY date)-1 AS ret FROM observations
        )
        SELECT ticker, max(x) FILTER(n=1)/max(x) FILTER(n=127)-1 AS momentum,
               stddev_samp(ret) FILTER(n<=63) AS risk
        FROM changes GROUP BY ticker HAVING count(*)=200 AND max(x) FILTER(n=1)>avg(x)
        """,[str(root/'prices.parquet'),str(root/'membership_intervals.parquet'),dates[-1],dates[-1],
              dates[-200],dates[-1],str(root/'recycled_tickers.csv')]).fetchall()
    assert [s for s,r,v in sorted(results,key=lambda rec:-rec[1]) if r>0][:10]==summary['screens']['Momentum']
    assert [s for s,r,v in sorted(results,key=lambda rec:rec[2])][:10]==summary['screens']['Low volatility']
    assert math.isclose(len(results)/summary['covered'],summary['breadth'])
for name, data in daily['rules'].items():
    nav=data['curve']
    assert len(nav)==len(dates) and all(x>0 and math.isfinite(x) for x in nav)
    assert all(b<=a+1e-9 for a,b in zip(nav,data['stressed'],strict=True))
    result=summary['results'][name]['full']
    assert math.isclose(min(v/h-1 for v,h in zip(nav,accumulate(nav,max))),result['drawdown'])
    assert math.isclose(math.prod(b/a for a,b in zip(nav,nav[1:]))-1,result['total'])
    assert math.isclose((1+result['cagr'])**((len(nav)-1)/252),nav[-1]/nav[0])
    for r in data['rebalances']:
        assert dates[dates.index(r['signal'])+1]==r['fill']
        assert len(set(r['names']))==len(r['names'])<=10
        assert math.isclose(r['fees'],r['traded']*.001)
print('PASS both SQL rankings, market breadth, SPY prices, NAV returns, drawdowns, timing and fees')
