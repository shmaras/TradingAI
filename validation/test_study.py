"""Offline unit checks and independent ledger verification. Run after study, bots, controls and report."""
import sys, unittest, json, csv
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replay import rankings, OUT, START, np, COST, aligned
from pilot import path
from bots import signals, simulate
from controls import limited


def read(name):
    with (OUT/name).open() as f:
        return list(csv.DictReader(f))


class Integrity(unittest.TestCase):
    def test_prefix_stability(self):
        x=np.random.default_rng(654).lognormal(.0004,.01,(550,3)).cumprod(0)
        m=np.ones_like(x,dtype=bool)
        symbols=['TTWO','ABC','XYZ-201501']
        r=rankings(symbols,x,m)
        rows=rankings(symbols,x[:401],m[:401])
        self.assertEqual(r[:401],rows)
        self.assertFalse(any(t[2]==0 for t in r))
        self.assertIn(2,[t[2] for t in r])
        m[:,1]=False
        self.assertFalse(any(t[2]==1 for t in rankings(symbols,x,m)))
        # Alter every future bar and compare each published signal prefix.
        a=x[:,0].copy()
        b=a.copy()
        b[401:]*=3
        sa=signals(a,a,np.ones(550))
        sb=signals(b,b,np.ones(550))
        for key in sa:
            for i in (0,1):
                np.testing.assert_array_equal(sa[key][i][:401],sb[key][i][:401])

    def test_fx(self):
        rates,n=aligned(['2023-01-01','2023-01-02'],{'2022-12-31':1.2,'2023-01-02':1.3})
        np.testing.assert_allclose(rates,[1.2,1.3])
        self.assertEqual(n,1)

    def test_execution_and_fees(self):
        nav,orders,_=simulate(['a','b','c'],np.array([1.,4.,8.]),[1,0,0],[0,1,0],.01,0)
        np.testing.assert_allclose(nav,[1000.,1000/1.01,2000*.99/1.01])
        self.assertEqual([o['fill'] for o in orders],['b','c'])

    def test_gap_and_exit(self):
        a,flag=path(0,0,np.array([[10.],[np.nan],[np.nan],[12.]]),np.array([[1],[1],[0],[0]]),3,.05)
        np.testing.assert_allclose(a,[1.,1.,.95,.95])
        self.assertEqual(flag,'estimated exit')

    def test_daily_stop_delay(self):
        results,log,_=limited(list('abcdef'),np.array([20.,20.,18.,17.,20.,20.]),
                         [1]*6,[0]*6,0)
        self.assertEqual(log[0]['closed'],'d')
        self.assertLess(log[0]['net'],-10)
        self.assertFalse(results['openAtEnd'])

    def test_sequential_cash(self):
        deals=read('single_position.csv')
        study=json.loads((OUT/'study.json').read_text())
        cash=1000.
        end=''
        decisions={x['signal']:x for x in read('decisions.csv')}
        self.assertEqual(len(decisions),study['days'])
        calendar=list(decisions)
        self.assertEqual(len(deals),study['sensitivity']['base']['count'])
        for t in deals:
            self.assertLessEqual(end,t['signal'])
            self.assertLess(t['signal'],t['entry'])
            j=calendar.index(t['signal'])
            self.assertEqual(t['entry'],calendar[j+1])
            self.assertEqual(t['exit'],calendar[j+21])
            end=t['exit']
            self.assertLessEqual(float(t['stake']),200)
            row=decisions[t['signal']]
            self.assertEqual(t['listing'],row['listing'])
            self.assertTrue(float(row['vol63'])<=.25 and float(row['m21'])>0 and float(row['m126'])>0)
            cash+=float(row['net20'])*float(t['stake'])
            self.assertAlmostEqual(cash,float(t['balance']),places=3)
        self.assertAlmostEqual(cash,study['sensitivity']['base']['end'],places=2)

    def test_full_curves(self):
        bots=json.loads((OUT/'bots.json').read_text())['results']
        rows=read('bot_curves.csv')
        dates=[r['date'] for r in rows]
        self.assertEqual(dates[0],START)
        self.assertEqual(dates,sorted(set(dates)))
        for key,stats in bots.items():
            v=np.array([float(r[key]) for r in rows])
            self.assertTrue(np.all(np.isfinite(v)&(v>0)))
            self.assertAlmostEqual(np.expm1(np.diff(np.log(v)).mean()*252),stats['cagr'],places=7)
            self.assertAlmostEqual(min(v/np.maximum.accumulate(v)-1),stats['worst'],places=7)
        for order in read('bot_trades.csv'):
            self.assertEqual(dates[dates.index(order['signal'])+1],order['fill'])
            self.assertAlmostEqual(float(order['costGBP']),COST*float(order['notionalGBP']),places=3)


if __name__=='__main__':
    unittest.main(verbosity=2)
