import sys
import json
import unittest
import tempfile
from unittest.mock import patch,MagicMock
from decimal import Decimal as D
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import activity as a
import gateway as g

STAMP='2026-07-01T23:15:00Z'
TX=dict(dateTime=STAMP,reference='PRIVATE',amount=D('2.20'),currency='GBP',type='DEPOSIT')
ORDER=dict(id=123,side='SELL',type='LIMIT',status='FILLED',quantity=-2,filledQuantity=-2,
           createdAt=STAMP,limitPrice=5,instrument=dict(ticker='TEST_US_EQ',currency='USD',isin='US1234567890'))
FILL=dict(id=456,price=5,quantity=2,filledAt=STAMP,walletImpact=dict(currency='GBP',
          realisedProfitLoss=D('-0.75'),taxes=[dict(name='CURRENCY_CONVERSION_FEE',currency='GBP',quantity=D('.01'))]))


class Reports(unittest.TestCase):
    def test_transports(self):
        reader=a.Reader.__new__(a.Reader)
        reader.auth='fake'
        with patch.object(a.http.client,'HTTPSConnection') as create:
            response=create.return_value.getresponse.return_value
            response.status=200
            response.getheader.return_value='60'
            response.read.return_value=b'[]'
            self.assertEqual(reader.get('orders'),[])
            create.assert_called_once_with('live.trading212.com',timeout=15)
            self.assertEqual(create.return_value.request.call_args.args,('GET',a.PREFIX+'orders'))
            for status in [302,403,429,500]:
                response.status=status
                with self.assertRaises(g.Stop): reader.get('orders')
            with self.assertRaises(g.Stop): reader.get('orders/limit')
            self.assertEqual(create.call_count,5)

    def test_read_retry_is_bounded(self):
        reader=a.Reader.__new__(a.Reader)
        reader._request=MagicMock(side_effect=a.Throttled(6))
        with patch.object(a.time,'sleep') as delay:
            with self.assertRaises(a.Throttled):reader.get('orders')
            self.assertEqual(reader._request.call_count,2)
            delay.assert_called_once_with(6)

    def test_paths(self):
        path=a.PREFIX+'history/transactions'
        a.validate('history/transactions',path+'?limit=50&cursor=ab-12&time=2026-07-01T23%3A01%3A00.000Z')
        for invalid in ['https://example.org'+path,'//example.org'+path,a.PREFIX+'orders',
                        path+'/../orders',path+'?cursor=abc&cursor=def',path+'?host=bad',path+'?cursor=%0d%0a']:
            with self.assertRaises(g.Stop):
                a.validate('history/transactions',invalid)

    def test_paging(self):
        path=a.PREFIX+'history/transactions?cursor=12&limit=50'
        get=MagicMock(side_effect=[dict(items=[TX],nextPagePath=path),dict(items=[TX],nextPagePath=None)])
        wait=MagicMock()
        rows,more=a.history(get,'transactions',wait)
        self.assertEqual(len(rows),1)
        self.assertFalse(more)
        self.assertTrue(rows[0]['time'].startswith('2026-07-02'))
        self.assertNotIn('PRIVATE',str(rows))
        wait.assert_called_once_with(3.1)
        with self.assertRaises(g.Stop):
            a.history(lambda *args:dict(items=[],nextPagePath=path),'transactions',wait)
        get=MagicMock(side_effect=[dict(items=[],nextPagePath=path.replace('cursor=12','cursor='+str(i))) for i in range(3)])
        self.assertTrue(a.history(get,'transactions',wait)[1])
        self.assertEqual(get.call_count,3)

    def test_report(self):
        def get(route,path=None):
            if route=='orders':return []
            if route=='history/transactions':raise g.Stop('permission denied')
            if route=='history/orders':return dict(items=[dict(order=ORDER,fill=FILL)])
            return dict(items=[dict(ticker='ABC',paidOn=STAMP,type='DIVIDEND',currency=c,amount=2)
                               for c in ['USD','GBP']])
        result=a.report(get,'daily',day='2026-07-02')
        self.assertEqual(result['transactions']['status'],'permission denied')
        self.assertEqual(result['orders']['totalsToday']['realised']['GBP'],D('-.75'))
        self.assertEqual(result['dividends']['totalsToday']['DIVIDEND'],dict(USD=2,GBP=2))
        detail=a.report(get,'review')['orders']['byTicker']['TEST_US_EQ']
        self.assertEqual(detail['sellFills'],1)
        self.assertEqual(detail['charges']['CURRENCY_CONVERSION_FEE']['GBP'],D('.01'))
        self.assertNotIn('1234567890',str(detail))

    def test_ambiguous(self):
        instruments=[dict(ticker='ABC_'+c,isin='US1234567890',type='STOCK',currencyCode=c,shortName='ABC')
                     for c in ['USD','GBX']]
        self.assertEqual(a.report(lambda _:instruments,'instrument','ABC')['instrument']['count'],2)
        self.assertEqual(a.report(lambda _:instruments,'instrument','abc_usd')['instrument']['count'],1)

    def test_pilot_readback_does_not_unlock(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(g,'ROOT',Path(folder)),patch.object(a,'ROOT',Path(folder)):
            g.setup()
            ticket=dict(account='7',side='SELL',ticker='TEST_US_EQ',isin='US1234567890',limit='5',qty='2')
            with g.closing(g.ledger()) as db, db:
                db.execute('INSERT INTO tickets VALUES(?,?,?,?,?,?)',('X','SELL',json.dumps(ticket),'RECEIVED','123',STAMP))
            def get(route,path=None):
                return [] if route=='orders' else dict(items=[dict(order=ORDER,fill=FILL)])
            self.assertEqual(a.reconciliation(get,7)['pilot'][0]['broker'],['FILLED'])
            with self.assertRaises(g.Stop):a.reconciliation(get,9)
            with g.closing(g.ledger()) as db:
                self.assertEqual(g.previous(db,'SELL')[2],'RECEIVED')


if __name__=='__main__':
    unittest.main(verbosity=2)
