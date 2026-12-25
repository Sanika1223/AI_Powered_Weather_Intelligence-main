import unittest
from datetime import datetime, timedelta
import pandas as pd
from weather.analytics import metrics,rolling,anomalies,week_comparison
from weather.validation import Quality,records,clean
from weather.ingest import aggregate_hours
from weather.config import TZ

class AnalyticsTests(unittest.TestCase):
    def test_errors(self):
        g=pd.DataFrame({'forecast_mm':[5,1,4],'actual_mm':[3,4,4]})
        m=metrics(g)
        self.assertEqual(m['n'],3)
        self.assertAlmostEqual(m['mae'],5/3)
        self.assertAlmostEqual(m['rmse'],(13/3)**.5)
        self.assertAlmostEqual(m['bias'],-1/3)
    def test_missing_pairs(self):
        g=pd.DataFrame({'forecast_mm':[1,None],'actual_mm':[2,5]})
        self.assertEqual(metrics(g)['n'],1)
        self.assertEqual(metrics(g)['bias'],-1)
    def test_rolling_missing_date(self):
        days=pd.date_range('2026-01-01',periods=8).delete(3)
        g=pd.DataFrame({'city':'Pune','valid_date':days,'forecast_mm':1,'actual_mm':0})
        self.assertTrue(rolling(g).mae.isna().all())
    def test_rolling_complete(self):
        g=pd.DataFrame({'city':'Pune','valid_date':pd.date_range('2026-01-01',periods=7),'forecast_mm':3,'actual_mm':2})
        row=rolling(g).iloc[-1]
        self.assertEqual(row['forecast'],21);self.assertEqual(row['actual'],14);self.assertEqual(row['mae'],1)
    def test_anomaly_baseline_excludes_target(self):
        g=pd.DataFrame({'city':'Pune','valid_date':pd.date_range('2026-01-01',periods=31).date,'rain_mm':[0]*30+[20],'temperature_mean':20,'humidity_mean':50})
        out=anomalies(g); self.assertEqual(len(out),1);self.assertEqual(out.iloc[0].baseline,0)
    def test_week_no_missing_days(self):
        g=pd.DataFrame({'city':'Pune','valid_date':pd.date_range('2026-01-01',periods=14).date,'rain_mm':[1]*7+[2]*7})
        self.assertEqual(week_comparison(g,'Pune')['latest'],14)
        self.assertIsNone(week_comparison(g.drop(index=8),'Pune'))

class ValidationTests(unittest.TestCase):
    def test_validation_and_missing(self):
        q=Quality();self.assertIsNone(clean(q,'relative_humidity_2m',101));self.assertIsNone(clean(q,'temperature_2m',None))
        self.assertEqual(q.invalid,1);self.assertEqual(q.missing,1)
        self.assertEqual(clean(q,'rain',0),0)
    def test_duplicate_and_bad_alignment(self):
        q=Quality();items=list(records({'time':['2026-01-01T00:00']*2,'rain':[0,1]},['rain'],q))
        self.assertEqual(len(items),1);self.assertEqual(q.duplicates,1)
        with self.assertRaises(ValueError):list(records({'time':['2026-01-01T00:00'],'rain':[]},['rain'],q))
    def test_partial_day_excluded(self):
        q=Quality(); dt=datetime(2026,1,1,tzinfo=TZ)
        self.assertEqual(list(aggregate_hours([(dt+timedelta(hours=i),[1]) for i in range(23)],['rain'],q)),[])
        self.assertEqual(q.invalid,1)
    def test_valid_complete_day(self):
        q=Quality();dt=datetime(2026,1,1,tzinfo=TZ)
        out=list(aggregate_hours([(dt+timedelta(hours=i),[1]) for i in range(24)],['rain'],q))
        self.assertEqual(sum(out[0][1]['rain']),24)
if __name__=='__main__':unittest.main()
