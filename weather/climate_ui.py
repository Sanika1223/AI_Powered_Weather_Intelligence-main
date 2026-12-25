"""Climate Impact view: shares the application's design system and data cache."""
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from .ui import tile,heading,chart,COLORS
from .analytics import fmt,current_fresh,localtime
from .config import CITIES,now
from .climate_analytics import (climate_daily,complete_months,shared_month,month_to_date,seasons,annual_hot_frequency,
                                 emissions_totals,emissions_change,fresh_air,weekly_reference,summary)
from .climate_model import METRICS

def stats(data,h,m,e,air):
    current=current_fresh(data['current']); month=shared_month(m); em=shared_month(e)
    period=month.period.iloc[0].strftime('%b %Y') if len(month) else 'No shared complete month'
    em_period=em.period.iloc[0].strftime('%b %Y') if len(em) else 'No shared reporting month'
    cols=st.columns(5)
    cards=[('Mean temperature',fmt(current.temperature.mean(),'°C') if len(current) else '—',f'{current.temperature.notna().sum()}/5 fresh model locations'),
           ('Rainfall total',fmt(month.rainfall_mm.sum(),' mm',1) if len(month) else '—',period+' · sum of 5 locations'),
           ('CO₂ estimate',fmt(em.tonnes_co2.sum()/1e6,' Mt',2) if len(em) else '—',em_period+' · 5 urban areas'),
           ('Mean PM2.5',fmt(air.pm25.mean(),' µg/m³') if len(air) else '—',f'{air.pm25.notna().sum()}/5 fresh CAMS readings'),
           ('Monitored cities','5','Weather + environment network')]
    for col,(label,value,hint) in zip(cols,cards):
        with col:tile(label,value,hint)

def overview(data,city,h,m,e,air):
    stats(data,h,m,e,air)
    l,r=st.columns([1.25,1])
    with l,st.container(border=True):
        heading('Climate Impact Executive Summary','Computed from stored model conditions, climate normals and published emissions')
        for line in summary(data):st.markdown('- '+line)
    with r,st.container(border=True):
        heading('Latest complete-month temperature anomaly','ERA5 vs the same calendar month in 1991–2020')
        g=shared_month(m).dropna(subset=['temperature_anomaly'])
        if g.empty:st.info('Waiting for complete shared period and baseline.')
        else:
            f=px.bar(g,x='city',y='temperature_anomaly',color='temperature_anomaly',color_continuous_scale=['#61b9ff','#8097ad','#ff9478'],color_continuous_midpoint=0,labels={'temperature_anomaly':'Anomaly (°C)','city':''},title=f'{g.period.iloc[0]:%B %Y}')
            f.add_hline(y=0,line_color='#6b8196');f.update_coloraxes(showscale=False);chart(f,265,'clim_over_anomaly')
    l,r=st.columns(2)
    with l,st.container(border=True):
        heading('Rainfall deviations','Complete monthly sums minus 1991–2020 monthly mean')
        g=shared_month(m).dropna(subset=['rainfall_deviation'])
        if g.empty:st.info('Rainfall baseline not yet available.')
        else:
            f=px.bar(g,x='city',y='rainfall_deviation',color='city',color_discrete_sequence=COLORS,labels={'rainfall_deviation':'Deviation (mm)','city':''})
            f.update_layout(showlegend=False);f.add_hline(y=0,line_color='#8395AC');chart(f,300,'clim_over_rain')
    with r,st.container(border=True):
        heading('Latest common-month CO₂ inventory','Climate TRACE modelled urban-area estimates · excludes forestry/land use')
        g=shared_month(e)
        if g.empty:st.info('No comparable published inventory period for all five cities.')
        else:
            g=g.assign(mt_co2=g.tonnes_co2/1e6);f=px.bar(g,x='city',y='mt_co2',color='city',color_discrete_sequence=COLORS,labels={'mt_co2':'Mt CO₂','city':''},title=f'{g.period.iloc[0]:%B %Y}')
            f.update_layout(showlegend=False);chart(f,300,'clim_over_emissions')
    st.caption('Weather model values, ERA5 reanalysis, CAMS concentrations and Climate TRACE inventory estimates represent different spatial scales and periods. They are not direct local measurements.')

def monitoring(data,city,h,e,air):
    heading('Live environmental conditions','Latest available model conditions · valid times shown in IST')
    cur=data['current'].copy();fresh=current_fresh(cur)
    if not cur.empty:
        row=cur[cur.city==city]
        if len(row):
            r=row.iloc[0]; st.caption(f'{city} · valid at {localtime(r.valid_at)} IST'+(' · stale' if city not in set(fresh.city) else ''))
            for col,label,value,hint in zip(st.columns(4),['Temperature','Humidity','Wind speed','Pressure'],[fmt(r.temperature,'°C'),fmt(r.humidity,'%'),fmt(r.wind_speed,' km/h'),fmt(r.pressure,' hPa')],['Current model','Relative humidity',f'Direction {fmt(r.wind_direction,"°")}',f'Cloud cover {fmt(r.cloud_cover,"%")}']):
                with col:tile(label,value,hint)
    daily=data['daily'].copy();daily=daily[pd.to_datetime(daily.valid_date).dt.date==now().date()]
    today=daily[['city','temperature_min','temperature_max','rain_mm','uv_index']].rename(columns={'rain_mm':'forecast_rain_mm'})
    cur=cur.merge(today,on='city',how='left',suffixes=('','_daily'))
    env=data['environment'].copy()
    env=env[['city','valid_at','pm25','pm10','us_aqi','no2','ozone','co']].rename(columns={'valid_at':'air_valid_at'})
    cur=cur.merge(env,on='city',how='left')
    if not cur.empty:
        cur['weather_status']=np.where(cur.city.isin(fresh.city),'Fresh','Stale')
        cur['air_status']=np.where(cur.city.isin(air.city),'Fresh','Stale/unavailable')
        cur['valid_at']=cur.valid_at.map(localtime);cur['air_valid_at']=cur.air_valid_at.map(localtime)
        st.dataframe(cur[['city','valid_at','weather_status','temperature','temperature_min','temperature_max','humidity','wind_speed','wind_direction','pressure','cloud_cover','uv_index','forecast_rain_mm','air_valid_at','air_status','pm25','pm10','us_aqi','no2','ozone','co']].rename(columns={'temperature':'Current °C','temperature_min':'Forecast min °C','temperature_max':'Forecast max °C','forecast_rain_mm':'Forecast rain mm','pm25':'PM2.5 µg/m³','pm10':'PM10 µg/m³','us_aqi':'US AQI','no2':'NO₂ µg/m³','ozone':'O₃ µg/m³','co':'CO µg/m³','uv_index':'UV index'}),hide_index=True,use_container_width=True)
    else:st.info('No current model snapshot available.')
    l,r=st.columns(2)
    with l,st.container(border=True):
        heading('Fresh PM2.5 comparison','CAMS model concentration, not monitoring-station data')
        if air.empty:st.info('No fresh CAMS snapshot.')
        else:chart(px.bar(air,x='city',y='pm25',color='city',color_discrete_sequence=COLORS,labels={'pm25':'PM2.5 (µg/m³)','city':''}).update_layout(showlegend=False),300,'clim_air')
    with r,st.container(border=True):
        heading('PM2.5 snapshot history','Stored since ingestion began; missing hours remain missing')
        g=data['environment_history'];g=g[g.city==city].copy()
        if g.empty:st.info('No stored air-quality history.')
        else:
            g['valid_at']=pd.to_datetime(g.valid_at,utc=True).dt.tz_convert('Asia/Kolkata')
            chart(px.line(g,x='valid_at',y='pm25',markers=True,labels={'pm25':'PM2.5 (µg/m³)','valid_at':'Valid time (IST)'}),300,'clim_air_history')
    g=shared_month(e)
    heading('CO₂ reporting snapshot','Monthly Climate TRACE urban-area inventory; not live atmospheric CO₂')
    if len(g):
        st.dataframe(g.assign(period=g.period.dt.strftime('%b %Y'),mt_co2=g.tonnes_co2/1e6)[['city','period','mt_co2','area_name','estimate_type']].rename(columns={'mt_co2':'Mt CO₂'}).round(3),hide_index=True,use_container_width=True)
    else:st.info('Inventory not yet available for all monitored cities.')
    heading('Latest historical precipitation reference','ERA5 reanalysis · rain is a component of total precipitation; source availability lag applies')
    if not h.empty:
        recent=h.sort_values('valid_date').drop_duplicates('city',keep='last')
        st.dataframe(recent[['city','valid_date','rainfall_mm','precipitation_mm','temperature_min','temperature_max']].rename(columns={'valid_date':'Reference date','rainfall_mm':'Rain (mm)','precipitation_mm':'All precipitation (mm)','temperature_min':'Reference min (°C)','temperature_max':'Reference max (°C)'}),hide_index=True,use_container_width=True)
    st.caption('US AQI comes from CAMS and is not the Indian CPCB AQI. Today’s minimum/maximum and rain are weather model forecasts, not completed observations.')

def trends(data,city,h,m,e):
    filters=st.columns([1.5,1])
    with filters[0]:cities=st.multiselect('Compare cities',list(CITIES),default=list(CITIES),key='climate_cities')
    with filters[1]:year_window=st.selectbox('Trend window',[3,5,10,30],index=1,key='climate_years')
    if m.empty or not cities:st.info('Select cities with historical climate records.');return
    start=m.period.max()-pd.DateOffset(years=year_window)
    g=m[m.city.isin(cities)&(m.period>=start)]
    for title,col,unit,key in [('Monthly mean temperature','temperature_mean','°C','clim_tr_t'),('Monthly rainfall','rainfall_mm','mm','clim_tr_r'),('Monthly temperature anomaly','temperature_anomaly','°C','clim_tr_a'),('Rainfall deviation against normal','rainfall_deviation','mm','clim_tr_d')]:
        with st.container(border=True):
            heading(title,'ERA5 reanalysis · complete calendar months')
            f=px.line(g,x='period',y=col,color='city',color_discrete_sequence=COLORS,labels={col:unit,'period':'Month'})
            if 'anomaly' in col or 'deviation' in col:f.add_hline(y=0,line_dash='dash',line_color='#8395AC')
            chart(f,270,key)
    l,r=st.columns(2)
    with l,st.container(border=True):
        heading('Seasonal climate comparison',city+' · complete seasons only')
        season_metric=st.selectbox('Season indicator',['rainfall_mm','temperature_mean'],format_func=lambda k:'Rainfall' if k=='rainfall_mm' else 'Mean temperature',key='climate_season_metric')
        season_unit='Rainfall (mm)' if season_metric=='rainfall_mm' else 'Mean temperature (°C)'
        s=seasons(m);s=s[(s.city==city)&(s.year>=start.year)]
        if s.empty:st.info('No complete seasons available.')
        else:chart(px.bar(s,x='year',y=season_metric,color='season',barmode='group',labels={season_metric:season_unit,'year':'Year'},color_discrete_sequence=COLORS),320,'clim_season')
    with r,st.container(border=True):
        heading('Frequency of warm anomalies','Share of complete-year days ≥2°C above calendar-day normal')
        f=annual_hot_frequency(h[h.city.isin(cities)])
        if f.empty:st.info('Insufficient baseline coverage.')
        else:chart(px.line(f,x='year',y='hot_day_pct',color='city',color_discrete_sequence=COLORS,labels={'hot_day_pct':'Warm-day share (%)'}),320,'clim_hot')
    heading('Rainfall month to date','Latest available ERA5 date (archive lag); same elapsed days in baseline years')
    rows=[dict(city=c,**x) for c in cities if (x:=month_to_date(h,c))]
    if rows:st.dataframe(pd.DataFrame(rows).round(2),hide_index=True,use_container_width=True)
    st.download_button('Export complete monthly climate trends',g.to_csv(index=False),'climate_monthly_trends.csv','text/csv')

def emissions_view(data,city,m,e):
    heading('Carbon emission intelligence','Climate TRACE v7 · urban-area monthly modelled CO₂, excluding forestry and land use')
    if e.empty:st.info('No published emissions data stored. Run the integrated worker.');return
    em=shared_month(e)
    if len(em):
        period=em.period.iloc[0];x=em[em.city==city]
        y=emissions_change(e,city,period)
        for col,label,val,hint in zip(st.columns(3),['Latest common month','Selected area CO₂','Year-over-year change'],[period.strftime('%B %Y'),fmt(x.tonnes_co2.iloc[0]/1e6,' Mt',3) if len(x) else '—',fmt(y,'%',1) if y is not None else '—'],['All five reporting areas',x.area_name.iloc[0] if len(x) else city,'Same reporting month, prior year']):
            with col:tile(label,val,hint)
    with st.container(border=True):
        heading('Monthly estimated CO₂ by urban area','Actual reported inventory estimates since 2021; revisions retained')
        chart(px.line(e.assign(mt_co2=e.tonnes_co2/1e6),x='period',y='mt_co2',color='city',color_discrete_sequence=COLORS,labels={'mt_co2':'Mt CO₂','period':'Month'}),330,'clim_emission_trend')
    l,r=st.columns(2)
    with l,st.container(border=True):
        heading('Estimated sector composition',city+' · latest published month')
        p=e[e.city==city].period.max()
        g=data['emissions'];g=g[(g.city==city)&(pd.to_datetime(g.period)==p)&(g.sector!='__total__')].copy()
        if g.empty:st.info('No sector detail for selected area.')
        else:
            g['Mt CO₂']=g.tonnes_co2/1e6;g['sector']=g.sector.str.replace('-',' ').str.title()
            st.caption(f'{p:%B %Y} · separate sector estimates')
            chart(px.bar(g.sort_values('Mt CO₂'),x='Mt CO₂',y='sector',orientation='h',color_discrete_sequence=['#65baff'],labels={'sector':''}),350,'clim_sector')
    with r,st.container(border=True):
        heading('Monthly CO₂ and mean temperature',city+' · matched months only')
        g=m[m.city==city].merge(e[e.city==city],on=['city','period'])
        if len(g)<3:st.info('Insufficient matched climate / emissions periods.')
        else:
            g['Mt CO₂']=g.tonnes_co2/1e6;rval=g['Mt CO₂'].corr(g.temperature_mean)
            st.caption(f'Pearson r = {rval:.2f} · {len(g)} monthly pairs; association is not causation.')
            chart(px.scatter(g,x='temperature_mean',y='Mt CO₂',hover_data=['period'],labels={'temperature_mean':'Mean temperature (°C)'},color_discrete_sequence=['#65cbb5']),325,'clim_correlation')
    st.caption('Urban-area boundary differs from city municipal boundaries. Inventory estimates are modeled by Climate TRACE; no atmospheric concentration or population-based extrapolation is used. Latest release can lag several months.')
    st.download_button('Export CO₂ inventory (CSV)',data['emissions'].to_csv(index=False),'climate_trace_estimates.csv','text/csv')

def prediction_view(data,city,h):
    heading('Future trend scenarios','Seasonal statistical regression · not daily numerical weather prediction or a long-term climate projection')
    left,right=st.columns(2)
    with left:metric=st.selectbox('Environmental indicator',list(METRICS),format_func=lambda k:METRICS[k][0],key='clim_prediction_metric')
    with right:days=st.segmented_control('Prediction horizon',[7,30,90],default=30,format_func=lambda d:f'{d} days',key='clim_horizon') or 30
    pred=data['predictions'];runs=data['prediction_runs'];g=pred[(pred.city==city)&(pred.metric==metric)].sort_values('valid_date').copy();r=runs[(runs.city==city)&(runs.metric==metric)]
    if g.empty or r.empty:st.info('No model output yet. Complete the long-term archive and run the worker.');return
    r=r.iloc[0];g['valid_date']=pd.to_datetime(g.valid_date);g=g.head(days)
    label,unit=METRICS[metric]
    st.caption(f'{city} · released {r.issued_on} · trained through {r.training_end} · {len(g)} scenario days · {r.model}')
    if r.issued_on<now().date():st.warning('The stored model run is older than today. Refresh the worker for a new scenario.')
    for col,name,val,hint in zip(st.columns(4),['Test MAE','Test RMSE','Test bias','Interval coverage'],[fmt(r.mae,' '+unit,2),fmt(r.rmse,' '+unit,2),fmt(r.bias,' '+unit,2),fmt(r.interval_coverage*100,'%',1)],['Lower is better',f'Monthly mean baseline MAE {r.baseline_mae:.2f}', 'Prediction − reference', 'Nominal 80% · held-out year']):
        with col:tile(name,val,hint)
    if r.mae>r.baseline_mae:st.warning('The simple training-period monthly-mean benchmark had lower held-out MAE than this Ridge model. Interpret the regression only as a seasonal scenario.')
    with st.container(border=True):
        heading(label+' — reference and seasonal scenario')
        actual=h[(h.city==city)&(h.valid_date>=pd.Timestamp(r.training_end)-pd.Timedelta(days=89))].sort_values('valid_date')
        f=go.Figure()
        f.add_trace(go.Scatter(x=actual.valid_date,y=actual[metric],mode='lines',name='ERA5 reference',line=dict(color='#61cdb7',width=2)))
        f.add_trace(go.Scatter(x=g.valid_date,y=g.upper_bound,mode='lines',line=dict(width=0),showlegend=False,hoverinfo='skip'))
        f.add_trace(go.Scatter(x=g.valid_date,y=g.lower_bound,mode='lines',line=dict(width=0),fill='tonexty',fillcolor='rgba(111,156,245,0.20)',name='Calibrated residual interval'))
        f.add_trace(go.Scatter(x=g.valid_date,y=g.predicted,mode='lines',name='Seasonal prediction',line=dict(color='#6db6ff',width=3)))
        if g.normal.notna().any():f.add_trace(go.Scatter(x=g.valid_date,y=g.normal,mode='lines',name='1991–2020 day normal',line=dict(color='#ffbc71',dash='dot')))
        f.update_yaxes(title=unit);chart(f,390,'clim_predict_plot')
    if metric=='temperature_mean' and g.anomaly.notna().any():
        n=int((g.anomaly>=2).sum());st.write(f'Scenario mean temperature departure is {g.anomaly.mean():+.2f}°C versus the calendar-day baseline; {n} of {g.anomaly.notna().sum()} scenario days are ≥2°C above normal.')
    if metric=='rainfall_mm':st.caption('Rainfall outputs represent a calendar-seasonal expectation, not specific storm timing or a calibrated probability of rain.')
    st.caption(f'Chronological holdout: {r.test_start}–{r.test_end} ({r.test_n} days); {r.calibration_n} earlier calibration days; {r.train_n} earlier fit days. The final model refits on up to ten years. Residual interval is empirically calibrated; coverage can deteriorate, especially across longer horizons. No emissions or multi-decade climate projection is inferred.')
    st.download_button('Export selected prediction scenario',g.to_csv(index=False),'climate_scenario.csv','text/csv')

def climate_page(data,city):
    st.markdown('## Live Climate Impact Intelligence')
    st.caption('Five-city environmental monitoring, climate normals and transparent emissions intelligence')
    section=st.segmented_control('Climate workspace',['Overview','Live Monitoring','Climate Trends','Carbon Emissions','Future Predictions'],default='Overview',key='climate_workspace',label_visibility='collapsed') or 'Overview'
    h=climate_daily(data);m=complete_months(h);e=emissions_totals(data);air=fresh_air(data)
    if section=='Overview':overview(data,city,h,m,e,air)
    elif section=='Live Monitoring':monitoring(data,city,h,e,air)
    elif section=='Climate Trends':trends(data,city,h,m,e)
    elif section=='Carbon Emissions':emissions_view(data,city,m,e)
    else:prediction_view(data,city,h)
