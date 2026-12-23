import unittest
import pandas as pd
from cif_model import features,LIMIT
class ModelDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.panel=features()
    def test_no_holdout_targets(self):
        p=self.panel
        self.assertTrue(p.loc[p.actual.notna(),'target_month'].le(LIMIT).all())
        self.assertTrue(p.loc[p.target_month>LIMIT,'actual'].isna().all())
    def test_trade_lag(self):
        p=self.panel
        self.assertTrue((p.last_month<=p.as_of-2).all())
        self.assertTrue(p.last_age.between(2,6).all())
        self.assertTrue(((p.target_month-p.as_of).map(lambda x:x.n)==p.horizon).all())
