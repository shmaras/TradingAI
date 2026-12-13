import sys
from pathlib import Path
import unittest
from datetime import date
sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine import screen, simulate, candidates, rebalance, mark, stats, validate_calendar, START


class ResearchTest(unittest.TestCase):
    def test_no_lookahead_or_future_member(self):
        p = {'A':list(range(1,201))+[999.], 'B':[50]*201, 'C':[None]+[10]*200}
        rows = screen(p,{'A','C'},199)
        self.assertEqual([r['symbol'] for r in rows],['A'])
        p['A'][200] = .01
        self.assertEqual(rows, screen(p,{'A','C'},199))
        self.assertAlmostEqual(rows[0]['m126'],200/74-1)

    def test_next_close_and_two_sided_costs(self):
        dates = ['2020-%03d'%i for i in range(200)] + [START,'2021-01-05','2021-01-06']
        p = {'T':list(range(1,202))+[402,804]}
        curve,log,_=simulate(dates,p,[{'T'}]*203,'Momentum',cost=0)
        self.assertEqual(log[0]['fill'],'2021-01-05')
        self.assertEqual(curve,[1,1,1.1])
        book,cash,traded,fees=rebalance({'A':1.},0.,list('BCDEFGHIJK'),.001)
        self.assertAlmostEqual(traded,1+sum(book.values()))
        self.assertAlmostEqual(fees+sum(book.values())+cash,1)
        self.assertAlmostEqual(fees,traded*.001)

    def test_hold_and_removal(self):
        book,log={'A':1.},[]
        prices={'A':[10,None,None]}
        members=[{'A'},{'A'},set()]
        self.assertEqual(mark(book,prices,members,[1,2,3],1,.05,log),0)
        self.assertEqual(book,{'A':1.})
        self.assertAlmostEqual(mark(book,prices,members,[1,2,3],2,.05,log),.95)
        self.assertFalse(book)
        self.assertEqual(len(log),1)

    def test_ranking(self):
        rows=[dict(symbol='X',trend=-.01,m126=.6,vol=.05),dict(symbol='B',trend=.2,m126=.3,vol=.4),
              dict(symbol='A',trend=.1,m126=-.1,vol=.1)]
        self.assertEqual(candidates(rows,'Momentum'),['B'])
        self.assertEqual(candidates(rows,'Low volatility'),['A','B'])

    def test_dates_and_risk(self):
        with self.assertRaisesRegex(ValueError,'Stale'):
            validate_calendar(['2025-01-02'],date(2026,1,2))
        with self.assertRaisesRegex(ValueError,'Invalid calendar'):
            validate_calendar(['2026-01-02']*2,date(2026,1,2))
        s=stats([1,2,1.5,1.8],list('abcd'),0)
        self.assertAlmostEqual(s['drawdown'],-.25)
        self.assertAlmostEqual(s['total'],.8)
        self.assertAlmostEqual(stats([1,2,1.5,1.8],list('abcd'),2)['total'],-.1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
