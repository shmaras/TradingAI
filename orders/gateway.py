"""Local operator tool. No daemon, network listener or automatic order submission."""
import argparse
import base64
import ctypes
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo

ROOT = Path(os.environ['USERPROFILE'])/'TradingAI-Orders'
RESEARCH = ROOT.parent/'TradingAI-Research'
LIVE = Path(os.environ['LOCALAPPDATA'])/'TradingAI-Live'
NYSE = ZoneInfo('America/New_York')
BLOCK = {'TTWO','NFLX','LULU','XIACY','RNO','RNOP'}
HOLIDAYS = set(('2026-12-25 2027-01-01 2027-01-18 2027-02-15 2027-03-26 2027-05-31 '
                '2027-06-18 2027-07-05 2027-09-06 2027-11-25 2027-12-24').split())
MAX_USD = D('8.00')
TTL = timedelta(minutes=10)


class Stop(Exception):
    pass


def require(ok, msg):
    if not ok:
        raise Stop(msg)


def utc():
    return datetime.now(timezone.utc)


def session(day):
    return day.weekday()<5 and day.isoformat() not in HOLIDAYS


def window(now):
    local = now.astimezone(NYSE)
    day = local.date()
    require(date(2026,12,14)<=day<=date(2027,12,31),'Calendar unavailable or before launch')
    require(session(day) and 585<=local.hour*60+local.minute<750,'Outside 09:45-12:30 New York review window')
    prior=day-timedelta(days=1)
    while not session(prior):
        prior-=timedelta(days=1)
    return prior.isoformat()


def decrypt(blob):
    from ctypes import wintypes as w
    class Blob(ctypes.Structure):
        _fields_=[('length',w.DWORD),('address',ctypes.c_void_p)]
    data=ctypes.create_string_buffer(blob)
    source=Blob(len(blob),ctypes.addressof(data))
    out=Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(source),None,None,None,None,1,ctypes.byref(out)):
        raise Stop('Windows profile mismatch')
    try:
        return ctypes.string_at(out.address,out.length)
    finally:
        ctypes.memset(out.address,0,out.length)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.address))


def live_snapshot():
    with closing(sqlite3.connect((LIVE/'history.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        row=db.execute('SELECT payload FROM samples ORDER BY utc DESC LIMIT 1').fetchone()
    sample=json.loads(decrypt(base64.b64decode(row[0])),parse_float=D)
    require(sample['currency']=='GBP' and timedelta()<=utc()-datetime.fromisoformat(sample['utc'])<=timedelta(minutes=22),
            'Monitor stale or currency mismatch')
    return sample


def broker(route, body=None):
    allowed=('account/summary','positions','orders','metadata/instruments','history/orders?limit=50')
    require((body is None and route in allowed) or (body is not None and route=='orders/limit'),'Blocked route')
    require((ROOT/'orders.dpapi').is_file(),'Separate order key not enrolled')
    auth=base64.b64encode(decrypt((ROOT/'orders.dpapi').read_bytes())).decode('ascii')
    conn=http.client.HTTPSConnection('live.trading212.com',timeout=12)
    try:
        conn.request('GET' if body is None else 'POST','/api/v0/equity/'+route,body,
                     {'Authorization':'Basic '+auth,'Content-Type':'application/json','Accept':'application/json'})
        resp=conn.getresponse()
        require(resp.status==200,'Broker HTTP '+str(resp.status))
        return json.loads(resp.read(24000000),parse_float=D)
    finally:
        conn.close()


def num(value):
    require(type(value) in (int,D) and D(value).is_finite(),'Invalid number')
    return D(value)


def wire(ticket):
    require(ticket['side'] in ('BUY','SELL') and re.fullmatch('[A-Z]{1,5}_US_EQ',ticket['ticker']),'Invalid order')
    require(ticket['ticker'].split('_')[0] not in BLOCK,'Protected symbol')
    require(re.fullmatch(r'[A-Z0-9]{12}',ticket['isin']),'Invalid instrument')
    q,px=D(ticket['qty']),D(ticket['limit'])
    require(q.is_finite() and px.is_finite() and D('0.001')<=q<=100 and D('1')<=px<=10000 and
            q==q.quantize(D('0.001')) and px==px.quantize(D('0.01')),'Invalid terms')
    require(ticket['side']=='SELL' or q*px<=MAX_USD,'Pilot limit')
    if ticket['side']=='SELL':
        q=-q
    return ('{"ticker":"%s","quantity":%s,"limitPrice":%s,"timeValidity":"DAY"}' %
            (ticket['ticker'],format(q,'f'),format(px,'f'))).encode('ascii')


def phrase(ticket):
    return 'APPROVE LIVE {id} {side} {qty} {ticker} LIMIT USD {limit} DAY'.format(**ticket)


def check_account(ticket, snap, get):
    acc=get('account/summary')
    require(str(acc['id'])==str(snap['account']) and acc['currency']=='GBP','Wrong account')
    require(num(acc['cash']['reservedForOrders'])==0 and get('orders')==[], 'Open orders or cash reserved')
    positions=get('positions')
    require(type(positions) is list,'Position data unavailable')
    fresh={p['instrument']['ticker']:num(p['quantity']) for p in positions}
    require(len(fresh)==len(positions) and fresh=={p['ticker']:num(p['quantity']) for p in snap['positions']},
            'Holdings changed since monitor reading')
    if ticket['side']=='BUY':
        require(num(acc['cash']['availableToTrade'])>=10 and num(snap['availableToTrade'])>=10,'Insufficient GBP cash')
        require(ticket['ticker'] not in fresh and not any(p['instrument']['isin']==ticket['isin'] for p in positions),
                'Existing holding protected')
    else:
        held=[p for p in positions if p['instrument']['ticker']==ticket['ticker']]
        require(len(held)==1 and held[0]['instrument']['isin']==ticket['isin'] and
                num(held[0]['quantityAvailableForTrading'])==num(held[0]['quantity'])==D(ticket['qty']),
                'Cannot isolate the pilot position')


def source(prior):
    info=json.loads((RESEARCH/'health.json').read_text())
    data=json.loads((RESEARCH/'experiment.json').read_text(),parse_float=D)
    summary=data['summary']
    require(info['ok'] is True and info['asof']==prior==summary['asof'] and info['utc']==summary['generated']
            and timedelta()<=utc()-datetime.fromisoformat(info['utc'])<timedelta(hours=18),'Missing fresh research')
    return summary,data['rows']


def shortlist(prior, snap):
    summary,rows=source(prior)
    owned={p['ticker'].split('_')[0].upper() for p in snap['positions']}|BLOCK
    eligible={r['symbol']:r for r in rows if re.fullmatch('[A-Z]{1,5}',r['symbol']) and
              r['symbol'] not in owned and r['m21']>0 and r['m126']>0 and r['trend']>0 and r['vol']<=D('.25')}
    return [eligible[s] for s in summary['screens']['Low volatility'] if s in eligible]


def ledger():
    return sqlite3.connect((ROOT/'tickets.sqlite').as_uri()+'?mode=rw',uri=True,timeout=4)


def setup():
    with closing(sqlite3.connect(ROOT/'tickets.sqlite')) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS tickets(
          id TEXT PRIMARY KEY, side TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL,
          brokerid TEXT, attempted TEXT)""")
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS once_only ON tickets(side) WHERE attempted IS NOT NULL""")


def previous(db,side):
    result=db.execute('SELECT payload,brokerid,status FROM tickets WHERE side=? AND attempted IS NOT NULL',(side,)).fetchone()
    return (json.loads(result[0]),result[1],result[2]) if result else None


def ownership(db, ticket, get):
    buy=previous(db,'BUY')
    require(not previous(db,'SELL'),'Pilot exit already attempted')
    if ticket['side']=='BUY':
        require(not buy,'Pilot already attempted')
        return
    require(buy and buy[1] and buy[2]=='RECEIVED','No verified pilot receipt')
    original=buy[0]
    require(all(ticket[k]==original[k] for k in ('ticker','qty','isin','account')), 'Exit mismatch')
    history=get('history/orders?limit=50')['items']
    orders=[row['order'] for row in history if str(row['order']['id'])==buy[1]]
    require(orders and all(o['side']=='BUY' and o['status']=='FILLED' and o['type']=='LIMIT'
        and num(o['limitPrice'])==D(original['limit']) and num(o['quantity'])==D(original['qty'])
        and o['instrument']['ticker']==ticket['ticker'] and o['instrument']['isin']==ticket['isin']
        and num(o['filledQuantity'])==D(ticket['qty']) for o in orders),
        'Pilot fill not confirmed')


def public(ticket):
    return {key:value for key,value in ticket.items() if key!='account'} | {'approval':phrase(ticket)}


def proposal(db):
    # Generate a non-executable preview before enrollment. No market-price fallback.
    now=utc()
    if not session(now.astimezone(NYSE).date()) or (ROOT/'PAUSE').exists():
        return {'state':'closed or paused'}
    if previous(db,'BUY'):
        return {'state':'pilot already attempted'}
    prior=window(now)
    if db.execute("SELECT 1 FROM tickets WHERE json_extract(payload,'$.created')>=?",(now.date().isoformat(),)).fetchone():
        return {'state':'already reviewed today'}
    snap=live_snapshot()
    require(num(snap['availableToTrade'])>=10 and num(snap['reservedForOrders'])==0,'Cash or reservation check')
    options=shortlist(prior,snap)
    if not options:
        return {'state':'no qualifying candidate'}
    r=options[0]
    price=num(r['close']).quantize(D('.01'))
    require(D('1')<=price<=D('8000'),'Outside pilot range')
    preview=dict(reference=prior,symbol=r['symbol'],limitUSD=str(price),return21=str(r['m21']),volatility=str(r['vol']))
    if not (ROOT/'orders.dpapi').exists():
        return dict(state='preview only, not enrolled',**preview)
    return dict(state='review required',ticket=prepare(db,'BUY',r['symbol'],str(price)),**preview)


def prepare(db, side, symbol, limit):
    now=utc()
    prior=window(now)
    require(re.fullmatch('[A-Z]{1,5}',symbol) and symbol not in BLOCK,'Ticker blocked')
    require(re.fullmatch(r'[1-9][0-9]{0,3}\.\d{2}',limit),'Enter an exact USD limit with cents')
    price=D(limit)
    snap=live_snapshot()
    ticker=symbol+'_US_EQ'
    buy=previous(db,'BUY')
    if side=='BUY':
        require(not buy,'One pilot buy only')
        match=[r for r in shortlist(prior,snap) if r['symbol']==symbol]
        require(match and abs(price/num(match[0]['close'])-1)<=D('.01'),'Outside screen or 1% reference band')
        qty=(MAX_USD//(price/1000))/1000
        qty=qty.quantize(D('.001'))
    else:
        require(buy and buy[0]['ticker']==ticker,'No pilot purchase')
        qty=D(buy[0]['qty'])
    listed=[r for r in broker('metadata/instruments') if r['ticker']==ticker]
    require(len(listed)==1 and listed[0]['currencyCode']=='USD' and listed[0]['type']=='STOCK'
            and re.fullmatch('[A-Z0-9]{12}',listed[0]['isin']),'Instrument mismatch')
    if side=='BUY':
        require(listed[0].get('shortName')==symbol,'Ticker alias mismatch')
    ticket=dict(id=secrets.token_hex(6).upper(),account=str(snap['account']),ticker=ticker,side=side,
             isin=listed[0]['isin'],qty=str(qty),limit=limit,usd=str(qty*price),reference=prior,
             created=now.isoformat(),expires=(now+TTL).isoformat())
    wire(ticket)
    ownership(db,ticket,broker)
    check_account(ticket,snap,broker)
    with db:
        db.execute("UPDATE tickets SET status='VOID' WHERE status='READY'")
        db.execute('INSERT INTO tickets VALUES(?,?,?,\'READY\',NULL,NULL)',(ticket['id'],side,json.dumps(ticket)))
    return public(ticket)


def submit(db, confirmation, now_fn=utc, read=live_snapshot, request=broker):
    # Only the explicitly invoked operator command calls this function.
    with db:
        db.execute('BEGIN IMMEDIATE')
        rows=db.execute("SELECT id,side,payload FROM tickets WHERE status='READY'").fetchall()
        require(len(rows)==1,'No unique active ticket')
        ident,side,payload_text=rows[0]
        ticket=json.loads(payload_text)
        require(ticket['id']==ident and ticket['side']==side,'Ticket mismatch')
        require(secrets.compare_digest(confirmation,phrase(ticket)),'Approval does not match')
        def current():
            now=now_fn()
            require(not (ROOT/'PAUSE').exists(),'Trading paused')
            issued=datetime.fromisoformat(ticket['created'])
            require(datetime.fromisoformat(ticket['expires'])==issued+TTL and issued<=now<issued+TTL
                    and window(now)==ticket['reference'],'Expired ticket')
        current()
        payload=wire(ticket)
        snap=read()
        require(str(snap['account'])==ticket['account'],'Account changed')
        ownership(db,ticket,request)
        check_account(ticket,snap,request)
        current()
        changed=db.execute("""UPDATE tickets SET status='UNKNOWN',attempted=? WHERE id=? AND status='READY'""",
                           (now_fn().isoformat(),ticket['id']))
        require(changed.rowcount==1,'Ticket already consumed')
    # Commit before sending. Never retry, even after transport or logging failures.
    try:
        current()
        response=request('orders/limit',payload)
        require(response['instrument']['ticker']==ticket['ticker'] and response['instrument']['isin']==ticket['isin']
                and response['side']==ticket['side'] and response['type']=='LIMIT' and response['timeValidity']=='DAY'
                and num(response['limitPrice'])==D(ticket['limit']) and abs(num(response['quantity']))==D(ticket['qty'])
                and type(response['id']) is int and response['id']>0 and
                response['status'] in {'LOCAL','UNCONFIRMED','CONFIRMED','NEW','PARTIALLY_FILLED','FILLED'},
                'Unverified receipt')
        with db:
            db.execute("UPDATE tickets SET status='RECEIVED',brokerid=? WHERE id=?",(str(response['id']),ticket['id']))
        return dict(id=ticket['id'],result='Broker receipt recorded. Verify fill separately.')
    except Exception:
        raise Stop('Uncertain order outcome. Locked. Do not retry. Check broker history.') from None


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['init','status','verify','screen','proposal','prepare','submit','reject','pause'])
    parser.add_argument('args',nargs='*')
    opt=parser.parse_args()
    if opt.action=='init':
        setup()
        return
    if opt.action=='pause':
        (ROOT/'PAUSE').touch()
        return
    with closing(ledger()) as db, db:
        if opt.action=='proposal':
            return proposal(db)
        if opt.action=='verify':
            snap=live_snapshot()
            acc=broker('account/summary')
            require(str(acc['id'])==str(snap['account']) and acc['currency']=='GBP','Wrong account')
            require(type(broker('positions')) is list and type(broker('orders')) is list and
                    type(broker('history/orders?limit=50')['items']) is list and type(broker('metadata/instruments')) is list,
                    'Missing permissions')
            return 'Matched GBP account and read permissions. Execution permission untested.'
        if opt.action=='status':
            return dict(enrolled=(ROOT/'orders.dpapi').is_file(),paused=(ROOT/'PAUSE').exists(),
                attempts=db.execute('SELECT side,status FROM tickets WHERE attempted IS NOT NULL').fetchall(),
                pending=db.execute("SELECT id FROM tickets WHERE status='READY' AND json_extract(payload,'$.expires')>?",(utc().isoformat(),)).fetchall())
        if opt.action=='reject':
            require(len(opt.args)==1 and db.execute("UPDATE tickets SET status='VOID' WHERE id=? AND status='READY'",opt.args).rowcount==1,'Invalid ticket')
            return 'Voided'
        if opt.action=='screen':
            prior=window(utc())
            return [{'symbol':r['symbol'],'reference':prior,'adjustedUSD':str(r['close']),
                'volatility':str(r['vol']),'return21':str(r['m21'])} for r in shortlist(prior,live_snapshot())]
        require(not (ROOT/'PAUSE').exists() and (ROOT/'orders.dpapi').is_file(),'Order access not enabled')
        if opt.action=='prepare':
            require(len(opt.args)==3 and opt.args[0] in ('BUY','SELL'),'Invalid terms')
            return prepare(db,*opt.args)
        require(len(opt.args)==1,'One exact approval required')
        return submit(db,opt.args[0])


if __name__=='__main__':
    try:
        print(json.dumps(main()))
    except Stop as exc:
        print(str(exc))
        sys.exit(1)
    except Exception:
        print('Blocked. Check configuration and ticket status. Do not retry an uncertain submission.')
        sys.exit(1)
