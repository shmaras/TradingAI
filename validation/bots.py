"""Independent implementations of published signals. No third-party bot runtime."""
from pathlib import Path
import sys, csv, json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replay import np, duckdb, START, COST, OUT, aligned, load_fx, ensure, bisect_left
from study import DATA, score, save, export

SOURCES={
'LEAN EMA':'https://github.com/QuantConnect/Lean/blob/master/Algorithm.Python/MovingAverageCrossAlgorithm.py',
'Zipline SMA':'https://github.com/quantopian/zipline/blob/master/zipline/examples/dual_moving_average.py',
'Backtrader SMA':'https://www.backtrader.com/docu/quickstart/quickstart/',
'RSI reversal':'https://github.com/joey0629/trading-toolkits/blob/main/8_example_backtesting_daily_rsi_spy.py',
'Freqtrade daily':'https://github.com/freqtrade/freqtrade/blob/develop/freqtrade/templates/sample_strategy.py'
}


def smooth(x,n,alpha=None):
    start=np.flatnonzero(np.isfinite(x))[0]
    a=2/(n+1) if alpha is None else alpha
    v=np.full(len(x),np.nan)
    k=start+n-1
    v[k]=x[start:k+1].mean()
    for j in range(k+1,len(x)):
        v[j]=v[j-1]+a*(x[j]-v[j-1])
    return v


def sma(x,n):
    result=np.full(len(x),np.nan)
    result[n-1:]=np.convolve(x,np.ones(n)/n,'valid')
    return result


def signals(x,typical,volume):
    diff=np.diff(x,prepend=np.nan)
    gain=smooth(np.maximum(diff,0),14,1/14)
    loss=smooth(np.maximum(-diff,0),14,1/14)
    with np.errstate(invalid='ignore'):
        rsi=100*gain/(gain+loss)
    prior=np.r_[np.nan,rsi[:-1]]
    fast,slow=smooth(x,15),smooth(x,30)
    a,b=sma(x,100),sma(x,300)
    ma=sma(x,15)
    y=smooth(x,9)
    z=smooth(y,9)
    tema=3*(y-z)+smooth(z,9)
    move=np.diff(tema,prepend=np.nan)
    mid=sma(typical,20)
    return {
        'SPY':(np.ones(len(x),bool),np.zeros(len(x),bool)),
        'LEAN EMA':(fast>slow*1.00015,fast<slow),
        'Zipline SMA':(a>b,a<b),
        'Backtrader SMA':(x>ma,x<ma),
        'RSI reversal':((prior>30)&(rsi<30),(prior<70)&(rsi>70)),
        'Freqtrade daily':((prior<=30)&(rsi>30)&(tema<=mid)&(move>0)&(volume>0),
                           (prior<=70)&(rsi>70)&(tema>mid)&(move<0)&(volume>0))
    }


def simulate(dates,price,buy,sell,fee,start):
    nav=1000.
    held=False
    log=[]
    values=[]
    exposure=0
    for i in range(start,len(price)):
        if held:
            nav*=price[i]/price[i-1]
            exposure+=1
        if i>start:
            if held and sell[i-1]:
                amount=nav
                nav*=1-fee
                held=False
            elif not held and buy[i-1]:
                nav/=1+fee
                amount=nav
                held=True
            else:
                values.append(nav)
                continue
            log.append(dict(signal=dates[i-1],fill=dates[i],side='buy' if held else 'sell',
                            notionalGBP=round(amount,4),costGBP=round(amount*fee,4)))
        values.append(nav)
    return np.array(values),log,exposure/(len(values)-1)


def main():
    study=json.loads((OUT/'study.json').read_text())
    data=duckdb.execute("""select date::date::varchar, adj_close, adj_close*(high+low+close)/(3*close), volume
       from read_parquet(?) where ticker='SPY' and date>=date '1995-01-01' and date<=?::date order by date""",
       [str(DATA/'prices.parquet'),study['last']]).fetchall()
    dates,x,typical,volume=map(np.asarray,zip(*data))
    days=dates.tolist()
    ensure(np.isfinite(typical).all() and np.isfinite(x).all(),'Missing OHLC')
    fx,_=aligned(days,load_fx(DATA/'DEXUSUK.csv'))
    start=bisect_left(days,START)
    common=days[start:]
    ensure(len(common)==study['days'],'Dates differ')
    table={}
    curves={}
    log=[]
    for name,(buy,sell) in signals(x,typical,volume).items():
        values,events,exposure=simulate(days,x/fx,buy,sell,COST,start)
        alt=simulate(days,x/fx,buy,sell,.005,start)[0]
        curves[name]=values
        log.extend(dict(model=name,**e) for e in events)
        table[name]=dict(exposure=exposure,trades=len(events),stress=score(alt,common)['cagr'])
    with (OUT/'curves.csv').open() as file:
        rows=list(csv.DictReader(file))
    ensure([r['date'] for r in rows]==common,'Calendar mismatch')
    for name in ['Momentum','Low volatility']:
        curves[name]=np.array([float(r[name]) for r in rows])
        table[name]=dict(trades=None,exposure=None,stress=study['models'][name]['stress'])
    annual=[]
    for key,nav in curves.items():
        stats=score(nav,common)
        returns=np.diff(nav)/nav[:-1]
        stats.update(sharpe=float(returns.mean()/returns.std(ddof=1)*np.sqrt(252)) if returns.std()>0 else None)
        split=bisect_left(common,'2021-01-01')
        stats['early']=score(nav[:split],common[:split])['cagr']
        stats['recent']=score(nav[split-1:],common[split-1:])['cagr']
        for year in sorted(set(d[:4] for d in common)):
            i=max(0,bisect_left(common,year)-1)
            j=bisect_left(common,str(int(year)+1))-1
            annual.append(dict(model=key,year=year,growth=nav[j]/nav[i]-1))
        table[key].update(stats)
        print(key,round(100*stats['cagr'],2),round(100*stats['worst'],2),round(100*stats['recent'],2),table[key]['trades'])
    save('bot_trades.csv',log)
    save('annual.csv',annual)
    save('bot_curves.csv',(dict(date=d,**{key:round(float(v[i]),8) for key,v in curves.items()}) for i,d in enumerate(common)))
    export('bots.json',dict(sources=SOURCES,results=table))


if __name__=='__main__':
    main()
