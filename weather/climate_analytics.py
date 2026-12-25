"""Comparable period calculations; missing data are not zero-filled."""
import calendar
import numpy as np
import pandas as pd
from .config import CITIES,CLIMATE_BASE_START,CLIMATE_BASE_END,now
from .climate_model import calendar_normals,METRICS
from .analytics import current_fresh
MONTHLY_COLUMNS=['city','period','temperature_mean','rainfall_mm','humidity_mean','temperature_normal','rainfall_normal','temperature_anomaly','rainfall_deviation','rainfall_deviation_pct']
def frame(data,key,columns=()):
    return data.get(key,pd.DataFrame(columns=columns)).copy()

def climate_daily(data):
    h=frame(data,'climate',['city','valid_date','temperature_mean','rainfall_mm','humidity_mean'])
    h['valid_date']=pd.to_datetime(h.valid_date)
    return h

def complete_months(history):
    if history.empty:return pd.DataFrame(columns=MONTHLY_COLUMNS)
    h=history.copy();h['valid_date']=pd.to_datetime(h.valid_date)
    h['period']=h.valid_date.dt.to_period('M').dt.to_timestamp()
    m=h.groupby(['city','period']).agg(temperature_mean=('temperature_mean','mean'),rainfall_mm=('rainfall_mm','sum'),humidity_mean=('humidity_mean','mean'),n=('valid_date','nunique'),tn=('temperature_mean','count'),rn=('rainfall_mm','count'),hn=('humidity_mean','count')).reset_index()
    n=m.period.dt.days_in_month
    m=m[(m.n==n)&(m.tn==n)&(m.rn==n)].copy()
    m.loc[m.hn!=m.period.dt.days_in_month,'humidity_mean']=np.nan
    m['month']=m.period.dt.month
    ref=m[m.period.dt.year.between(CLIMATE_BASE_START,CLIMATE_BASE_END)]
    b=ref.groupby(['city','month']).agg(temperature_normal=('temperature_mean','mean'),rainfall_normal=('rainfall_mm','mean'),years=('period','nunique')).reset_index()
    b=b[b.years>=25].drop(columns='years')
    m=m.merge(b,on=['city','month'],how='left')
    m['temperature_anomaly']=m.temperature_mean-m.temperature_normal
    m['rainfall_deviation']=m.rainfall_mm-m.rainfall_normal
    m['rainfall_deviation_pct']=np.where(m.rainfall_normal>0,m.rainfall_deviation/m.rainfall_normal*100,np.nan)
    return m[MONTHLY_COLUMNS]

def shared_month(m,required=None):
    required=set(required or CITIES)
    if m.empty:return m
    for date,g in m.sort_values('period',ascending=False).groupby('period',sort=False):
        if required<=set(g.city):return g[g.city.isin(required)]
    return m.iloc[0:0]

def month_to_date(h,city):
    g=h[h.city==city].copy()
    if g.empty:return None
    end=g.valid_date.max();start=end.replace(day=1);cur=g[(g.valid_date>=start)&(g.valid_date<=end)]
    if len(cur)!=end.day or cur.rainfall_mm.isna().any():return None
    # Baseline uses exactly the same elapsed local-calendar days for each baseline year.
    ref=g[g.valid_date.dt.year.between(CLIMATE_BASE_START,CLIMATE_BASE_END)&(g.valid_date.dt.month==end.month)&(g.valid_date.dt.day<=end.day)]
    y=ref.groupby(ref.valid_date.dt.year).rainfall_mm.agg(['sum','count'])
    y=y[y['count']==end.day]
    if len(y)<25:return None
    value=float(cur.rainfall_mm.sum());normal=float(y['sum'].mean())
    return {'start':start.date(),'end':end.date(),'rainfall':value,'normal':normal,'deviation':value-normal,'years':len(y)}

def seasons(m):
    if m.empty:return pd.DataFrame(columns=['city','year','season','temperature_mean','rainfall_mm'])
    g=m.copy();g['year']=g.period.dt.year
    g['season']=g.period.dt.month.map(lambda x:'Winter (Jan–Feb)' if x<=2 else 'Pre-monsoon (Mar–May)' if x<=5 else 'Monsoon (Jun–Sep)' if x<=9 else 'Post-monsoon (Oct–Dec)')
    g['days']=g.period.dt.days_in_month;g['temp_days']=g.temperature_mean*g.days
    a=g.groupby(['city','year','season']).agg(rainfall_mm=('rainfall_mm','sum'),temp_days=('temp_days','sum'),days=('days','sum'),n=('period','nunique')).reset_index()
    a=a[a.n==a.season.map({'Winter (Jan–Feb)':2,'Pre-monsoon (Mar–May)':3,'Monsoon (Jun–Sep)':4,'Post-monsoon (Oct–Dec)':3})].copy()
    a['temperature_mean']=a.temp_days/a.days
    return a

def annual_hot_frequency(h):
    rows=[]
    for city,g in h.groupby('city'):
        g=g.copy();n=calendar_normals(g,'temperature_mean')
        g['normal']=g.valid_date.dt.strftime('%m-%d').map(n);g['deviation']=g.temperature_mean-g.normal
        for year,y in g.dropna(subset=['deviation']).groupby(g.valid_date.dt.year):
            expected=366 if calendar.isleap(year) else 365
            if len(y)<expected-8:continue # excludes incomplete recent year
            rows.append((city,year,len(y),int((y.deviation>=2).sum()),100*(y.deviation>=2).mean()))
    return pd.DataFrame(rows,columns=['city','year','valid_days','hot_days','hot_day_pct'])

def weekly_reference(h):
    if h.empty:return pd.DataFrame(columns=['city','week_end','temperature_change','rainfall_change'])
    end=h.groupby('city').valid_date.max().min() # common reference cutoff
    rows=[]
    for city,g in h.groupby('city'):
        a=g[(g.valid_date>end-pd.Timedelta(days=7))&(g.valid_date<=end)];b=g[(g.valid_date>end-pd.Timedelta(days=14))&(g.valid_date<=end-pd.Timedelta(days=7))]
        if len(a)==len(b)==7 and not a[['temperature_mean','rainfall_mm']].isna().any().any() and not b[['temperature_mean','rainfall_mm']].isna().any().any():
            rows.append((city,end.date(),float(a.temperature_mean.mean()-b.temperature_mean.mean()),float(a.rainfall_mm.sum()-b.rainfall_mm.sum())))
    return pd.DataFrame(rows,columns=['city','week_end','temperature_change','rainfall_change'])

def emissions_totals(data):
    e=frame(data,'emissions',['city','period','sector','tonnes_co2'])
    e=e[e.sector=='__total__'].copy();e['period']=pd.to_datetime(e.period);return e
def fresh_air(data):
    e=frame(data,'environment',['city','valid_at','pm25','pm10','us_aqi'])
    if e.empty:return e
    t=pd.to_datetime(e.valid_at,utc=True)
    return e[(pd.Timestamp.now(tz='UTC')-t<=pd.Timedelta(hours=3))&(t<=pd.Timestamp.now(tz='UTC')+pd.Timedelta(minutes=15))]
def emissions_change(e,city,period):
    g=e[e.city==city].set_index('period').tonnes_co2
    p=pd.Timestamp(period);p0=p-pd.DateOffset(years=1)
    if p not in g.index or p0 not in g.index or g[p0]<=0:return None
    return 100*(g[p]-g[p0])/g[p0]

def summary(data):
    h=climate_daily(data);m=complete_months(h);latest=shared_month(m);air=fresh_air(data);e=emissions_totals(data);em=shared_month(e)
    lines=[]
    current=current_fresh(data['current'])
    if not current.empty and current.temperature.notna().any():
        r=current.dropna(subset=['temperature']).sort_values('temperature',ascending=False).iloc[0]
        lines.append(f'{r.city} is the warmest of {current.temperature.notna().sum()} fresh model readings at {r.temperature:.1f}°C.')
    if not latest.empty:
        g=latest.dropna(subset=['temperature_anomaly']);r=g.loc[g.temperature_anomaly.idxmax()] if len(g) else None
        if r is not None:lines.append(f'{r.city} had the highest temperature anomaly in {r.period:%B %Y}: {r.temperature_anomaly:+.2f}°C versus the 1991–2020 same-month ERA5 normal.')
        g=latest.dropna(subset=['rainfall_deviation'])
        if len(g):
            r=g.loc[g.rainfall_deviation.abs().idxmax()];lines.append(f'{r.city} had the largest absolute rainfall deviation in {r.period:%B %Y}: {r.rainfall_deviation:+.1f} mm vs its same-month normal.')
    if len(air) and air.pm25.notna().any():
        r=air.dropna(subset=['pm25']).sort_values('pm25',ascending=False).iloc[0]
        lines.append(f'{r.city} has the highest fresh CAMS PM2.5 estimate among {air.pm25.notna().sum()} available cities: {r.pm25:.1f} µg/m³.')
    if len(em):
        r=em.loc[em.tonnes_co2.idxmax()];chg=emissions_change(e,r.city,r.period)
        message=f'{r.city} Urban Area has the highest reported CO₂ estimate in the common month {r.period:%B %Y}: {r.tonnes_co2/1e6:.2f} Mt CO₂ (Climate TRACE, excluding forestry/land use)'
        # Name uses Bengaluru provider when available.
        if 'area_name' in r.index:message=message.replace(r.city+' Urban Area',r.area_name)
        if chg is not None:message+=f', {chg:+.1f}% year-on-year'
        lines.append(message+'.')
    return lines[:5] or ['Climate data are not yet available. Run the integrated ingestion worker.']
