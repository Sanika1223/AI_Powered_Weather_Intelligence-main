import os
import re
import shlex
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.parse import unquote, urlsplit

import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(
    page_title="Weather Intelligence",
    page_icon="🌦️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Read root-level Streamlit Cloud secrets before importing weather.config.
# Local .env and ordinary process environment variables remain supported.
CONFIG_KEYS = (
    "DATABASE_URL",
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "REFRESH_MINUTES",
    "HISTORY_DAYS",
    "EMISSIONS_REFRESH_DAYS",
)
db_config_source = "environment or local .env"

try:
    for key in CONFIG_KEYS:
        value = st.secrets.get(key)
        if value is not None and str(value).strip():
            os.environ[key] = str(value).strip()
            if key == "DATABASE_URL":
                db_config_source = "Streamlit Secrets"
except FileNotFoundError:
    # Expected when developing locally using .env alone.
    pass
except Exception as exc:
    # A malformed secrets file may contain credentials in its error message.
    # Log only the exception class, never the contents of the secrets file.
    print("DATABASE ERROR | secrets configuration |", type(exc).__name__, flush=True)
    st.error("Could not read app secrets. Check the Secrets settings.")
    st.stop()


def normalize_database_url(value):
    """Accept a raw PostgreSQL URI or the copied Neon psql command."""
    value = value.strip()
    if value.startswith("psql "):
        parts = shlex.split(value)
        if len(parts) == 2 and parts[1].startswith(("postgresql://", "postgres://")):
            return parts[1]
        raise ValueError("Use only the PostgreSQL connection URI, without psql options.")
    return value


try:
    if os.environ.get("DATABASE_URL"):
        os.environ["DATABASE_URL"] = normalize_database_url(os.environ["DATABASE_URL"])
except ValueError:
    print("DATABASE ERROR | invalid connection-string format", flush=True)
    st.error("Invalid database configuration. Use the raw PostgreSQL connection URI.")
    st.stop()

from weather.config import CITIES,now,TZ,REFRESH_MINUTES
from weather import db,analytics as a
from weather.ingest import job, live as ingest_live
from weather.assistant import answer
from weather.reports import report
from weather.climate_ui import climate_page
from weather.climate_analytics import summary as climate_summary
from weather.ui import *

# Refresh the connection module's settings even if Streamlit reuses an
# already-imported weather.config module during a rerun.
if os.environ.get("DATABASE_URL"):
    db.DATABASE_URL = normalize_database_url(os.environ["DATABASE_URL"])
    os.environ["DATABASE_URL"] = db.DATABASE_URL
else:
    db_config_source = "local default"


def log_database_error(stage, exc):
    """Send diagnostics to server logs without exposing passwords or API keys."""
    message = str(exc)
    dsn = getattr(db, "DATABASE_URL", "") or ""
    sensitive = [dsn, os.getenv("DATABASE_URL", ""), os.getenv("GEMINI_API_KEY", "")]
    try:
        password = urlsplit(dsn).password
        if password:
            sensitive.extend([password, unquote(password)])
    except ValueError:
        pass

    # Also remove credential-like substrings from driver error messages.
    for value in sorted(set(filter(None, sensitive)), key=len, reverse=True):
        message = message.replace(value, "[REDACTED]")
    message = re.sub(
        r"(postgres(?:ql)?://)\S+", r"\1[REDACTED]", message, flags=re.I
    )
    message = re.sub(
        r"""(password\s*=\s*)('[^']*'|"[^"]*"|[^\s,;]+)""",
        r"\1[REDACTED]",
        message,
        flags=re.I,
    )

    sqlstate = getattr(exc, "sqlstate", None) or "-"
    print(
        f"DATABASE ERROR | stage={stage} | source={db_config_source} | "
        f"type={type(exc).__name__} | sqlstate={sqlstate} | {message}",
        flush=True,
    )


st.html(Path(__file__).parent / 'weather' / 'assets' / 'dashboard.css')
PAGES=['Overview','Live Weather','Forecast Analytics','Weather Trends','Anomaly Detection','Climate Impact','Reports','Data Pipeline Health','Settings']
ICONS=['⌂','◉','◈','↗','⚑','◉','▤','◫','⚙']
def sync_desktop():st.session_state.mobile_nav_selected=st.session_state.nav
def sync_mobile():st.session_state.nav=st.session_state.mobile_nav_selected
if st.session_state.get('nav') not in PAGES:st.session_state.nav='Overview'
if st.session_state.get('mobile_nav_selected') not in PAGES:st.session_state.mobile_nav_selected=st.session_state.nav
with st.sidebar:
    htmlbox('<div class="brand"><div class="brandmark">☁</div><div><b>Weather Intelligence</b><small>FORECAST ANALYTICS</small></div></div>')
    st.caption('WORKSPACE')
    page=st.radio('Navigation',PAGES,format_func=lambda p:ICONS[PAGES.index(p)]+'   '+p,label_visibility='collapsed',key='nav',on_change=sync_desktop)
    st.divider()
    st.caption('MONITORED NETWORK')
    st.write('5 cities · India')
    st.caption('Open-Meteo • PostgreSQL')
    st.caption('All timestamps shown in IST')
with st.container(key='mobile_nav'):
    st.selectbox('Navigation',PAGES,key='mobile_nav_selected',on_change=sync_mobile)

@st.cache_resource(show_spinner=False)
def initialize_database():
    try:
        db.init()
    except Exception as exc:
        log_database_error("schema initialization / connection", exc)
        raise
    return True


@st.cache_data(ttl=60, show_spinner=False)
def load():
    initialize_database()
    try:
        return db.read_all()
    except Exception as exc:
        log_database_error("reading stored weather data", exc)
        raise

def cities_needing_live_refresh(current, checked_at):
    valid_times = pd.to_datetime(current['valid_at'], utc=True, errors='coerce')
    age = checked_at - valid_times
    fresh = (
        age.between(-pd.Timedelta(minutes=15), pd.Timedelta(minutes=30))
        & (valid_times.dt.tz_convert(TZ).dt.date == checked_at.astimezone(TZ).date())
    )
    fresh_cities = set(current.loc[fresh, 'city'])
    return tuple(city for city in CITIES if city not in fresh_cities)


def refresh_live_conditions(cities):
    # Coordinate with the manual refresh and the optional background worker.
    with db.connect() as lock:
        acquired = lock.execute(
            'SELECT pg_try_advisory_lock(830218) AS acquired'
        ).fetchone()['acquired']
        if not acquired:
            return ['Refresh already running; try again later.']

        try:
            with ThreadPoolExecutor(max_workers=len(cities)) as pool:
                return list(pool.map(lambda city: job(city, 'live', ingest_live), cities))
        finally:
            lock.execute('SELECT pg_advisory_unlock(830218)')



def run_live_refresh(cities):
    try:
        return refresh_live_conditions(cities)
    except Exception as exc:
        log_database_error("live weather refresh", exc)
        return None


@st.cache_resource(show_spinner=False)
def live_refresh_worker():
    return ThreadPoolExecutor(max_workers=1), Lock(), {'future': None, 'last_started': None}


def queue_live_refresh(cities, *, manual=False):
    executor, guard, state = live_refresh_worker()
    with guard:
        future = state['future']
        if future is not None and not future.done():
            return future
        timestamp = monotonic()
        last_started = state['last_started']
        if not manual and last_started is not None and timestamp - last_started < 600:
            return
        state['future'] = executor.submit(run_live_refresh, cities)
        state['last_started'] = timestamp
        return state['future']


def latest(g,city):
    x=g[g.city==city]
    return x.iloc[0] if len(x) else None

def section(title,sub=None):
    st.markdown(f'## {title}')
    if sub:st.caption(sub)

def filtered(g,citylist,days,datecol='valid_date'):
    if g.empty:return g
    t=pd.to_datetime(g[datecol]); end=t.max()
    return g[g.city.isin(citylist)&(t>=end-pd.Timedelta(days=days-1))]
def health(data,compact=False):
    runs=data['runs']; counts=data['counts']; total=int(counts.sum(axis=1).iloc[0]) if len(counts) else 0
    if runs.empty:
        st.info('No pipeline runs logged yet. Start the ingestion worker.');return
    live=runs[runs.source=='live'].sort_values('finished_at',ascending=False).drop_duplicates('city')
    success=live[live.status.isin(['success','partial'])]
    last=a.localtime(success.finished_at.max()) if len(success) else '—'
    recent=runs[pd.to_datetime(runs.finished_at,utc=True)>=pd.Timestamp.now(tz='UTC')-pd.Timedelta(hours=24)]
    cols=st.columns(4)
    for col,label,val,hint in zip(cols,['Last live refresh','Total stored rows','Missing fields · 24h','Invalid fields · 24h'],[last,f'{total:,}',f'{int(recent.missing_fields.sum()):,}',f'{int(recent.invalid_fields.sum()):,}'],['IST · latest successful/partial',f'{int(recent.rows_written.sum()):,} new in 24h','Null source values','Plausibility checks']):
        with col:tile(label,val,hint)
    flags=a.anomalies(data['history'])
    if not data['history'].empty:
        end=pd.to_datetime(data['history'].valid_date).max().date()
        flag_count=int((pd.to_datetime(flags.date)>=pd.Timestamp(end)-pd.Timedelta(days=6)).sum())
        with st.container(key='pipeline_anomaly_note'):
            st.caption(f'Weather anomaly flags · latest 7 reference days: {flag_count} (statistical outliers, separate from invalid source fields).')
    if not compact:
        cols=st.columns(4)
        for col,label,val,hint in zip(cols,['Database','Live API status','Duplicate rows · 24h','Validation'],['Connected',f'{len(success)}/5',int(recent.duplicates.sum()),'Review' if recent.invalid_fields.sum() or recent.missing_fields.sum() else 'Passed'],['PostgreSQL query successful','Latest live attempt by city','Repeated source timestamps',f'{int(recent.skipped_existing.sum()):,} existing rows skipped']):
            with col:tile(label,val,hint)
        heading('Latest source status','Per city and source; partial means rows saved with quality warnings.')
        last_runs=runs.sort_values('finished_at',ascending=False).drop_duplicates(['city','source']).copy()
        last_runs['finished_at']=last_runs.finished_at.map(a.localtime)
        st.dataframe(last_runs[['city','source','status','finished_at','rows_written','missing_fields','invalid_fields','message']],hide_index=True,use_container_width=True)
        heading('Ingestion audit log')
        st.dataframe(runs.assign(started_at=runs.started_at.map(a.localtime),finished_at=runs.finished_at.map(a.localtime)),hide_index=True,use_container_width=True)
        st.download_button('Export pipeline log',runs.to_csv(index=False),'pipeline_health.csv','text/csv')
def weather_overview(data,city,full=False):
    current=data['current']; row=latest(current,city)
    hr=data['hourly']; hr=hr[(hr.city==city)&(pd.to_datetime(hr.valid_at,utc=True)>=pd.Timestamp.now(tz='UTC'))].sort_values('valid_at')
    dy=data['daily']; dy=dy[(dy.city==city)&(pd.to_datetime(dy.valid_date).dt.date>=now().date())].sort_values('valid_date')
    today=dy.iloc[0] if len(dy) and dy.iloc[0].valid_date==now().date() else None
    forecast_stale = (
        not dy.empty
        and pd.Timestamp.now(tz='UTC') - pd.Timestamp(dy.iloc[0].fetched_at) > pd.Timedelta(hours=3)
    )
    forecast_caption = 'High / low °C · rain chance'
    if forecast_stale:
        forecast_caption += ' · older snapshot'
    if not full:
        with st.container(key='weather_overview'):
            conditions, analysis = st.columns([1, 2.45])
            with conditions:
                hero(city, row)
                for other_city in CITIES:
                    if other_city == city:
                        continue
                    other = latest(current, other_city)
                    if other is not None:
                        condition, icon = a.weather(other.weather_code)
                        tile(other_city, a.fmt(other.temperature, '°C', 0),
                             f"{condition} · {a.localtime(other.valid_at, '%H:%M')} IST", icon)
            with analysis:
                forecast, network = st.columns([1, 1.2])
                with forecast, st.container(border=True):
                    heading('7-day forecast', forecast_caption)
                    daily_rows(dy)
                with network, st.container(border=True):
                    heading('Weather across India')
                    city_map(current, city, height=274)

                with st.container(border=True):
                    series = st.segmented_control(
                        'Hourly chart', ['Temperature', 'Rain chance'], default='Temperature'
                    ) or 'Temperature'
                    if hr.empty:
                        st.info('Hourly forecast unavailable.')
                    else:
                        field = 'temperature' if series == 'Temperature' else 'rain_probability'
                        unit = '°C' if field == 'temperature' else '%'
                        points = hr.head(24).assign(local_hour=lambda frame:
                            pd.to_datetime(frame.valid_at, utc=True).dt.tz_convert(TZ).dt.strftime('%d %b · %H:%M'))
                        fig = px.area(points, x='local_hour', y=field,
                                      labels={'local_hour': 'Forecast hour (IST)', field: f'{series} ({unit})'},
                                      color_discrete_sequence=['#72B4FF'])
                        fig.update_xaxes(nticks=7)
                        chart(fig, 190, 'overview_hourly')

                with st.expander('Hourly forecast and daylight'):
                    hourly_cards(hr)
                    if today is not None:
                        st.caption(
                            f"Sunrise {a.localtime(today.sunrise, '%H:%M')} · "
                            f"Sunset {a.localtime(today.sunset, '%H:%M')} IST · "
                            f"Maximum UV {a.fmt(today.uv_index, digits=1)}"
                        )
        return
    left,right=st.columns([1.23,1])
    with left:
        hero(city,row)
        cols=st.columns(3)
        with cols[0]:tile('UV index',a.fmt(today.uv_index,digits=1) if today is not None else '—','Daily maximum','☀')
        with cols[1]:tile('Rain chance',a.fmt(today.rain_probability,'%',0) if today is not None else '—','Daily precipitation probability','☂')
        with cols[2]:tile('Sunrise / sunset',f"{a.localtime(today.sunrise,'%H:%M')} / {a.localtime(today.sunset,'%H:%M')}" if today is not None else '—','Local time','☀')
        with st.container(border=True):
            heading('Hourly forecast','Next eight available forecast hours')
            hourly_cards(hr)
    with right:
        with st.container(border=True):
            heading('Weather across India')
            city_map(current,city,height=342)
        with st.container(border=True):
            heading('7-day forecast', forecast_caption)
            daily_rows(dy)
    if full:
        section('Current city comparison','Latest stored readings; consult observation time before comparison.')
        if current.empty:st.info('Waiting for current conditions.')
        else:
            t=current.copy();t['condition']=t.weather_code.map(lambda w:a.weather(w)[0]);t['valid_at']=t.valid_at.map(a.localtime)
            st.dataframe(t[['city','temperature','humidity','wind_speed','pressure','cloud_cover','condition','valid_at']],hide_index=True,use_container_width=True)
            with st.container(border=True):
                heading('Temperature by city')
                chart(px.bar(current,x='city',y='temperature',color='city',color_discrete_sequence=COLORS,labels={'temperature':'Temperature (°C)'}),290,'live_temp')
def accuracy(data,city):
    section('Forecast accuracy','Rainfall at a fixed 24-hour lead · verified against ERA5 reanalysis, not rain-gauge observations')
    fs=st.columns([2,1])
    with fs[0]:cities=st.multiselect('Cities',list(CITIES),default=list(CITIES),key='accuracy_cities')
    with fs[1]:days=st.selectbox('Evaluation window',[14,30,60,90],index=2,key='acc_days')
    g=filtered(data['errors'],cities,days)
    if g.empty:st.info('No matched forecast/reference days in this selection. Run a full historical ingestion.');return
    m=a.metrics(g); cols=st.columns(4)
    for col,k,v,h in zip(cols,['MAE','RMSE','Forecast bias','Matched pairs'],[f"{m['mae']:.2f} mm",f"{m['rmse']:.2f} mm",f"{m['bias']:+.2f} mm",str(m['n'])],['Mean absolute error','Penalizes large errors','Forecast − reference',f'{g.valid_date.min()} → {g.valid_date.max()}']):
        with col:tile(k,v,h)
    st.caption('Positive bias = overforecasting; negative = underforecasting. Lower MAE/RMSE is better. Dry periods can make rainfall errors look small.')
    if not cities:return
    focus=st.selectbox('Comparison city',cities,index=cities.index(city) if city in cities else 0,key='acc_focus')
    cityg=g[g.city==focus]; roll=a.rolling(g); rc=roll[roll.city==focus]
    l,r=st.columns(2)
    with l,st.container(border=True):
        heading('Daily forecast vs reference',focus+' · mm')
        x=cityg.melt(id_vars=['valid_date'],value_vars=['forecast_mm','actual_mm'],var_name='Series',value_name='Rainfall (mm)')
        x.Series=x.Series.map({'forecast_mm':'24h forecast','actual_mm':'ERA5 reference'})
        chart(px.bar(x,x='valid_date',y='Rainfall (mm)',color='Series',barmode='group',labels={'valid_date':'Date'},color_discrete_sequence=['#68B9FF','#61D7BE']),315,'actual')
    with r,st.container(border=True):
        heading('7-day rolling rainfall',focus+' · trailing sums, complete days only')
        x=rc.melt(id_vars=['date'],value_vars=['forecast','actual'],var_name='Series',value_name='Rainfall (mm)')
        chart(px.line(x,x='date',y='Rainfall (mm)',color='Series',color_discrete_sequence=['#68B9FF','#61D7BE']),315,'rolling_rain')
    l,r=st.columns(2)
    with l,st.container(border=True):
        heading('Rolling error by city','Across 7 consecutive matched days')
        metric=st.segmented_control('Error metric',['MAE','RMSE'],default='MAE',key='roll_metric') or 'MAE'
        chart(px.line(roll,x='date',y=metric.lower(),color='city',labels={metric.lower():metric+' (mm)'},color_discrete_sequence=COLORS),265,'rmse')
    with r,st.container(border=True):
        heading('Rolling signed bias by city','Seven consecutive matched days · mm')
        fig=px.line(roll,x='date',y='bias',color='city',labels={'bias':'Bias (mm)'},color_discrete_sequence=COLORS)
        fig.add_hline(y=0,line_dash='dash',line_color='#8395AC');chart(fig,310,'bias')
    with st.container(border=True):
        heading('City forecast scorecard')
        st.dataframe(a.by_city(g).round(3).rename(columns={'n':'Matched days','mae':'MAE (mm)','rmse':'RMSE (mm)','bias':'Bias (mm)'}),hide_index=True,use_container_width=True)
        st.download_button('Export matched forecast records',g.to_csv(index=False),'forecast_vs_reference.csv','text/csv')
def trends(data):
    section('Historical weather trends','ERA5 reanalysis · daily summaries · six-day availability lag')
    l,r=st.columns([2,1])
    with l:cities=st.multiselect('Cities',list(CITIES),default=list(CITIES),key='trend_cities')
    with r:days=st.selectbox('History window',[14,30,60,90],index=1,key='trend_days')
    g=filtered(data['history'],cities,days)
    if g.empty:st.info('Historical records unavailable.');return
    for x,y in [(('Temperature','temperature_mean','Mean temperature (°C)'),('Rainfall','rain_mm','Rainfall (mm)')),(('Humidity','humidity_mean','Mean humidity (%)'),('Wind','wind_mean','Mean wind speed (km/h)'))]:
        for col,(title,metric,label) in zip(st.columns(2),(x,y)):
            with col,st.container(border=True):
                heading(title+' trends')
                f=px.line(g,x='valid_date',y=metric,color='city',color_discrete_sequence=COLORS,labels={metric:label,'valid_date':'Date'})
                chart(f,310,'trend_'+metric)
    st.caption('Data gaps remain missing, never interpolated as physical measurements.')
    st.download_button('Export historical data',g.to_csv(index=False),'weather_history.csv','text/csv')
def anomaly_page(data):
    section('Anomaly detection','Prior 30-day median + robust MAD threshold; ≥21 baseline values. Flags are statistical, not safety alerts.')
    g=a.anomalies(data['history'])
    if g.empty:st.info('No anomaly flags or insufficient historical coverage.');return
    c=st.multiselect('Cities',list(CITIES),default=list(CITIES),key='anomaly_cities');g=g[g.city.isin(c)]
    for col,metric in zip(st.columns(3),['Rainfall','Temperature','Humidity']):
        with col:tile(metric,str(int((g.metric==metric).sum())),'Flagged city-days')
    with st.container(border=True):
        heading('Detected deviations')
        if not g.empty:chart(px.scatter(g,x='date',y='city',color='metric',size=g.deviation.abs().clip(lower=.1),hover_data=['value','baseline','unit','threshold'],color_discrete_sequence=COLORS),340,'anomaly')
        st.dataframe(g.sort_values('date',ascending=False).round(2),use_container_width=True,hide_index=True)
    st.download_button('Export anomaly flags',g.to_csv(index=False),'anomalies.csv','text/csv')
def assistant(data, city):
    heading('Weather & climate assistant')
    conversation = st.session_state.setdefault('conversation', [])
    transcript = st.container()
    with st.form('assistant_floating', clear_on_submit=True, border=False):
        prompt = st.text_input('Ask about the weather', placeholder='Compare Pune and Mumbai')
        submitted = st.form_submit_button('Send', type='primary')
    with transcript:
        if submitted and prompt.strip():
            with st.spinner('Analyzing stored weather data…'):
                conversation.append((prompt.strip(), answer(prompt.strip(), data, city)))
        if not conversation:
            st.caption('Ask about city conditions, forecast accuracy or climate trends.')
        for question, response in conversation[-6:]:
            with st.chat_message('user'):
                st.write(question)
            with st.chat_message('assistant'):
                st.markdown(response)


@st.fragment(run_every=2 if st.session_state.get('manual_refresh_future') else None)
def refresh_control():
    future = st.session_state.get('manual_refresh_future')
    if future is not None and future.done():
        results = future.result()
        del st.session_state.manual_refresh_future
        if results is None:
            message = 'Refresh failed. Showing saved data.'
        else:
            st.session_state.last_refresh_result = results
            fields = (result.split(' | ', 3) for result in results)
            statuses = [parts[2] for parts in fields if len(parts) >= 3]
            if not statuses:
                message = 'A refresh is already running.'
            elif all(status == 'failed' for status in statuses):
                message = 'Refresh failed. Showing saved data.'
            elif any(status != 'success' for status in statuses):
                message = 'Refreshed with data quality notices.'
            else:
                message = 'Weather data refreshed.'
        st.session_state.manual_refresh_message = message
        load.clear()
        st.rerun()

    clicked = st.button(
        'Refresh data', key='refresh_weather', icon=':material/refresh:',
        help='Update current weather and forecasts for the monitored cities.',
        use_container_width=True, disabled=future is not None,
    )
    if clicked:
        st.session_state.manual_refresh_future = queue_live_refresh(tuple(CITIES), manual=True)
        st.rerun()
    notice = 'Refreshing weather data…' if future is not None else st.session_state.get('manual_refresh_message', '')
    st.caption(notice or '\u00a0')


with st.container(key='topbar'):
    head, search, refresh_col = st.columns([2.45, 1.05, .72], vertical_alignment='top')
    with head:
        st.title(page)
    if 'map_city' in st.session_state:
        st.session_state.city_search = st.session_state.pop('map_city')
    with search:
        city = st.selectbox('Search city', list(CITIES), index=1, key='city_search', label_visibility='collapsed')
    with refresh_col:
        refresh_control()


@st.fragment(run_every=60)
def main():
    try:
        with st.spinner('Loading stored weather data…'):data=load()
    except Exception:
        st.error("Unable to load weather data from PostgreSQL.")
        st.info(
            "Configure DATABASE_URL in Streamlit Cloud Secrets or your local .env. "
            "The app owner can review the DATABASE ERROR entry in the server logs."
        )
        return
    due_cities = cities_needing_live_refresh(data['current'], pd.Timestamp.now(tz='UTC'))
    if due_cities:
        queue_live_refresh(due_cities)

    runs=data['runs']; live=runs[(runs.source=='live')&(runs.status.isin(['success','partial']))]
    st.caption(f"● Last live refresh: {a.localtime(live.finished_at.max())+' IST' if len(live) else 'Not started'}   |   Open-Meteo model conditions")
    if len(data['current'])==0:st.warning('No weather records yet. Click Refresh or start the background worker.')
    if 'last_refresh_result' in st.session_state:
        with st.expander('Most recent manual refresh result'):st.code('\n'.join(st.session_state.last_refresh_result))
    if page in ['Overview','Live Weather']:
        weather_overview(data,city,page=='Live Weather')
        if page == 'Overview':
            with st.container(key='overview_summary'), st.expander('Executive summary and pipeline health'):
                st.markdown('\n'.join('- ' + item for item in a.executive(data)))
                health(data, compact=True)
    elif page=='Forecast Analytics':accuracy(data,city)
    elif page=='Weather Trends':trends(data)
    elif page=='Anomaly Detection':anomaly_page(data)
    elif page=='Climate Impact':climate_page(data,city)
    elif page=='Reports':
        section('Analytical reports','Export current findings and source datasets without invented numbers.')
        for line in a.executive(data):st.markdown('- '+line)
        heading('Climate Impact Executive Summary')
        for line in climate_summary(data):st.markdown('- '+line)
        l,r=st.columns(2)
        with l:st.download_button('Download analytical brief (PDF)',report(data),'weather_intelligence_report.pdf','application/pdf',use_container_width=True)
        with r:st.download_button('Download weather history (CSV)',data['history'].to_csv(index=False),'historical_weather.csv','text/csv',use_container_width=True)
        st.download_button('Download rainfall verification (CSV)',data['errors'].to_csv(index=False),'rainfall_verification.csv','text/csv')
        st.download_button('Download climate records (CSV)',data['climate'].to_csv(index=False),'climate_history.csv','text/csv')
        st.download_button('Download estimated CO₂ inventory (CSV)',data['emissions'].to_csv(index=False),'emissions_inventory.csv','text/csv')
        st.download_button('Download model scenarios (CSV)',data['predictions'].to_csv(index=False),'climate_predictions.csv','text/csv')
    elif page=='Data Pipeline Health':
        section('Data quality & pipeline health','Ingestion audit and validation results from PostgreSQL');health(data)
    else:
        section('Settings')
        st.write(f'Automatic refresh interval: {REFRESH_MINUTES} minutes (worker required)')
        st.write('Timezone: Asia/Kolkata • Units: Celsius, millimetres, kilometres per hour')
        st.write('Data sources: Open-Meteo Forecast API, ERA5 Archive, Previous Runs API, CAMS Air Quality, Climate TRACE v7. Map outline: Natural Earth / world.geo.json.')
        st.caption('CAMS US AQI is modelled and distinct from CPCB AQI. CO₂ is a monthly urban-area estimate; climate reference: 1991–2020.')
        st.info('Set DATABASE_URL, REFRESH_MINUTES and EMISSIONS_REFRESH_DAYS in .env. Optional GEMINI_API_KEY enables natural-language intent routing. Data answers always use calculated results.')
    with st.container(key='floating_assistant'):
        with st.popover('Assistant', help='Open or close the weather and climate assistant'):
            with st.container(key='assistant_panel'):
                assistant(data, city)

main()
