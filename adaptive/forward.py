import sys,urllib.request,io,re,xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from model import *
sys.path.insert(0,str(ROOT/'lib'))
import duckdb

def fetch(url):
    with urllib.request.urlopen(url,timeout=25) as response:
        b=response.read(15000001)
        if len(b)>15000000:raise ValueError('oversize')
        return b.decode('utf-8-sig')

def catchup(s,dates,prices,fx,targets,go):
    history=[]
    if s.get('day'):
        dates=dates[dates.index(s['day']):]
    else:
        dates=dates[-2:]
    for prior,current in zip(dates,dates[1:]):
        symbols=set(s['book'])|set(s['queue'] or {})
        returns={}
        for k in symbols:
            a,b=prices[k,prior],prices[k,current]
            if not all(math.isfinite(v) and v>0 for v in (a,b)):raise ValueError('Invalid price')
            returns[k]=b/a*fx(prior)/fx(current)
        latest=current==dates[-1]
        step(s,returns,symbols,targets if latest else {},go if latest else True,current)
        if not latest:
            # Never invent intermediate decisions from today's research.
            s['queue']=None
            s['age']=21
        history.append(dict(day=current,orders=s['orders'],nav=s['nav'],halt=s['halt']))
    return history


def run():
    now=datetime.now(timezone.utc)
    report=json.loads((ROOT/'experiment.json').read_text())
    summary=report['summary']
    health=json.loads((ROOT/'health.json').read_text())
    day=summary['asof']
    if not health['ok'] or health['asof']!=day or health['utc']!=summary['generated'] or not timedelta()<=now-datetime.fromisoformat(summary['generated'])<timedelta(hours=36):raise ValueError('Research stale')
    path=OUT/'forward.json'
    old=json.loads(path.read_text())
    if old and old['day']==day:
        print('Already recorded',day);return
    annual=fetch('https://raw.githubusercontent.com/JANalytics/us-stock-universe/main/us_listed_companies.csv')
    facts={r['Ticker']:r for r in csv.DictReader(io.StringIO(annual))}
    events=fetch('https://earnings.beavern.com/ics/sp500.ics')
    stamp=datetime.strptime(re.search(r'DTSTAMP:(\d{8}T\d{6}Z)',events)[1],'%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc)
    if not timedelta()<=now-stamp<timedelta(days=4) or len(facts)<1000:raise ValueError('Coverage failure')
    avoid={}
    for event in events.split('BEGIN:VEVENT')[1:]:
        name=re.search(r'SUMMARY:([A-Z.-]+) ',event)
        dt=re.search(r'DTSTART;VALUE=DATE:(\d{8})',event)
        if name and dt:
            when=datetime.strptime(dt[1],'%Y%m%d').date()
            if -1<=(when-now.date()).days<=7:avoid[name[1]]=str(when)
    rates={}
    for node in ET.fromstring(fetch('https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml')).iter():
        if 'time' in node.attrib:
            q={r.get('currency'):float(r.get('rate')) for r in node}
            rates[node.get('time')]=q['USD']/q['GBP']
    def fx(d):
        ref=max(k for k in rates if k<=d)
        if (date.fromisoformat(d)-date.fromisoformat(ref)).days>5:raise ValueError('FX stale')
        return rates[ref]
    spy=duckdb.execute("""select date::date::varchar,adj_close from read_parquet(?) where ticker='SPY'
             and date<=?::date order by date desc limit 300""",[str(ROOT/'prices.parquet'),day]).fetchall()
    dates=[d for d,_ in reversed(spy)]
    if len(set(dates))!=300 or dates[-1]!=day or old['day'] not in dates[-31:]:raise ValueError('Session gap, review required')
    cutoff=datetime.fromisoformat(dates[dates.index(old['day'])+1]+'T14:00:00+00:00')
    if datetime.fromisoformat(old['utc'])>=cutoff and old['queue'] is not None:
        raise ValueError('Late decision: manual review')
    go=trend([p for _,p in reversed(spy)],summary['breadth'])
    s=old or initial()
    positions=set(s['book'])|set(s['queue'] or {})
    prices={}
    if positions:
        rows=duckdb.execute("""select ticker,date::date::varchar,adj_close from read_parquet(?)
          where ticker in (select unnest(?)) and date between ?::date and ?::date and source!='carried-patch'""",
          [str(ROOT/'prices.parquet'),sorted(positions),old['day'],day]).fetchall()
        prices={(k,d):p for k,d,p in rows}
        if len(prices)!=len(rows):raise ValueError('Duplicate prices')
    picks={}
    audit={}
    for row in report['rows']:
        k=row['symbol']
        if k not in summary['screens']['Momentum'] or k in BLOCK:continue
        try:
            f=facts[k]
            profit,flow,debt,growth=[float(f[x]) for x in ('Net Income ($M)','Operating Cash Flow ($M)','Debt / Equity','Revenue Growth 1Y %')]
            fresh=0<=(now.date()-date.fromisoformat(f['Latest Annual Report'])).days<=450
            ok=fresh and profit>0 and flow>0 and 0<=debt<=2 and growth>0 and k not in avoid
            audit[k]=dict(eligible=ok,filed=f['Latest Annual Report'],profitM=profit,operatingCashM=flow,debtEquity=debt,growth=growth,event=avoid.get(k))
            if ok:picks[k]=round(size(row['vol']),2)
        except (KeyError,ValueError):audit[k]=dict(eligible=False,reason='Incomplete fundamentals')
    if not any('filed' in r for r in audit.values()):raise ValueError('No usable fundamentals')
    s['processed']=catchup(s,dates,prices,fx,picks,go)
    if s['queue'] is None and set(s['book'])&avoid.keys():
        s['queue']={k:0 for k in s['book'] if k not in avoid}
    s.update(utc=now.isoformat(),trendOn=go,breadth=summary['breadth'],audit=audit,fx=fx(day),calendar=stamp.isoformat())
    text=json.dumps(s,indent=2,allow_nan=False)
    (OUT/(day+'.json')).write_text(text)
    temp=OUT/'forward.tmp'
    temp.write_text(text)
    temp.replace(path)
    print(day,go,s['nav'],s['queue'],len(audit))

if __name__=='__main__':
    status={'ok':False}
    try:
        run()
        status.update(ok=True,day=json.loads((OUT/'forward.json').read_text())['day'])
    finally:
        status['checked']=datetime.now(timezone.utc).isoformat()
        (OUT/'health.tmp').write_text(json.dumps(status))
        (OUT/'health.tmp').replace(OUT/'health.json')
