import sys
import json
import unittest
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import gateway as g


class Tests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        p=patch.object(g,'ROOT',self.root)
        p.start()
        self.addCleanup(p.stop)
        g.setup()
        self.db=g.ledger()
        self.addCleanup(self.db.close)
        self.now=g.datetime(2026,12,14,15,10,tzinfo=g.timezone.utc)
        self.t=dict(side='BUY',id='TEST',qty='0.050',limit='150.00',ticker='TEST_US_EQ',isin='US1234567890',
                    reference='2026-12-11',created=self.now.isoformat(),expires=(self.now+g.TTL).isoformat(),account='123')
        self.snapshot=dict(account=123,positions=[],availableToTrade=1000)
        self.receipt=dict(id=42,side='BUY',type='LIMIT',timeValidity='DAY',status='NEW',
                          instrument={'ticker':self.t['ticker'],'isin':self.t['isin']},
                          quantity=g.D('0.050'),limitPrice=150)
        self.api={'account/summary':dict(id=123,currency='GBP',cash=dict(availableToTrade=1000,reservedForOrders=0)),
                  'positions':[],'orders':[]}
        self.post=[]
        self.save()

    def save(self):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO tickets VALUES(?,?,?,\'READY\',NULL,NULL)',
                            (self.t['id'],self.t['side'],json.dumps(self.t)))

    def request(self,path,body=None):
        if body is None:
            return self.api[path]
        self.assertEqual(path,'orders/limit')
        self.post.append(json.loads(body))
        if self.receipt is None:
            raise TimeoutError()
        return self.receipt

    def submit(self,approval=None):
        return g.submit(self.db,approval or g.phrase(self.t),lambda:self.now,lambda:self.snapshot,self.request)

    def test_one_shot(self):
        self.submit()
        self.assertEqual(self.post,[dict(ticker='TEST_US_EQ',quantity=.05,limitPrice=150,timeValidity='DAY')])
        with self.assertRaises(g.Stop): self.submit()
        self.assertEqual(len(self.post),1)

    def test_replay_uncertain(self):
        self.receipt=None
        with self.assertRaisesRegex(g.Stop,'Uncertain'): self.submit()
        self.assertEqual(g.previous(self.db,'BUY')[2],'UNKNOWN')
        with self.assertRaises(g.Stop): self.submit()
        self.assertEqual(len(self.post),1)

    def test_negative_receipt_not_success(self):
        self.receipt['status']='REJECTED'
        with self.assertRaisesRegex(g.Stop,'Uncertain'): self.submit()
        self.assertEqual(g.previous(self.db,'BUY')[2],'UNKNOWN')
        with self.assertRaises(g.Stop):self.submit()
        self.assertEqual(len(self.post),1)

    def test_extended_expiry_blocked(self):
        self.t['expires']=(self.now+g.TTL*2).isoformat()
        self.save()
        with self.assertRaises(g.Stop):self.submit()
        self.assertFalse(self.post)

    def test_phrase_pause_expiry(self):
        with self.assertRaises(g.Stop): self.submit('yes')
        (self.root/'PAUSE').touch()
        with self.assertRaises(g.Stop): self.submit()
        (self.root/'PAUSE').unlink()
        self.now+=g.TTL
        with self.assertRaises(g.Stop): self.submit()
        self.assertFalse(self.post)

    def test_limits(self):
        for override in [dict(qty='0.054'),dict(ticker='TTWO_US_EQ'),dict(qty='-1'),dict(ticker='AAPL_GB_EQ')]:
            with self.assertRaises(g.Stop): g.wire(self.t|override)
        for key,value in [('orders',[{}]),('account/summary',dict(id=999)),('positions',[dict(instrument=self.receipt['instrument'],quantity=1)])]:
            with patch.dict(self.api,{key:value}):
                with self.assertRaises(g.Stop): self.submit()
        self.api['account/summary']['cash']['availableToTrade']=5
        with self.assertRaises(g.Stop): self.submit()
        self.assertFalse(self.post)

    def test_existing_holding(self):
        self.snapshot['positions']=[dict(ticker=self.t['ticker'],quantity=1)]
        self.api['positions']=[dict(instrument=self.receipt['instrument'],quantity=1)]
        with self.assertRaises(g.Stop): self.submit()
        self.assertFalse(self.post)

    def test_exit(self):
        self.submit()
        self.t.update(id='EXIT',side='SELL')
        self.save()
        self.api['history/orders?limit=50']=dict(items=[])
        with self.assertRaises(g.Stop): self.submit()
        self.api['history/orders?limit=50']['items']=[dict(order=dict(self.receipt,status='FILLED',filledQuantity=g.D('.05')))]
        self.snapshot['positions']=[dict(ticker=self.t['ticker'],quantity=g.D('.05'))]
        self.api['positions']=[dict(instrument=self.receipt['instrument'],quantity=g.D('.05'),quantityAvailableForTrading=g.D('.05'))]
        self.receipt=dict(self.receipt,id=43,side='SELL',quantity=g.D('-.05'))
        self.submit()
        self.assertEqual(self.post[1]['quantity'],-.05)

    def test_closed(self):
        for day in [13,25,26]:
            with self.assertRaises(g.Stop):g.window(self.now.replace(day=day))
        self.assertEqual(g.window(self.now),'2026-12-11')

    def test_proposal_never_posts(self):
        self.db.execute('DELETE FROM tickets')
        self.db.commit()
        self.snapshot['reservedForOrders']=0
        row=dict(symbol='TEST',close=g.D('150.00'),m21=g.D('.07'),vol=g.D('.18'))
        self.api['metadata/instruments']=[dict(ticker='TEST_US_EQ',shortName='TEST',type='STOCK',currencyCode='USD',isin=self.t['isin'])]
        with patch.object(g,'utc',return_value=self.now),patch.object(g,'live_snapshot',return_value=self.snapshot), \
                patch.object(g,'shortlist',return_value=[row]),patch.object(g,'broker',self.request):
            self.assertIn('preview',g.proposal(self.db)['state'])
            (self.root/'orders.dpapi').touch()
            result=g.proposal(self.db)
            self.assertEqual(result['ticket']['qty'],'0.053')
            self.assertNotIn('account',result['ticket'])
            self.assertIn('already',g.proposal(self.db)['state'])
            self.assertFalse(self.post)


if __name__=='__main__':
    unittest.main(verbosity=2)
