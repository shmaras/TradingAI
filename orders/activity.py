"""Read-only, allowlisted broker reports. Never uses the pilot order key."""
import argparse
import base64
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D
import http.client
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import parse_qsl,urlsplit
from zoneinfo import ZoneInfo

sys.path.insert(0,str(Path(__file__).resolve().parent))
from gateway import LIVE, ROOT, Stop, decrypt, live_snapshot, num, require

PREFIX='/api/v0/equity/'
HISTORY={'orders','transactions','dividends'}
ROUTES={'account/summary','orders','metadata/instruments'} | {'history/'+name for name in HISTORY}
LONDON=ZoneInfo('Europe/London')


def validate(route,path):
    require(route in ROUTES and isinstance(path,str) and len(path)<2048 and
            path.isascii() and all(32<ord(ch)<127 for ch in path) and
            path.startswith(PREFIX+route) and '#' not in path and '\\' not in path,'Blocked path')
    url=urlsplit(path)
    require(not url.scheme and not url.netloc and url.path==PREFIX+route,'Blocked route')
    if not route.startswith('history/'):
        require(path==PREFIX+route,'No query allowed')
        return
    pairs=parse_qsl(url.query,keep_blank_values=True,strict_parsing=True,max_num_fields=4)
    params=dict(pairs)
    allowed={'cursor','limit','time'} if route=='history/transactions' else {'cursor','limit'}
    require(len(params)==len(pairs) and set(params)<=allowed and
            params.get('limit','50')=='50' and
            re.fullmatch(r'[a-zA-Z0-9_+./:=~-]{1,512}',params.get('cursor','first')),
            'Invalid history cursor')
    if 'time' in params:
        require('cursor' in params and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z',params['time']),
                'Invalid history time')
        datetime.fromisoformat(params['time'])


class Reader:
    def __init__(self):
        self.auth=base64.b64encode(decrypt((LIVE/'live.dpapi').read_bytes())).decode('ascii')

    def get(self,route,path=None):
        path=PREFIX+route if path is None else path
        validate(route,path)
        try:
            return self._request(route,path)
        except Throttled as exc:
            if exc.wait>8:
                raise
            time.sleep(exc.wait)
            return self._request(route,path)

    def _request(self,route,path):
        client=http.client.HTTPSConnection('live.trading212.com',timeout=15)
        try:
            client.request('GET',path,headers={'Authorization':'Basic '+self.auth,'Accept':'application/json'})
            response=client.getresponse()
            if response.status==403:
                raise Stop('permission denied')
            if response.status==429:
                wait=51 if route=='metadata/instruments' else 6
                retry=response.getheader('Retry-After')
                reset=response.getheader('x-ratelimit-reset')
                if retry:
                    wait=max(wait,int(retry)+1) if retry.isdecimal() else 60
                if reset and reset.isdecimal():
                    wait=max(wait,int(reset)-int(time.time())+1)
                raise Throttled(wait)
            require(response.status==200,'HTTP '+str(response.status))
            maximum=48000000 if route=='metadata/instruments' else 4000000
            data=response.read(maximum+1)
            require(len(data)<=maximum,'Report too large')
            return json.loads(data,parse_float=D)
        finally:
            client.close()

    def verify(self):
        snap=live_snapshot()
        account=self.get('account/summary')
        require(account['id']==snap['account'] and account['currency']==snap['currency']=='GBP',
                'Monitor account mismatch')
        return account['id']


class Throttled(Stop):
    def __init__(self,wait):
        super().__init__('rate limited')
        self.wait=wait


def token(value):
    require(isinstance(value,str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,64}',value),'Unexpected label')
    return value


def ticker(row):
    return token((row.get('instrument') or {}).get('ticker') or row.get('ticker'))


def order_row(order):
    row=dict(ticker=ticker(order),side=token(order['side']),kind=token(order['type']),
                status=token(order['status']),quantity=num(order['quantity']) if order.get('quantity') is not None else None,
                filled=num(order['filledQuantity']) if order.get('filledQuantity') is not None else None)
    for key in ('limitPrice','stopPrice'):
        if order.get(key) is not None:
            row[key]=num(order[key])
    if (order.get('instrument') or {}).get('currency'):
        row['priceCurrency']=token(order['instrument']['currency'])
    return row


def record(kind,item):
    if kind=='orders':
        order=item['order']
        fill=item.get('fill') or {}
        wallet=fill.get('walletImpact') or {}
        row=order_row(order)
        stamp=fill.get('filledAt') or order['createdAt']
        key=(order['id'],fill.get('id'))
        row.update(event='fill' if fill else 'order')
        if fill:
            require(type(fill.get('id')) is int,'Missing fill identity')
            row.update(fillQuantity=num(fill['quantity']),price=num(fill['price']),
                       priceCurrency=token(order['instrument']['currency']))
            row['charges']=[dict(kind=token(t['name']),amount=num(t['quantity']),currency=token(t['currency']))
                            for t in wallet.get('taxes') or []]
        if wallet.get('realisedProfitLoss') is not None:
            row.update(realised=num(wallet['realisedProfitLoss']),currency=token(wallet['currency']))
    else:
        stamp=item['paidOn' if kind=='dividends' else 'dateTime']
        key=item.get('reference')
        row=dict(kind=token(item['type']),amount=num(item['amount']),currency=token(item['currency']))
        if kind=='dividends':
            row['ticker']=ticker(item)
            if key:
                key=(key,row['ticker'])
    ts=datetime.fromisoformat(stamp)
    require(ts.tzinfo is not None,'Timestamp missing offset')
    row['time']=ts.astimezone(LONDON).isoformat()
    return key,row


def history(get,kind,sleep=time.sleep,observe=None):
    require(kind in HISTORY,'Unknown history')
    route='history/'+kind
    path=PREFIX+route+'?limit=50'
    visited=set()
    seen=set()
    rows=[]
    for page in range(3):
        validate(route,path)
        require(path not in visited,'Repeated cursor')
        visited.add(path)
        if page:
            sleep(3.1)
        result=get(route,path)
        items=result['items']
        require(type(items) is list and len(items)<=50,'Invalid history page')
        for item in items:
            key,row=record(kind,item)
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            rows.append(row)
            if observe:
                observe(item)
        path=result.get('nextPagePath')
        if not path:
            break
        validate(route,path)
    rows.sort(key=lambda row:datetime.fromisoformat(row['time']),reverse=True)
    return rows,bool(path)


def summarize(rows,kind,day):
    values=defaultdict(lambda:defaultdict(D))
    todays=[row for row in rows if row['time'][:10]==day]
    for row in todays:
        if kind=='orders':
            if 'realised' in row:
                values['realised'][row['currency']]+=row['realised']
        else:
            values[row['kind']][row['currency']]+=row['amount']
    return dict(recordsToday=len(todays),totalsToday=dict(values))


def review(rows):
    # Keep instrument prices, realised results and charges in their reported currencies.
    result={}
    for row in rows:
        if row['event']!='fill':
            continue
        group=result.setdefault(row['ticker'],dict(buyFills=0,sellFills=0,realised={},charges={}))
        require(row['side'] in {'BUY','SELL'},'Unknown order side')
        group[row['side'].lower()+'Fills']+=1
        if 'realised' in row:
            c=row['currency']
            group['realised'][c]=group['realised'].get(c,D(0))+row['realised']
        for charge in row['charges']:
            bucket=group['charges'].setdefault(charge['kind'],{})
            c=charge['currency']
            bucket[c]=bucket.get(c,D(0))+charge['amount']
    return dict(first=rows[-1]['time'] if rows else None,last=rows[0]['time'] if rows else None,
                byTicker=result)


def reconciliation(get,account):
    # A read-only comparison never changes the approval ledger or unlocks a retry.
    from contextlib import closing
    import sqlite3
    with closing(sqlite3.connect((ROOT/'tickets.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        attempts=db.execute('SELECT payload,brokerid,status FROM tickets WHERE attempted IS NOT NULL').fetchall()
    if not attempts:
        return {'pilot':'no attempts'}
    active=get('orders')
    past=[]
    if any(oid for _,oid,_ in attempts):
        history(get,'orders',observe=lambda item:past.append(item['order']))
    result=[]
    for payload,oid,status in attempts:
        t=json.loads(payload)
        require(t['account']==str(account),'Account mismatch')
        row=dict(side=token(t['side']),ticker=token(t['ticker']),receipt=token(status))
        result.append(row)
        if not oid or status!='RECEIVED':
            row['broker']='unconfirmed - never retry'
            continue
        matches=[o for o in active if str(o['id'])==oid] or [o for o in past if str(o['id'])==oid]
        if not matches:
            row['broker']='not visible in recent records'
            continue
        for o in matches:
            require(ticker(o)==t['ticker'] and o['instrument']['isin']==t['isin'] and
                    o['side']==t['side'] and o['type']=='LIMIT' and
                    num(o['limitPrice'])==D(t['limit']) and abs(num(o['quantity']))==D(t['qty']),
                    'Pilot order identity mismatch')
        row['broker']=sorted({token(o['status']) for o in matches})
        row['filledQuantity']=str(max(abs(num(o['filledQuantity'])) for o in matches))
    return {'pilot':result}


def report(get,mode,query='',day=None):
    day=day or datetime.now(LONDON).date().isoformat()
    result={'londonDate':day,'environment':'live read only'}
    sections=['active','orders','dividends','transactions'] if mode in ('daily','check') else ['orders' if mode=='review' else mode]
    for kind in sections:
        try:
            if kind=='active':
                active=get('orders')
                require(type(active) is list,'Invalid active orders')
                rows=[order_row(o) for o in active]
                part={'count':len(rows),'rows':rows}
            elif kind=='instrument':
                query=token(query).upper()
                items=get('metadata/instruments')
                require(type(items) is list,'Invalid instrument list')
                rows=[dict(ticker=token(i['ticker']),isin=token(i['isin']),currency=token(i['currencyCode']),
                           kind=token(i['type'])) for i in items if query in
                      (str(i.get('ticker','')).upper(),str(i.get('isin','')).upper(),str(i.get('shortName','')).upper())]
                part={'count':len(rows),'rows':rows[:20]}
            else:
                rows,more=history(get,kind)
                part={'count':len(rows),'morePages':more,**summarize(rows,kind,day)}
                if mode=='review':
                    part.update(review(rows))
                elif mode!='daily':
                    part['rows']=rows
            result[kind]={'status':'available'} if mode=='check' else {'status':'available',**part}
        except Stop as exc:
            result[kind]={'status':str(exc)}
        except Exception:
            result[kind]={'status':'invalid or unavailable data'}
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['check','daily','active','instrument','review','pilot',*sorted(HISTORY)])
    parser.add_argument('query',nargs='?',default='')
    args=parser.parse_args()
    reader=Reader()
    account=reader.verify()
    result=reconciliation(reader.get,account) if args.mode=='pilot' else report(reader.get,args.mode,args.query)
    print(json.dumps(result,default=str))


if __name__=='__main__':
    try:
        main()
    except Stop as exc:
        print(str(exc))
        sys.exit(1)
    except Exception:
        print('No report. Check the monitor, network and read permissions.')
        sys.exit(1)
