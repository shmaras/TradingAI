"""Forward paper portfolios. Local files only. Never accepts broker details."""
import copy
import json
import math
import os
import re
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(os.environ['USERPROFILE']) / 'TradingAI-Research'
OUT = ROOT / 'paper'
APP = Path(__file__).resolve().parent
sys.path[:0] = [str(APP), str(ROOT/'lib')]
from engine import load_market, rebalance, screen, candidates
from feed import checksum, FILES

CAPITAL = 10000.
FEE = .001
MODELS = ('Momentum', 'Low volatility')
BENCH = 'SPY'


def encode(value):
    return json.dumps(value, allow_nan=False, separators=(',', ':'))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def initial():
    return dict(nav=CAPITAL, cash=CAPITAL, holdings={}, fees=0., peak=CAPITAL,
                drawdown=0., worst=0., change=0., total=0., trades=0)


def plan(day, now, screens):
    # Conservative cutoff before the normal US close, including early sessions.
    now = now.astimezone(timezone.utc)
    earliest = max(date.fromisoformat(day)+timedelta(days=1),
                   now.date()+timedelta(days=int(now.hour >= 14)))
    for rule in MODELS:
        names = screens[rule]
        check(len(names) <= 10 and len(set(names)) == len(names) and
              all(re.fullmatch(r'[A-Z0-9.-]{1,32}', s) for s in names), 'Invalid targets')
    return dict(signal=day, decided=now.isoformat(), earliest=earliest.isoformat(),
                targets={rule:list(screens[rule]) for rule in MODELS})


def execute(account, rule, pending, prices, i, day):
    old = account['holdings']
    if rule == BENCH:
        if old:
            return []
        book, cash, fee = {BENCH:account['nav']}, 0., 0.
    else:
        names = pending['targets'][rule]
        book, cash, _, fee = rebalance(old, account['cash'], names, FEE)
    trades = []
    for symbol in sorted(set(book) | set(old)):
        price = prices[symbol][i]
        check(price is not None and price > 0 and math.isfinite(price), 'No simulated fill price')
        delta = book.get(symbol,0.) - old.get(symbol,0.)
        if abs(delta) < 1e-9:
            continue
        trades.append(dict(day=day, rule=rule, symbol=symbol,
                           side='Buy' if delta>0 else 'Sell', amount=abs(delta),
                           adjustedClose=price, fee=0 if rule==BENCH else abs(delta)*FEE,
                           decided=pending['decided'], signal=pending['signal']))
    check(cash >= -1e-7 and math.isclose(sum(book.values())+cash+fee,account['nav']),
          'Unbalanced ledger')
    account.update(holdings=book,cash=max(0.,cash),fees=account['fees']+fee,
                   trades=account['trades']+len(trades))
    return trades


def advance(previous, day, prices, i, now, screens):
    # Historical catch-up can mark positions and settle existing commitments.
    # Only a fresh, latest close can create a new decision.
    state = copy.deepcopy(previous) if previous else dict(
        inception=day, accounts={r:initial() for r in (*MODELS,BENCH)},
        pending=None, sinceReview=21, lastFill=None)
    if previous:
        check(day > previous['day'], 'Clock regression')
        state['sinceReview'] += 1
    state.update(day=day, processed=now.isoformat(), fills=[])
    pending = state['pending']
    settle = pending is not None and day >= pending['earliest']
    for rule, account in state['accounts'].items():
        before = account['nav']
        for symbol in account['holdings']:
            check(i>0, 'Missing session')
            a,b = prices[symbol][i-1:i+1]
            check(a and b and a>0 and b>0 and math.isfinite(a+b), 'Unpriced holding')
            account['holdings'][symbol] *= b/a
        account['nav'] = account['cash']+sum(account['holdings'].values())
        if settle:
            state['fills'].extend(execute(account, rule, pending, prices, i, day))
        nav = account['cash']+sum(account['holdings'].values())
        peak = max(nav, account['peak'])
        account.update(nav=nav, peak=peak, change=nav/before-1, total=nav/CAPITAL-1,
                       drawdown=nav/peak-1, worst=min(account['worst'],nav/peak-1))
    if settle:
        state.update(pending=None,lastFill=day)
    if state['pending'] is None and state['sinceReview'] >= 21 and screens is not None:
        state.update(pending=plan(day, now, screens), sinceReview=0)
    return state


def update(db, dates, prices, screens, now, hashes):
    db.execute('CREATE TABLE IF NOT EXISTS ledger(day TEXT PRIMARY KEY, payload TEXT NOT NULL)')
    db.execute('BEGIN IMMEDIATE')
    try:
        row = db.execute('SELECT payload FROM ledger ORDER BY day DESC LIMIT 1').fetchone()
        state = json.loads(row[0]) if row else None
        start = dates.index(state['day'])+1 if state else len(dates)-1
        for i in range(start,len(dates)):
            latest = i==len(dates)-1
            state = advance(state,dates[i],prices,i,now,screens if latest else None)
            state['hashes'] = hashes
            db.execute('INSERT INTO ledger VALUES(?,?)',(dates[i],encode(state)))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return state


def save(name, content):
    path = OUT/name
    tmp = OUT/(name+'.tmp')
    tmp.write_text(content,encoding='utf-8')
    tmp.replace(path)


def verify_source(summary, health, now):
    check(health['ok'] and health['asof']==summary['asof'] and health['utc']==summary['generated'],
          'Research incomplete')
    age = now - datetime.fromisoformat(summary['generated'])
    check(timedelta() <= age <= timedelta(hours=36),'Refresh research first')
    latest = date.fromisoformat(summary['asof'])
    check(latest < now.date() or (latest==now.date() and now.hour>=22),'Incomplete session')


def run():
    now = datetime.now(timezone.utc)
    summary = json.loads((ROOT/'summary.json').read_text())
    verify_source(summary,json.loads((ROOT/'health.json').read_text()),now)
    hashes = {name:checksum(ROOT/name) for name in FILES}
    check(hashes==summary['hashes'], 'Research inputs changed')
    dates, prices, members = load_market(ROOT,now.date())
    check(dates[-1]==summary['asof'], 'Calendar mismatch')
    rows = screen(prices,members[-1],len(dates)-1)
    screens = {rule:candidates(rows,rule) for rule in MODELS}
    check(screens==summary['screens'], 'Target mismatch')
    check(hashes=={name:checksum(ROOT/name) for name in FILES}, 'Concurrent refresh')
    db = sqlite3.connect(OUT/'ledger.sqlite')
    try:
        state = update(db,dates,prices,screens,datetime.now(timezone.utc),hashes)
        series, trades = [], []
        for payload, in db.execute('SELECT payload FROM ledger ORDER BY day'):
            item = json.loads(payload)
            series.append([item['day']]+[item['accounts'][name]['nav'] for name in (*MODELS,BENCH)])
            trades.extend(item['fills'])
    finally:
        db.close()
    packet = encode(dict(state=state,history=series,fills=trades[-100:],initial=CAPITAL))
    html = (APP/'Paper.html').read_text(encoding='utf-8').replace('__PACKET__',packet.replace('<','\\u003c'))
    save('Paper.html',html)
    save('report.json',encode(state))
    save('health.json',encode(dict(ok=True,checked=now.isoformat(),day=state['day'])))
    print(state['day'],len(series),'sessions',len(trades),'hypothetical fills')


if __name__ == '__main__':
    OUT.mkdir(exist_ok=True)
    try:
        run()
    except Exception as exc:
        save('health.json', encode(dict(ok=False,checked=datetime.now(timezone.utc).isoformat(),
                                        error=type(exc).__name__)))
        raise
