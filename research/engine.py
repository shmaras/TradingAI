"""USD close-to-close research. All numbers are fractions unless labelled."""
from bisect import bisect_left
from math import isfinite, sqrt
from statistics import stdev, fmean

START = "2021-01-04"
REVIEW = "2025-01-02"
NAMES = 10
COST = 0.001


def screen(prices, members, i):
    if i < 199:
        raise ValueError("Warm-up")
    rows = []
    for symbol in sorted(members):
        history = prices[symbol][i-199:i+1]
        if len(history) != 200 or None in history:
            continue
        now = history[-1]
        ma = fmean(history)
        ret = [b/a - 1 for a, b in zip(history[-64:-1], history[-63:])]
        mean = sum(ret)/63
        vol = sqrt(252*sum((x-mean)**2 for x in ret)/62)
        rows.append(dict(symbol=symbol, close=now, m21=now/history[-22]-1,
                         m126=now/history[-127]-1, trend=now/ma-1,
                         fast=now/fmean(history[-50:])-1, vol=vol))
    return sorted(rows, key=lambda r: -r['m126'])


def candidates(rows, rule):
    if rule == 'Momentum':
        eligible = [r for r in rows if r['trend'] > 0 and r['m126'] > 0]
    elif rule == 'Low volatility':
        eligible = sorted([r for r in rows if r['trend'] > 0], key=lambda r: r['vol'])
    else:
        raise ValueError(rule)
    return [r['symbol'] for r in eligible[:NAMES]]


def mark(book, prices, members, dates, i, loss, exits):
    cash = 0
    for key in list(book):
        j = i-1
        while j >= 0 and prices[key][j] is None:
            j -= 1
        q = prices[key][i]
        if j < 0 or i-j > 5:
            raise ValueError(f"Unpriced holding {key} on {dates[i]}")
        if q is not None:
            book[key] *= q/prices[key][j]
        elif key not in members[i]:
            # Liquidation proxy only after removal becomes observable.
            exits.append(dict(symbol=key, last=dates[j], removed=dates[i], value=book[key]))
            cash += book.pop(key)*(1-loss)
    return cash


def rebalance(book, cash, names, fee):
    # Solve for post-cost equity. Unfilled sleeves remain cash.
    equity = cash + sum(book.values())
    after = equity
    for _ in range(10):
        desired = {s: after/NAMES for s in names}
        traded = sum(abs(desired.get(s, 0)-book.get(s, 0)) for s in sorted(book.keys() | desired.keys()))
        after = equity - traded*fee
    return desired, after-sum(desired.values()), traded, traded*fee


def stats(curve, dates, start):
    base = curve[max(0, start-1)]
    path = curve[max(0, start-1):]
    peak = base
    worst = 0
    for nav in path:
        peak = max(peak, nav)
        worst = min(worst, nav/peak-1)
    changes = [b/a-1 for a,b in zip(path,path[1:])]
    return dict(total=path[-1]/base-1, cagr=(path[-1]/base)**(252/len(changes))-1,
                drawdown=worst, vol=stdev(changes)*sqrt(252), start=dates[start])


def simulate(dates, prices, members, rule, cost=COST, loss=.05, screens=None):
    """Signal after close t, rebalance after pricing the existing book at t+1."""
    start = bisect_left(dates, START)
    book, cash, pending, log, curve = {}, 1., None, [], []
    exits = []
    if screens is None:
        screens = {}
    for i in range(start, len(dates)):
        cash += mark(book, prices, members, dates, i, loss, exits)
        if pending is not None:
            for key in set(book) | set(pending):
                if prices[key][i] is None:
                    raise ValueError(f"Missing fill {key} {dates[i]}")
            book, cash, traded, fees = rebalance(book, cash, pending, cost)
            log.append(dict(signal=dates[i-1], fill=dates[i], names=pending,
                            traded=traded, fees=fees))
            pending = None
        curve.append(sum(book.values())+cash)
        if (i-start) % 21 == 0:
            if i not in screens:
                screens[i] = screen(prices, members[i], i)
            pending = candidates(screens[i], rule)
    return curve, log, exits


def validate_calendar(dates, today):
    from datetime import date
    parsed = [date.fromisoformat(d) for d in dates]
    if not parsed or parsed[-1] > today or (today-parsed[-1]).days > 5:
        raise ValueError("Stale or future market data")
    if any(d.weekday() > 4 for d in parsed) or any(not 0 < (b-a).days <= 5 for a,b in zip(parsed,parsed[1:])):
        raise ValueError("Invalid calendar")
    if START not in dates or bisect_left(dates, START) < 200 or dates[-1] <= REVIEW:
        raise ValueError("Incomplete history")


def load_market(root, today):
    import csv
    import duckdb
    with (root/'recycled_tickers.csv').open(encoding='utf-8-sig') as f:
        recycled = {r['ticker'] for r in csv.DictReader(f)}
    with duckdb.connect(config={'threads':2,'memory_limit':'512MB',
                                'autoinstall_known_extensions':False,
                                'autoload_known_extensions':False}) as db:
        db.execute("""CREATE TEMP TABLE px AS
            SELECT date::DATE::VARCHAR AS d, ticker, adj_close::DOUBLE AS adj, source
            FROM read_parquet(?) WHERE date >= DATE '2020-01-01'""", [str(root/'prices.parquet')])
        dates = [x[0] for x in db.execute("SELECT d FROM px WHERE ticker='SPY' ORDER BY d").fetchall()]
        validate_calendar(dates, today)
        members = [set() for d in dates]
        import re
        for symbol, begin, end in db.execute('''SELECT ticker, start::DATE::VARCHAR, "end"::DATE::VARCHAR
            FROM read_parquet(?)''', [str(root/'membership_intervals.parquet')]).fetchall():
            if symbol in recycled:
                continue
            if not re.fullmatch(r'[A-Za-z0-9.-]{1,32}', symbol):
                raise ValueError("Invalid symbol")
            for i in range(bisect_left(dates, begin), bisect_left(dates, end) if end else len(dates)):
                members[i].add(symbol)
        if not all(475 <= len(m) <= 525 for m in members):
            raise ValueError("Membership coverage")
        universe = set.union(*members) | {'SPY'}
        prices = {s:[None]*len(dates) for s in universe}
        ids = {d:i for i,d in enumerate(dates)}
        data = db.execute("SELECT d,ticker,adj FROM px WHERE source <> 'carried-patch'")
        while batch := data.fetchmany(30000):
            for day, symbol, price in batch:
                if symbol not in universe or day not in ids:
                    continue
                i = ids[day]
                if prices[symbol][i] is not None or not price or price <= 0 or not isfinite(price):
                    raise ValueError(f"Invalid price {symbol} {day}")
                prices[symbol][i] = price
    if None in prices['SPY'] or any(sum(prices[s][i] is None for s in m)>10 for i,m in enumerate(members)):
        raise ValueError("Missing market data")
    return dates, prices, members
