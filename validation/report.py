import csv,json,os
from pathlib import Path
from datetime import datetime
from html import escape
OUT=Path(os.environ['USERPROFILE'])/'TradingAI-Research'/'validation'


def read(name):
    return json.loads((OUT/name).read_text())


def build():
    study,bots,risk=(read(n+'.json') for n in ['study','bots','risk'])
    with (OUT/'bot_curves.csv').open() as f:
        daily=list(csv.DictReader(f))
    # Render weekly samples, keep daily data for all statistics.
    sample=daily[::5]
    if sample[-1]!=daily[-1]:
        sample.append(daily[-1])
    charts={k:[round(float(r[k]),2) for r in sample] for k in bots['results']}
    data=dict(study=study,bots=bots,risk=risk,dates=[r['date'] for r in sample],charts=charts)
    text=Path(__file__).with_name('report.html').read_text(encoding='utf-8')
    html=text.replace('__DATA__',json.dumps(data,allow_nan=False).replace('<',r'\u003c'))
    (OUT/'Benchmark.html').write_text(html,encoding='utf-8')
    with (OUT/'comparison.csv').open('w',newline='') as f:
        keys=['model','cagr','worst','vol','sharpe','early','recent','exposure','trades','stress','firstDrawdown100']
        writer=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore')
        writer.writeheader()
        for name,row in bots['results'].items():
            writer.writerow(dict(model=name,**row))


if __name__=='__main__':
    build()
