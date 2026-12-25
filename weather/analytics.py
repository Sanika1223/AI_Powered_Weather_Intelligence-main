import numpy as np
import pandas as pd
from .config import CITIES,TZ,now
def available(value):
    return value is not None and not pd.isna(value)
def fmt(value,unit='',digits=1):
    return f'{float(value):.{digits}f}{unit}' if available(value) else '—'
def weather(code):
    if not available(code): return ('Unavailable','·')
    code=int(code)
    if code==0: return ('Clear sky','☀️')
    if code==1: return ('Mainly clear','🌤️')
    if code==2: return ('Partly cloudy','⛅')
    if code==3: return ('Overcast','☁️')
    if code in (45,48): return ('Fog','🌫️')
    if code in (51,53,55,56,57): return ('Drizzle','🌦️')
    if code in (61,63,65,66,67,80,81,82): return ('Rain','🌧️')
    if code in (71,73,75,77,85,86): return ('Snow','🌨️')
    if code in (95,96,99): return ('Thunderstorm','⛈️')
    return ('Unavailable','·')
def direction(value):
    if not available(value): return '—'
    return ['N','NE','E','SE','S','SW','W','NW'][round(float(value)/45)%8]
def localtime(value,pattern='%d %b, %H:%M'):
    if not available(value): return '—'
    t=pd.Timestamp(value)
    if t.tzinfo is None: t=t.tz_localize(TZ)
    return t.tz_convert(TZ).strftime(pattern)
def metrics(errors):
    """Forecast minus reference; each pair is a city-day; positive bias is overforecast."""
    e=errors.dropna(subset=['forecast_mm','actual_mm'])
    if e.empty: return {'n':0,'mae':None,'rmse':None,'bias':None}
    diff=e.forecast_mm-e.actual_mm
    return {'n':len(diff),'mae':float(diff.abs().mean()),'rmse':float(np.sqrt((diff**2).mean())),'bias':float(diff.mean())}
def by_city(errors):
    return pd.DataFrame([{'city':c,**metrics(g)} for c,g in errors.groupby('city')],columns=['city','n','mae','rmse','bias'])
def rolling(errors):
    rows=[]
    for city,g in errors.groupby('city'):
        # calendar-day rolling window; show only seven valid consecutive days
        g=g.copy(); g.index=pd.to_datetime(g.valid_date); g=g.sort_index().asfreq('D')
        diff=g.forecast_mm-g.actual_mm
        out=pd.DataFrame({'city':city,'date':g.index,'forecast':g.forecast_mm.rolling(7,min_periods=7).sum().values,
        'actual':g.actual_mm.rolling(7,min_periods=7).sum().values,'mae':diff.abs().rolling(7,min_periods=7).mean().values,
        'rmse':np.sqrt((diff**2).rolling(7,min_periods=7).mean()).values,'bias':diff.rolling(7,min_periods=7).mean().values})
        rows.append(out)
    return pd.concat(rows,ignore_index=True) if rows else pd.DataFrame(columns=['city','date','forecast','actual','mae','rmse','bias'])
def anomalies(history):
    """Prior 30 calendar days, minimum 21 values; one-sided rainfall, two-sided temp/humidity."""
    rows=[]
    for city,g in history.groupby('city'):
        g=g.copy(); g['date']=pd.to_datetime(g.valid_date); g=g.sort_values('date')
        for idx,row in g.iterrows():
            baseline=g[(g.date<row.date)&(g.date>=row.date-pd.Timedelta(days=30))]
            for col,label,floor in [('rain_mm','Rainfall',2.0),('temperature_mean','Temperature',2.0),('humidity_mean','Humidity',10.0)]:
                x=baseline[col].dropna(); val=row[col]
                if len(x)<21 or not available(val): continue
                median=float(x.median()); mad=float((x-median).abs().median())
                # robust standard deviation; floor handles dry/constant baseline.
                threshold=max(3*1.4826*mad,floor)
                delta=float(val-median)
                if (delta>threshold if col=='rain_mm' else abs(delta)>threshold):
                    rows.append({'city':city,'date':row.date.date(),'metric':label,'value':float(val),'baseline':median,'deviation':delta,'threshold':threshold,'unit':{'Rainfall':'mm','Temperature':'°C','Humidity':'pp'}[label],'baseline_n':len(x)})
    return pd.DataFrame(rows,columns=['city','date','metric','value','baseline','deviation','threshold','unit','baseline_n'])
def current_fresh(current):
    if current.empty:return current
    t=pd.to_datetime(current.valid_at,utc=True); return current[(pd.Timestamp.now(tz='UTC')-t)<=pd.Timedelta(hours=3)]
def latest_history(history,cities=None):
    g=history if cities is None else history[history.city.isin(cities)]
    if g.empty:return g
    end=pd.to_datetime(g.valid_date).max()
    return g[pd.to_datetime(g.valid_date)>=end-pd.Timedelta(days=6)]
def week_comparison(history,city):
    g=history[history.city==city].copy()
    if g.empty:return None
    g['date']=pd.to_datetime(g.valid_date); end=g.date.max()
    a=g[(g.date>end-pd.Timedelta(days=7))&g.rain_mm.notna()]
    b=g[(g.date>end-pd.Timedelta(days=14))&(g.date<=end-pd.Timedelta(days=7))&g.rain_mm.notna()]
    if len(a)!=7 or len(b)!=7:return None
    return {'latest':float(a.rain_mm.sum()),'prior':float(b.rain_mm.sum()),'end':end.date()}
def executive(data):
    messages=[]
    current=current_fresh(data['current']).dropna(subset=['temperature'])
    if not current.empty:
        hi=current.loc[current.temperature.idxmax()]; lo=current.loc[current.temperature.idxmin()]
        messages.append(f"Among {len(current)} cities with fresh readings, {hi.city} is warmest ({fmt(hi.temperature,'°C')}) and {lo.city} coolest ({fmt(lo.temperature,'°C')}).")
        h=current.dropna(subset=['humidity'])
        if len(h):
            top=h.loc[h.humidity.idxmax()]; messages.append(f"{top.city} has the highest current humidity ({fmt(top.humidity,'%',0)}).")
    else:messages.append('No fresh current readings are available; refresh the pipeline.')
    hist=latest_history(data['history'])
    if not hist.empty:
        totals=hist.groupby('city').rain_mm.agg(['sum','count']); totals=totals[totals['count']==7]
        if len(totals):
            peak=totals['sum'].max(); end=pd.to_datetime(hist.valid_date).max().date()
            leaders=totals.index[np.isclose(totals['sum'],peak)].tolist()
            if np.isclose(peak,0):
                messages.append(f"All {len(totals)} cities with complete rain records had 0.0 mm in the seven reference days ending {end}.")
            else:
                messages.append(f"In the seven complete reference days ending {end}, {', '.join(leaders)} had the highest rain total ({peak:.1f} mm).")
    e=data['errors']; m=metrics(e)
    if m['n']:
        messages.append(f"24-hour lead rainfall verification: MAE {m['mae']:.2f} mm, RMSE {m['rmse']:.2f} mm, signed bias {m['bias']:+.2f} mm over {m['n']} matched city-days ({e.valid_date.min()}–{e.valid_date.max()}).")
    else:messages.append('Forecast error metrics are pending matched forecast and reference dates.')
    return messages
