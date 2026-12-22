import unittest
import datetime as dt
import numpy as np
from research.dynamic_hedge import features, backtest
from research.eia_futures_transfer import align


class ResearchTests(unittest.TestCase):
    def test_causal_features(self):
        x=np.arange(200,dtype=float)+50
        y=1.2*x+2*np.sin(np.arange(200))
        a=features(y,x); y[151:]*=3
        b=features(y,x)
        for aa,bb in zip(a,b):
            np.testing.assert_allclose(aa[:151],bb[:151],equal_nan=True)

    def test_roll_gap_is_not_pnl(self):
        dates=[dt.date(2020,1,19),dt.date(2020,1,22),dt.date(2020,2,1)]
        # Initial delivery spread is 1; next delivery spread is 3.
        # Same-contract spread never changes.
        series=[dict(zip(dates,a)) for a in [[1,1,3],[3,3,5],[0,0,0],[0,0,0]]]
        _,levels,marks,rolls=align(series)
        np.testing.assert_allclose(levels,[42,126,126])
        np.testing.assert_allclose(marks,[0,0,0])
        np.testing.assert_allclose(rolls,[0,1,1])

if __name__=='__main__':
    unittest.main()
