"""Synthetic fixtures are test-only; application reads actual PostgreSQL data."""
import unittest
from datetime import date,datetime
import pandas as pd
import numpy as np
from weather.climate_analytics import complete_months,month_to_date,emissions_totals,shared_month,seasons
from weather.climate_model import fit_predictions
from weather.climate_ingest import parse_emissions,AREAS
from weather.validation import Quality
from weather.config import TZ

class ClimateTests(unittest.TestCase):
    def setUp(self):
        days=pd.date_range('1991-01-01','2025-12-31')
        self.history=pd.DataFrame({'city':'Pune','valid_date':days,'temperature_mean':25+4*np.sin(days.dayofyear*2*np.pi/365)+np.where(days.year>2020,1,0),'rainfall_mm':np.where(days.month==7,2.,0.),'humidity_mean':60.})
    def test_monthly_anomaly(self):
        m=complete_months(self.history)
        row=m[m.period==pd.Timestamp('2025-07-01')].iloc[0]
        self.assertAlmostEqual(row.temperature_anomaly,1,places=1)
        self.assertAlmostEqual(row.rainfall_mm,62)
        self.assertAlmostEqual(row.rainfall_deviation,0)
    def test_incomplete_month_not_zero_filled(self):
        h=self.history.drop(self.history[self.history.valid_date=='2025-07-04'].index)
        m=complete_months(h)
        self.assertFalse((m.period==pd.Timestamp('2025-07-01')).any())
    def test_elapsed_days_baseline(self):
        h=self.history[self.history.valid_date<='2025-07-10'].copy()
        x=month_to_date(h,'Pune')
        self.assertEqual(x['rainfall'],20)
        self.assertEqual(x['normal'],20)
    def test_season_completeness(self):
        m=complete_months(self.history)
        s=seasons(m)
        self.assertTrue(len(s))
        self.assertAlmostEqual(s[(s.year==2025)&s.season.str.startswith('Monsoon')].rainfall_mm.iloc[0],62)
    def test_emissions_total_excludes_sector_double_count(self):
        x=pd.DataFrame({'city':['Pune','Pune'],'period':['2025-01-01']*2,'sector':['__total__','power'],'tonnes_co2':[100,10]})
        self.assertEqual(emissions_totals({'emissions':x}).tonnes_co2.sum(),100)
    def test_common_reporting_month(self):
        e=pd.DataFrame({'city':['Pune','Nagpur','Pune'],'period':pd.to_datetime(['2025-01-01','2025-01-01','2025-02-01'])})
        self.assertEqual(shared_month(e,['Pune','Nagpur']).period.iloc[0],pd.Timestamp('2025-01-01'))
    def test_api_validation(self):
        area,_=AREAS['Pune'];base={'year':2025,'month':1,'gas':'co2','emissionsQuantity':100.}
        p={'location':{'cityId':area,'country':'IND'},'totals':{'timeseries':[base,dict(base),dict(base,month=2,emissionsQuantity=None)]},'sectors':{'timeseries':[dict(base,sector='power',emissionsQuantity=25)]}}
        q=Quality();rows=parse_emissions(p,'Pune',2025,datetime(2026,1,1,tzinfo=TZ),q)
        self.assertEqual(len(rows),2);self.assertEqual(q.duplicates,1);self.assertEqual(q.missing,1)
        self.assertEqual(rows[0][4],100)
    def test_ridge_time_order_and_bounds(self):
        for metric in ['temperature_mean','rainfall_mm','humidity_mean']:
            r=fit_predictions(self.history,metric,date(2026,1,7),90);p=r['forecast'];m=r['metadata']
            self.assertEqual(len(p),90);self.assertEqual(p.valid_date.min(),pd.Timestamp('2026-01-08'))
            self.assertTrue((p.lower_bound<=p.predicted).all());self.assertTrue((p.predicted<=p.upper_bound).all())
            self.assertGreaterEqual(m['test_n'],330);self.assertLessEqual(m['interval_coverage'],1);self.assertGreaterEqual(m['mae'],0)
            if metric=='rainfall_mm':self.assertTrue((p.lower_bound>=0).all())
            if metric=='humidity_mean':self.assertTrue((p.upper_bound<=100).all())
    def test_short_series_not_projected(self):
        with self.assertRaises(ValueError):fit_predictions(self.history.tail(30),'temperature_mean',date(2026,1,7),90)
if __name__=='__main__':unittest.main()
