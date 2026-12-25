"""Intent routing only; every answer is assembled from database-backed calculations."""
import os,re,json
import requests
from .analytics import *
from .climate_assistant import CLIMATE_INTENTS,climate_route,climate_answer
INTENTS=['today','hottest','humidity','compare','rainfall','anomaly','accuracy','heavy_rain','changes','unknown']+CLIMATE_INTENTS
def route(q):
    text=q.lower()
    cities=[c for c in CITIES if c.lower() in text or (c=='Bangalore' and 'bengaluru' in text)]
    climate_intent=climate_route(q,cities)
    if climate_intent:return climate_intent,cities
    if any(w in text for w in ('accur','mae','rmse','bias','forecast error')): return 'accuracy',cities
    if 'compare' in text or len(cities)>1:return 'compare',cities
    if any(w in text for w in ('unusual','anomal','why','higher than expected')):return ('rainfall' if 'rain' in text else 'anomaly'),cities
    if any(w in text for w in ('heavy rain','coming days','expect rain','rain forecast')):return 'heavy_rain',cities
    if 'hottest' in text or 'warmest' in text or 'highest temperature' in text:return 'hottest',cities
    if 'humidity' in text or 'humid' in text:return 'humidity',cities
    if 'week' in text or 'change' in text:return 'changes',cities
    if 'rain' in text:return 'rainfall',cities
    if 'today' in text or 'weather' in text or 'happening' in text or cities:return 'today',cities
    return 'unknown',cities
def smart_route(question):
    # Gemini is optional; it never receives metrics and never authors factual answers.
    key=os.getenv('GEMINI_API_KEY')
    if key:
        model=os.getenv('GEMINI_MODEL','gemini-2.5-flash')
        if re.fullmatch(r'[a-zA-Z0-9._-]+',model):
            try:
                prompt=f"Return JSON only: intent from {INTENTS}, cities list drawn only from {list(CITIES)}. Classify the user's weather question; never answer it. Question: {question[:500]}"
                r=requests.post(f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',headers={'x-goog-api-key':key},json={'contents':[{'parts':[{'text':prompt}]}],'generationConfig':{'responseMimeType':'application/json','temperature':0}},timeout=12)
                r.raise_for_status(); obj=json.loads(r.json()['candidates'][0]['content']['parts'][0]['text'])
                if obj['intent'] in INTENTS and isinstance(obj['cities'],list) and all(c in CITIES for c in obj['cities']):return obj['intent'],obj['cities']
            except Exception:pass
    return route(question)
def answer(question,data,selected_city='Pune',use_ai=True):
    intent,cities=smart_route(question) if use_ai else route(question)
    if intent in CLIMATE_INTENTS:return climate_answer(intent,question,data,cities,selected_city)
    c=current_fresh(data['current']); h=data['history']; e=data['errors']; d=data['daily']; a=anomalies(h)
    scoped=c[c.city.isin(cities)] if cities else c
    focus=cities or ([selected_city] if intent in ('rainfall','anomaly') else list(CITIES))
    if intent in ('hottest','humidity'):
        col='temperature' if intent=='hottest' else 'humidity'
        valid=scoped.dropna(subset=[col])
        if valid.empty:return 'No fresh readings are available for this comparison.'
        r=valid.loc[valid[col].idxmax()]
        return f"{r.city} has the highest {'temperature' if col=='temperature' else 'humidity'} among {len(valid)} cities with fresh data: {fmt(r[col],'°C' if col=='temperature' else '%')}. Valid at {localtime(r.valid_at)} IST."
    if intent=='compare' or (intent=='today' and cities):
        names=cities or [selected_city]
        lines=[]
        for city in names:
            g=c[c.city==city]
            if g.empty:lines.append(f'- {city}: no fresh reading.');continue
            r=g.iloc[0]
            lines.append(f"- {city}: {fmt(r.temperature,'°C')}, {fmt(r.humidity,'%')} humidity, {weather(r.weather_code)[0]}, wind {fmt(r.wind_speed,' km/h')}. Valid {localtime(r.valid_at)} IST.")
        return '\n'.join(lines)
    if intent=='accuracy':
        g=e[e.city.isin(focus)]; m=metrics(g)
        if not m['n']:return 'No matching historical 24-hour forecasts and ERA5 reference days are available yet.'
        return f"From {g.valid_date.min()} to {g.valid_date.max()}, across {m['n']} matched city-days, rainfall MAE was {m['mae']:.2f} mm; RMSE {m['rmse']:.2f} mm; bias {m['bias']:+.2f} mm. Positive bias means overforecasting; negative means underforecasting. The verification reference is ERA5 reanalysis, not station observations."
    if intent in ('rainfall','changes'):
        lines=[]
        for city in focus:
            w=week_comparison(h,city)
            if w:lines.append(f"- {city}: {w['latest']:.1f} mm in seven reference days ending {w['end']}, versus {w['prior']:.1f} mm in the prior seven ({w['latest']-w['prior']:+.1f} mm change).")
        if not lines:return 'Two complete seven-day reference periods are not available yet.'
        if intent=='rainfall' and not h.empty:
            last=pd.to_datetime(h[h.city.isin(focus)].valid_date).max()
            if pd.notna(last):
                flags=a[(a.city.isin(focus))&(a.metric=='Rainfall')&(pd.to_datetime(a.date)>=last-pd.Timedelta(days=6))]
                for r in flags.tail(5).itertuples():
                    lines.append(f"- Statistical flag: {r.city} on {r.date}, {r.value:.1f} mm vs a prior 30-day median of {r.baseline:.1f} mm.")
        return '\n'.join(lines)+"\n\nThese data identify changes, but cannot establish meteorological causes. ERA5 may be delayed by six days." 
    if intent=='anomaly':
        g=a[a.city.isin(focus)]
        if not h.empty:
            end=pd.to_datetime(h.valid_date).max().date()
            from datetime import timedelta
            g=g[g.date>=end-timedelta(days=6)]
        if g.empty:return 'No anomalies were flagged in the latest reference week, or there is insufficient baseline coverage. This is not a guarantee of normal conditions.'
        return '\n'.join(f"- {r.city}, {r.date}: {r.metric} {r.value:.1f} {r.unit}, prior 30-day median {r.baseline:.1f}; deviation {r.deviation:+.1f}." for r in g.tail(8).itertuples())+'\n\nThese are statistical flags, not explanations of physical causes.'
    if intent=='heavy_rain':
        g=d[(d.city.isin(focus))&(pd.to_datetime(d.valid_date).dt.date>=now().date())&(pd.to_datetime(d.fetched_at,utc=True)>=pd.Timestamp.now(tz='UTC')-pd.Timedelta(hours=3))].dropna(subset=['rain_mm'])
        if g.empty:return 'No fresh rainfall forecasts are available.'
        r=g.loc[g.rain_mm.idxmax()]
        return f"Highest modelled daily rainfall in the available outlook: {r.city}, {r.valid_date}, {r.rain_mm:.1f} mm (precipitation probability {fmt(r.rain_probability,'%')}). This is model guidance, not an official warning."
    if intent=='today':return ' '.join(executive(data))
    return 'I can compare monitored cities, explain current conditions, rainfall changes, anomaly flags, and 24-hour forecast accuracy. Try asking about one of those.'
