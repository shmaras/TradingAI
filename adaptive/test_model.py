import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from model import *

class Tests(unittest.TestCase):
    def test_gap(self):
        from forward import catchup
        s=initial()
        s.update(day='a',queue={'A':90})
        prices={('A',d):v for d,v in zip('abcd',[1,5,6,6])}
        log=catchup(s,list('abcd'),prices,lambda d:1,{'B':80},True)
        self.assertEqual([len(v['orders']) for v in log],[1,0,0])
        self.assertAlmostEqual(s['nav'],910+108/1.0025)
        self.assertEqual(s['queue'],{'B':80})

    def test_missing_mark(self):
        from forward import catchup
        s=initial()
        s.update(day='a',queue={'A':90})
        with self.assertRaises(KeyError):catchup(s,['a','b'],{},lambda d:1,{},True)
    def test_delay(self):
        s=initial()
        step(s,{},set(),{'A':100},True,'a')
        self.assertFalse(s['book'])
        step(s,{}, {'A'},{},True,'b')
        self.assertLess(s['nav'],1000)
        self.assertAlmostEqual(s['cash'],900)
        step(s,{'A':.85},{'A'},{},True,'c')
        self.assertEqual(s['queue'],{})
        step(s,{'A':1},{'A'},{},True,'d')
        self.assertFalse(s['book'])

    def test_freeze(self):
        s=initial()
        s['queue']={'A':100}
        step(s,{}, {'A'},{},True,'a')
        step(s,{'A':.6},{'A'},{},True,'b')
        self.assertTrue(s['halt'])
        step(s,{'A':1},{'A'},{'B':100},True,'c')
        self.assertFalse(s['book'])
        self.assertFalse(s['queue'])

    def test_filter(self):
        self.assertFalse(trend(list(range(300)),.49))
        self.assertFalse(trend(list(reversed(range(300))),.8))
        self.assertTrue(trend(list(range(300)),.51))
        self.assertLess(size(.5),size(.2))
        self.assertLessEqual(size(.001),100)

if __name__=='__main__':unittest.main()
