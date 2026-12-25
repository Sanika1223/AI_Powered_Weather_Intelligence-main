"""Real-source climate ETL. Source estimates are never passed off as measured values."""
from datetime import date,timedelta
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from .config import CLIMATE_BASE_START,CLIMATE_BASE_END,CLIMATE_ARCHIVE_LAG,CLIMATE_PREDICTION_DAYS
from .validation import clean,records
from . import db

AIR='https://air-quality-api.open-meteo.com/v1/air-quality'
TRACE='https://api.climatetrace.org/v7'
# Official Climate TRACE /v7/cities searches restricted to IND, matched urban-area names.
AREAS={'Nagpur':('ghs-fua_8952','Nagpur Urban Area'),'Pune':('ghs-fua_7617','Pune Urban Area'),
       'Mumbai':('ghs-fua_7163','Mumbai Urban Area'),'Bangalore':('ghs-fua_9099','Bengaluru Urban Area'),
       'Hyderabad':('ghs-fua_9045','Hyderabad Urban Area')}
AIR_FIELDS=['pm2_5','pm10','us_aqi','nitrogen_dioxide','ozone','carbon_monoxide']
CLIMATE_FIELDS=['temperature_2m_mean','temperature_2m_min','temperature_2m_max','rain_sum','precipitation_sum','relative_humidity_2m_mean']

def air_quality(conn,city,start,q):
    from .ingest import get,store
    d=get(AIR,city,current=','.join(AIR_FIELDS),domains='cams_global')
    c=d['current']; t=q.timestamp(c.get('time'));q.received+=1
    v=[clean(q,k,c.get(k)) for k in AIR_FIELDS]
    if t is None or all(x is None for x in v):raise ValueError('No valid current CAMS model data')
    store(conn,q,'environmental_indicators',['city','valid_at','fetched_at','pm25','pm10','us_aqi','no2','ozone','co'],[(city,t,start,*v)])

def climate_history(conn,city,start,q):
    from .ingest import get,store,ARCHIVE
    end=start.date()-timedelta(days=CLIMATE_ARCHIVE_LAG)
    begin=date(CLIMATE_BASE_START,1,1)
    prior=conn.execute('SELECT min(valid_date) AS low,max(valid_date) AS high,count(*) AS n FROM climate_daily WHERE city=%s',(city,)).fetchone()
    # Repair a date gap by refetching the available range; standard refresh requests only new days.
    if prior['low']==begin and prior['n']==(prior['high']-begin).days+1:
        begin=prior['high']+timedelta(days=1)
    if begin>end:return
    while begin<=end:
        stop=min(end,date(CLIMATE_BASE_END,12,31) if begin.year<=CLIMATE_BASE_END else end)
        d=get(ARCHIVE,city,daily=','.join(CLIMATE_FIELDS),models='era5',start_date=begin.isoformat(),end_date=stop.isoformat())
        batch=[]
        for t,v in records(d['daily'],CLIMATE_FIELDS,q):
            if not begin<=t.date()<=stop: q.invalid+=1;continue
            if all(x is not None for x in v[:3]) and not v[1]<=v[0]<=v[2]:
                q.invalid+=3;v[:3]=[None,None,None]
            batch.append((city,t.date(),start,*v))
        if not batch:raise ValueError('No ERA5 daily archive records')
        expected=(stop-begin).days+1
        if len(batch)!=expected:q.invalid+=abs(expected-len(batch))
        store(conn,q,'climate_daily',['city','valid_date','fetched_at','temperature_mean','temperature_min','temperature_max','rainfall_mm','precipitation_mm','humidity_mean'],batch)
        begin=stop+timedelta(days=1)

def trace_request(area,year):
    with requests.Session() as s:
        s.mount('https://',HTTPAdapter(max_retries=Retry(total=2,backoff_factor=1,status_forcelist=[429,500,502,503,504],allowed_methods=['GET'])))
        r=s.get(TRACE+'/sources/emissions',params={'cityId':area,'year':year,'gas':'co2','sectors':'all_no_forest'},timeout=(8,45))
        # For an unreleased current reporting year, a missing response may be legitimate.
        if r.status_code==404:return None
        r.raise_for_status()
        return r.json()

def parse_emissions(payload,city,year,start,q):
    area,name=AREAS[city]; loc=payload.get('location',{})
    if loc.get('cityId')!=area or loc.get('country')!='IND':raise ValueError('Unexpected emissions geography')
    rows=[];seen=set()
    for group,sector_field in [('totals',False),('sectors',True)]:
        values=payload.get(group,{}).get('timeseries',[])
        if not isinstance(values,list):raise ValueError('Unexpected Climate TRACE schema')
        for x in values:
            q.received+=1
            try:
                if x.get('gas')!='co2' or int(x['year'])!=year:raise ValueError()
                period=date(year,int(x['month']),1)
                if period>=start.date().replace(day=1):raise ValueError()
                sector=x['sector'] if sector_field else '__total__'
                if not sector or (sector_field and sector in ['__total__','forestry-and-land-use']):raise ValueError()
            except (ValueError,KeyError,TypeError):q.invalid+=1;continue
            n=q.number(x.get('emissionsQuantity'),0,1e11)
            if n is None:continue
            k=(period,sector)
            if k in seen:q.duplicates+=1;continue
            seen.add(k)
            rows.append((city,period,sector,start,n,area,name))
    if not any(x[2]=='__total__' for x in rows):return []
    return rows

def emissions(conn,city,start,q):
    from .ingest import store
    area,_=AREAS[city];rows=[]
    for year in range(2021,start.year+1):
        payload=trace_request(area,year)
        if payload is None:
            if year<start.year:raise ValueError(f'Missing historical inventory {year}')
            continue
        parsed=parse_emissions(payload,city,year,start,q)
        if not parsed and year<start.year:raise ValueError(f'No valid historical inventory {year}')
        rows.extend(parsed)
    if not rows:raise ValueError('No published monthly CO2 inventory estimates')
    store(conn,q,'climate_emissions',['city','period','sector','fetched_at','tonnes_co2','area_id','area_name'],rows)

def predictions(conn,city,start,q):
    from .climate_model import fit_predictions
    from .ingest import store
    import pandas as pd
    values=conn.execute('SELECT valid_date,temperature_mean,rainfall_mm,humidity_mean FROM climate_daily WHERE city=%s ORDER BY valid_date',(city,)).fetchall()
    if not values:raise ValueError('Climate archive unavailable')
    history=pd.DataFrame(values)
    for metric in ('temperature_mean','rainfall_mm','humidity_mean'):
        existing=conn.execute('SELECT 1 FROM climate_prediction_runs WHERE city=%s AND metric=%s AND issued_on=%s',(city,metric,start.date())).fetchone()
        if existing:continue
        result=fit_predictions(history,metric,start.date(),CLIMATE_PREDICTION_DAYS)
        m=result['metadata'];q.received+=len(result['forecast'])+1
        store(conn,q,'climate_prediction_runs',['city','metric','issued_on','generated_at','training_end','model','train_n','calibration_n','test_n','test_start','test_end','mae','rmse','bias','baseline_mae','interval_coverage'],
              [(city,metric,start.date(),start,*[m[k] for k in ['training_end','model','train_n','calibration_n','test_n','test_start','test_end','mae','rmse','bias','baseline_mae','interval_coverage']])])
        store(conn,q,'climate_predictions',['city','metric','issued_on','valid_date','predicted','lower_bound','upper_bound','normal','anomaly'],
              [(city,metric,start.date(),r.valid_date.date(),float(r.predicted),float(r.lower_bound),float(r.upper_bound),None if pd.isna(r.normal) else float(r.normal),None if pd.isna(r.anomaly) else float(r.anomaly)) for r in result['forecast'].itertuples()])
