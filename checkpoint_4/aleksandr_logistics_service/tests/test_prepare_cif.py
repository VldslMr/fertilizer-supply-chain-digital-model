import unittest
import pandas as pd
from prepare_cif import prepare

class CIFTests(unittest.TestCase):
    def row(self,**changes):
        row=dict(period='202301',reporterCode=699,partnerCode=682,flowCode='M',cmdCode='310210',netWgt=100000,cifvalue=42000,
                 partner2Code=0,motCode=0,customsCode='C00',aggrLevel=6)
        row.update(changes)
        return row
    def test_correct_units_and_missing(self):
        d=prepare(pd.DataFrame([self.row(),self.row(period='202310',cifvalue=99999)]),'2023-01','2023-01')
        self.assertEqual(len(d),26)
        self.assertEqual(d.cif_usd_t.notna().sum(),1)
        self.assertEqual(d.cif_usd_t.dropna().iloc[0],420)
        self.assertEqual(d.reported.sum(),1)
    def test_no_primary_value_fallback(self):
        d=prepare(pd.DataFrame([self.row(cifvalue=None,primaryValue=42000)]),'2023-01','2023-01')
        self.assertEqual(d.cif_usd_t.notna().sum(),0)
    def test_conflicting_duplicates(self):
        with self.assertRaises(ValueError): prepare(pd.DataFrame([self.row(),self.row(cifvalue=1)]),'2023-01','2023-01')
