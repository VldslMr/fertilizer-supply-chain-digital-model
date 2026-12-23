import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import pandas as pd
from download_cif import validate_response,download,query

ROW=dict(period='202301',reporterCode=699,partnerCode=682,flowCode='M',cmdCode='310210',netWgt=200000,cifvalue=84000,
         customsCode='C00',motCode=0,partner2Code=0,aggrLevel=None)

class DownloadTests(TestCase):
    def test_validate(self):
        self.assertEqual(validate_response({'data':[ROW],'count':1},'202301'),[ROW])
        self.assertEqual(validate_response({'data':[],'count':0},'202301'),[])
        with self.assertRaises(ValueError): validate_response({'data':[ROW],'count':2},'202301')
        with self.assertRaises(ValueError): validate_response({'data':[ROW],'count':1},'202302')
    def test_resume_and_partial(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            with patch('download_cif.fetch',return_value=[ROW]) as fetch:
                status=download(p,'2023-01','2023-02',max_months=1)
                self.assertEqual(fetch.call_count,1)
                self.assertFalse(status['all_downloaded'])
                self.assertEqual(status['valid_cif_rows'],1)
            with patch('download_cif.fetch',return_value=[]) as fetch:
                status=download(p,'2023-01','2023-02')
                self.assertEqual(fetch.call_count,1)
                self.assertTrue(status['all_downloaded'])
            panel=pd.read_csv(p/'route_cif_pretest.csv')
            self.assertEqual(len(panel),52)
            self.assertEqual(panel.cif_usd_t.dropna().tolist(),[420.0])
            self.assertEqual(panel.api_month_downloaded.sum(),52)
    def test_holdout(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError): download(d,'2023-09','2023-10')
