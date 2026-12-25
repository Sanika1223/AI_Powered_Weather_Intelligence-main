"""Database-grounded climate answers; optional LLM only classifies intent."""
import pandas as pd
from .climate_analytics import climate_daily,complete_months,shared_month,month_to_date,emissions_totals,emissions_change,fresh_air,weekly_reference,summary
from .climate_model import METRICS
from .analytics import current_fresh,fmt,localtime
from .config import CITIES,now

CLIMATE_INTENTS=['climate_overview','climate_anomaly','climate_rain_month','climate_prediction','climate_emissions','climate_compare','climate_week','climate_air']
def climate_route(q,cities):
    text=q.lower()
    if any(w in text for w in ('emission','carbon dioxide','co₂','co2','co 2','carbon footprint')):return 'climate_emissions'
    if any(w in text for w in ('air quality','aqi','pm2.5','pm25','pm10','pollution')):return 'climate_air'
    if any(w in text for w in ('predicted temperature','temperature prediction','temperature trend','future trend','predicted rain','rainfall prediction','predict humidity','environmental prediction','temperature forecast','seasonal scenario')):return 'climate_prediction'
    if 'rain' in text and any(w in text for w in ('month','mtd','climate','normal','baseline')):return 'climate_rain_month'
    if any(w in text for w in ('temperature anomaly','temperature anomalies','historical baseline','climate anomaly','above normal','below normal')):return 'climate_anomaly'
    if 'compare' in text and any(w in text for w in ('climate','environment','indicator')):return 'climate_compare'
    if 'week' in text and any(w in text for w in ('environment','climate')):return 'climate_week'
    if any(w in text for w in ('climate','environmental','environment')):return 'climate_overview'
    return None

def climate_answer(intent,question,data,cities,selected):
    h=climate_daily(data);m=complete_months(h);e=emissions_totals(data);air=fresh_air(data)
    scope=cities or list(CITIES);text=question.lower()
    if intent=='climate_overview':return '\n'.join('- '+x for x in summary(data))
    if intent=='climate_anomaly':
        g=shared_month(m,scope).dropna(subset=['temperature_anomaly'])
        if g.empty:return 'No complete shared reference month or 1991–2020 baseline is available for the selected cities.'
        g=g.assign(abs_anomaly=g.temperature_anomaly.abs()).sort_values('abs_anomaly',ascending=False)
        return '\n'.join(f'- {r.city}: {r.temperature_anomaly:+.2f}°C in {r.period:%B %Y}, mean {r.temperature_mean:.2f}°C vs normal {r.temperature_normal:.2f}°C.' for r in g.itertuples())+'\n\nRanked by absolute deviation. ERA5 reanalysis and same-month 1991–2020 normal; not a causal attribution.'
    if intent=='climate_rain_month':
        lines=[]
        for city in scope:
            x=month_to_date(h,city)
            if x:lines.append(f"- {city}: {x['rainfall']:.1f} mm from {x['start']} through {x['end']}, versus {x['normal']:.1f} mm average in the same elapsed days ({x['deviation']:+.1f} mm).")
        return '\n'.join(lines)+'\n\nERA5 reference may lag six days; baseline uses at least 25 complete years (1991–2020).' if lines else 'No comparable month-to-date rainfall data are available.'
    if intent=='climate_emissions':
        g=shared_month(e,scope)
        if g.empty:return 'No comparable Climate TRACE reporting period is available for the selected urban areas.'
        lines=[]
        for r in g.sort_values('tonnes_co2',ascending=False).itertuples():
            chg=emissions_change(e,r.city,r.period);changes=f', {chg:+.1f}% versus the same month last year' if chg is not None else ', prior-year comparison unavailable'
            lines.append(f'- {r.area_name}, {r.period:%B %Y}: {r.tonnes_co2/1e6:.3f} Mt CO₂{changes}.')
        return '\n'.join(lines)+'\n\nSource: Climate TRACE urban-area modelled monthly inventory, excludes forestry and land use. These are lagged estimates, not live measurements.'
    if intent=='climate_air':
        g=air[air.city.isin(scope)].dropna(subset=['pm25']).sort_values('pm25',ascending=False)
        if g.empty:return 'No fresh CAMS air-quality snapshots are available.'
        return '\n'.join(f'- {r.city}: PM2.5 {r.pm25:.1f} µg/m³, US AQI {fmt(r.us_aqi,digits=0)}; valid {localtime(r.valid_at)} IST.' for r in g.itertuples())+'\n\nCAMS model estimates; US AQI is not CPCB AQI or a measurement.'
    if intent=='climate_week':
        g=weekly_reference(h);g=g[g.city.isin(scope)]
        if g.empty:return 'Two complete reference weeks are not yet available.'
        return '\n'.join(f'- {r.city}: mean temperature {r.temperature_change:+.2f}°C and accumulated rain {r.rainfall_change:+.1f} mm compared with the previous seven days, week ending {r.week_end}.' for r in g.itertuples())+'\n\nReference dates may lag six days.'
    if intent=='climate_prediction':
        metric='rainfall_mm' if 'rain' in text else 'humidity_mean' if 'humid' in text else 'temperature_mean'
        days=90 if '90' in text else 7 if '7 day' in text or '7-day' in text else 30
        lines=[]
        for c in cities or [selected]:
            p=data['predictions'];p=p[(p.city==c)&(p.metric==metric)].sort_values('valid_date').head(days)
            r=data['prediction_runs'];r=r[(r.city==c)&(r.metric==metric)]
            if p.empty or r.empty:lines.append(f'- {c}: no stored scenario.');continue
            r=r.iloc[0];label,unit=METRICS[metric]
            estimate=f'{p.predicted.mean():.2f} {unit} average'
            if metric=='temperature_mean' and p.anomaly.notna().any():estimate+=f', {p.anomaly.mean():+.2f}°C vs 1991–2020 daily normal'
            stale=' (stale run)' if r.issued_on<now().date() else ''
            lines.append(f'- {c}, issued {r.issued_on}{stale}: {estimate} over {len(p)} days ({p.valid_date.min()} to {p.valid_date.max()}). Held-out MAE {r.mae:.2f} {unit}; nominal 80% residual interval attained {r.interval_coverage:.1%} test coverage.')
        return '\n'.join(lines)+'\n\nSeasonal regression scenario, not an operational daily forecast or long-term climate projection.'
    if intent=='climate_compare':
        g=shared_month(m,scope);ce=shared_month(e,scope)
        lines=[]
        for c in scope:
            a=g[g.city==c];b=ce[ce.city==c];x=air[air.city==c]
            parts=[]
            if len(a):
                r=a.iloc[0];parts.append(f'{r.period:%b %Y} average {r.temperature_mean:.1f}°C, rain {r.rainfall_mm:.1f} mm, anomaly {fmt(r.temperature_anomaly,"°C",2)}')
            if len(b):
                r=b.iloc[0];parts.append(f'{r.period:%b %Y} inventory {r.tonnes_co2/1e6:.3f} Mt CO₂ estimate')
            if len(x):
                r=x.iloc[0];parts.append(f'fresh PM2.5 {fmt(r.pm25," µg/m³")}')
            lines.append(f'- {c}: '+('; '.join(parts) if parts else 'No comparable records'))
        return '\n'.join(lines)+'\n\nDifferent source periods and boundaries are retained; comparison does not establish causation.'
    return 'Try a climate baseline, rainfall, CO₂ inventory, CAMS air quality, or seasonal prediction question.'
