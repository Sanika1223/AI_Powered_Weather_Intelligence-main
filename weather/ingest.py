from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from collections import defaultdict
import argparse
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from . import db
from .config import CITIES,now,HISTORY_DAYS,TZ,REFRESH_MINUTES,EMISSIONS_REFRESH_DAYS
from .validation import Quality,clean,records

FORECAST='https://api.open-meteo.com/v1/forecast'
ARCHIVE='https://archive-api.open-meteo.com/v1/archive'
PREVIOUS='https://previous-runs-api.open-meteo.com/v1/forecast'
CURRENT=['temperature_2m','relative_humidity_2m','apparent_temperature','weather_code','cloud_cover','pressure_msl','wind_speed_10m','wind_direction_10m','visibility','uv_index']
HOURLY=['temperature_2m','weather_code','precipitation_probability']
DAILY=['temperature_2m_max','temperature_2m_min','weather_code','rain_sum','precipitation_probability_max','uv_index_max','sunrise','sunset']
HIST=['temperature_2m','relative_humidity_2m','rain','wind_speed_10m']
def get(url,city,**params):
    lat,lon=CITIES[city]
    with requests.Session() as s:
        s.mount('https://',HTTPAdapter(max_retries=Retry(total=2,backoff_factor=1,status_forcelist=[429,500,502,503,504],allowed_methods=['GET'])))
        r=s.get(url,params={'latitude':lat,'longitude':lon,'timezone':'Asia/Kolkata',**params},timeout=(8,45))
        r.raise_for_status(); data=r.json()
        if data.get('error'): raise ValueError(data.get('reason','API error'))
        return data

def store(conn,q,table,cols,rows):
    n=db.write(conn,table,cols,rows); q.written+=n; q.skipped+=len(rows)-n

def live(conn,city,start,q):
    d=get(FORECAST,city,current=','.join(CURRENT),hourly=','.join(HOURLY),daily=','.join(DAILY),forecast_days=7)
    c=d['current']; t=q.timestamp(c.get('time')); q.received+=1
    if not t: raise ValueError('Invalid current time')
    cv=[clean(q,k,c.get(k)) for k in CURRENT]
    if cv[0] is None: raise ValueError('No valid current temperature')
    store(conn,q,'current_weather',['city','valid_at','fetched_at','temperature','humidity','feels_like','weather_code','cloud_cover','pressure','wind_speed','wind_direction','visibility','uv_index'],[(city,t,start,*cv)])
    hr=[(city,start,t,*v) for t,v in records(d['hourly'],HOURLY,q)]
    if not hr: raise ValueError('No hourly forecast rows')
    store(conn,q,'hourly_forecast',['city','fetched_at','valid_at','temperature','weather_code','rain_probability'],hr)
    dr=[]
    for t,v in records(d['daily'],DAILY,q):
        if v[0] is not None and v[1] is not None and v[0]<v[1]:
            q.invalid+=2; v[0]=v[1]=None
        dr.append((city,start,t.date(),*v))
    if not dr: raise ValueError('No daily forecast rows')
    store(conn,q,'daily_forecast',['city','fetched_at','valid_date','temperature_max','temperature_min','weather_code','rain_mm','rain_probability','uv_index','sunrise','sunset'],dr)

def aggregate_hours(items,variables,q):
    days=defaultdict(dict)
    for t,vals in items: days[t.date()][t.hour]=vals
    for date,hours in sorted(days.items()):
        if set(hours)!=set(range(24)):
            q.invalid+=1; continue # never compare incomplete daily totals
        cols=list(zip(*(hours[h] for h in range(24))))
        yield date,{k:list(v) if all(n is not None for n in v) else None for k,v in zip(variables,cols)}

def history(conn,city,start,q):
    # ERA5 is a model-based reanalysis reference; lag avoids incomplete current days.
    end=start.date()-timedelta(days=6); begin=end-timedelta(days=HISTORY_DAYS-1)
    d=get(ARCHIVE,city,hourly=','.join(HIST),models='era5',start_date=begin.isoformat(),end_date=end.isoformat())
    items=records(d['hourly'],HIST,q)
    rows=[]
    for day,vals in aggregate_hours(items,HIST,q):
        t,h,r,w=(vals[k] for k in HIST)
        rows.append((city,day,start,sum(t)/24 if t else None,max(t) if t else None,min(t) if t else None,sum(h)/24 if h else None,sum(r) if r else None,sum(w)/24 if w else None))
    if not rows: raise ValueError('No complete archive days')
    store(conn,q,'historical_daily',['city','valid_date','fetched_at','temperature_mean','temperature_max','temperature_min','humidity_mean','rain_mm','wind_mean'],rows)
def previous(conn,city,start,q):
    # Previous Runs API is fixed 24-hour lead, not today's forecast passed off as historical.
    vs=['rain_previous_day1']
    d=get(PREVIOUS,city,hourly=vs[0],past_days=min(92,HISTORY_DAYS+6),forecast_days=1)
    rows=[]
    for day,vals in aggregate_hours(records(d['hourly'],vs,q),vs,q):
        r=vals[vs[0]]
        if day<start.date() and r is not None: rows.append((city,day,24,start,sum(r)))
    if not rows: raise ValueError('No complete archived forecast days')
    store(conn,q,'archived_forecast_daily',['city','valid_date','lead_hours','fetched_at','rain_mm'],rows)

def job(city,source,handler):
    start=now(); q=Quality(); message=''
    try:
        with db.connect() as conn: handler(conn,city,start,q)
        status='partial' if q.invalid or q.missing or q.duplicates else 'success'
        # A partially valid ingestion remains available but marked in the audit.
        if q.missing or q.invalid: message='Invalid/missing fields retained as NULL; incomplete daily totals excluded.'
    except Exception as e:
        status='failed'; message=f'{type(e).__name__}: {str(e)[:220]}'; q.written=0; q.skipped=0
    with db.connect() as conn:
        conn.execute('''INSERT INTO pipeline_runs(city,source,started_at,finished_at,status,rows_received,rows_written,missing_fields,invalid_fields,duplicates,skipped_existing,message)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',(city,source,start,now(),status,q.received,q.written,q.missing,q.invalid,q.duplicates,q.skipped,message))
    return f'{city} | {source} | {status} | {q.written} rows | {message}'

def refresh(full=False):
    db.init()
    # advisory lock prevents simultaneous worker/manual ingestion, across processes
    with db.connect() as lock:
        if not lock.execute('SELECT pg_try_advisory_lock(830218) AS acquired').fetchone()['acquired']:
            return ['Refresh already running; try again later.']
        try:
            from .climate_ingest import air_quality,climate_history,emissions,predictions
            tasks=[(c,'live',live) for c in CITIES]+[(c,'air_quality',air_quality) for c in CITIES]
            for c in CITIES:
                for source,handler in [('archive',history),('previous_runs',previous),('climate_archive',climate_history),('climate_emissions',emissions)]:
                    with db.connect() as conn:
                        last=conn.execute("SELECT max(finished_at) AS t FROM pipeline_runs WHERE city=%s AND source=%s AND status IN ('success','partial')",(c,source)).fetchone()['t']
                    due=EMISSIONS_REFRESH_DAYS if source=='climate_emissions' else 1
                    if full or last is None or (now().date()-last.astimezone(TZ).date()).days>=due: tasks.append((c,source,handler))
            with ThreadPoolExecutor(max_workers=5) as pool:
                results=list(pool.map(lambda a: job(*a),tasks))
            model_tasks=[]
            for c in CITIES:
                last=db.latest_success(c,'climate_predictions')
                if full or last is None or last.astimezone(TZ).date()<now().date():model_tasks.append((c,'climate_predictions',predictions))
            with ThreadPoolExecutor(max_workers=2) as pool:
                results.extend(pool.map(lambda a: job(*a),model_tasks))
            return results
        finally: lock.execute('SELECT pg_advisory_unlock(830218)')

def main():
    p=argparse.ArgumentParser(); p.add_argument('--full',action='store_true'); p.add_argument('--schedule',action='store_true'); a=p.parse_args()
    for result in refresh(a.full): print(result,flush=True)
    if a.schedule:
        from apscheduler.schedulers.blocking import BlockingScheduler
        s=BlockingScheduler(timezone=TZ)
        s.add_job(lambda:print('\n'.join(refresh()),flush=True),'interval',minutes=REFRESH_MINUTES,max_instances=1,coalesce=True)
        s.start()
if __name__=='__main__': main()
