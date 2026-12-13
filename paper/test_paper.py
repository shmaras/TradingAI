import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sqlite3
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE),str(HERE.parent/'research')]
from paper import update, verify_source, MODELS


class Forward(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.time = datetime(2026,12,13,18,tzinfo=timezone.utc)
        self.dates = ['2026-12-11','2026-12-14','2026-12-15','2026-12-16']
        self.p = {key:[1., 100., 110., 88.] for key in ['SPY','A','B']}
        self.s = {r:['A'] for r in MODELS}

    def tick(self,n):
        return update(self.db,self.dates[:n],self.p,self.s,self.time,{})

    def test_first_decision_and_repeat(self):
        a = self.tick(1)
        self.assertEqual(a['fills'],[])
        self.assertEqual(a['pending']['earliest'],'2026-12-14')
        self.s['Momentum']=['B']
        self.assertEqual(self.tick(1),a)
        self.assertEqual(self.db.execute('select count(*) from ledger').fetchone()[0],1)

    def test_prior_targets_and_cost(self):
        self.tick(1)
        self.s['Momentum']=['B']
        b = self.tick(2)
        account=b['accounts']['Momentum']
        self.assertIn('A',account['holdings'])
        self.assertAlmostEqual(account['nav'],10000/1.0001)
        self.assertAlmostEqual(account['fees'],10000-account['nav'])
        self.assertEqual(b['accounts']['SPY']['nav'],10000)
        self.assertEqual(len(b['fills']),3)
        self.assertEqual(self.tick(2),b)
        c = self.tick(4)
        self.assertAlmostEqual(c['accounts']['SPY']['nav'],8800)
        self.assertAlmostEqual(c['accounts']['SPY']['worst'],-.2)
        self.assertAlmostEqual(c['accounts']['Momentum']['nav'],account['nav']*.988)

    def test_atomic_recovery(self):
        a=self.tick(1)
        self.p['A'][2]=None
        with self.assertRaises(ValueError):
            self.tick(3)
        self.assertEqual(self.tick(1),a)
        self.p['A'][2]=110.
        self.assertEqual(self.tick(3)['accounts']['Momentum']['trades'],1)

    def test_no_retroactive_fills(self):
        self.time += timedelta(days=1)
        self.tick(1)
        self.assertFalse(self.tick(2)['fills'])
        self.assertEqual(self.tick(3)['lastFill'],'2026-12-15')

    def test_no_backdated_reviews(self):
        self.tick(1)
        self.dates += [(self.time.date()+timedelta(days=n)).isoformat() for n in range(4,35)]
        self.time+=timedelta(days=35)
        for series in self.p.values():
            series += [88.]*31
        c=self.tick(len(self.dates))
        self.assertEqual(c['pending']['signal'],self.dates[-1])
        self.assertEqual(c['accounts']['Momentum']['trades'],1)

    def test_stale_and_mismatched_data(self):
        old=(self.time-timedelta(hours=37)).isoformat()
        s=dict(asof=self.dates[0],generated=old)
        h=dict(ok=True,asof=self.dates[0],utc=old)
        with self.assertRaises(ValueError):
            verify_source(s,h,self.time)
        h['ok']=False
        with self.assertRaises(ValueError):
            verify_source(s,h,self.time-timedelta(hours=36))


if __name__=='__main__':
    unittest.main(verbosity=2)
