import html
from pathlib import Path
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from .analytics import fmt,weather,localtime,direction
from .config import CITIES,now
COLORS=['#72B4FF','#65D6DD','#B5AAFF','#E4BB7D','#DF9BBA']
STYLE = '<style>' + (Path(__file__).parent / 'assets' / 'dashboard.css').read_text() + '</style>'
def safe(s):return html.escape(str(s))
def htmlbox(html):st.markdown(html,unsafe_allow_html=True)
def heading(title,subtitle=None):
    st.markdown(f'### {title}')
    if subtitle:st.caption(subtitle)
def tile(label,value,hint='',icon=''):
    st.html(f'<div class="widget"><small>{safe(label)}</small><span class="icon">{safe(icon)}</span><div class="big">{safe(value)}</div><div class="hint">{safe(hint)}</div></div>')
def hero(city,row):
    if row is None:
        st.html(f'<div class="weather-hero"><div class="eyebrow">Current conditions</div><div class="weather-city">{safe(city)}, India</div><div class="weather-temp">—</div><p>No stored readings. Run a data refresh.</p></div>');return
    condition,icon=weather(row.weather_code)
    checked_at = pd.Timestamp.now(tz='UTC')
    valid_at = pd.to_datetime(row.valid_at, utc=True)
    age = checked_at - valid_at
    is_recent = (
        -pd.Timedelta(minutes=15) <= age <= pd.Timedelta(minutes=30)
        and valid_at.tz_convert('Asia/Kolkata').date() == checked_at.tz_convert('Asia/Kolkata').date()
    )
    status = 'Updated model estimate' if is_recent else 'Older model estimate'
    stats=[('Feels like',fmt(row.feels_like,'°C')),('Humidity',fmt(row.humidity,'%',0)),('Wind',f"{fmt(row.wind_speed,' km/h')} {direction(row.wind_direction)}"),('Pressure',fmt(row.pressure,' hPa',0)),('Visibility',fmt(row.visibility/1000,' km') if pd.notna(row.visibility) else '—'),('Cloud cover',fmt(row.cloud_cover,'%',0)),('UV index',fmt(row.uv_index,digits=1)),('Model valid time',localtime(row.valid_at,'%d %b, %H:%M')+' IST')]
    stat=''.join(f'<div><small>{safe(a)}</small><strong>{safe(b)}</strong></div>' for a,b in stats)
    st.html(f'<div class="weather-hero"><div class="eyebrow">Open-Meteo · {safe(status)}</div><div class="weather-city">{safe(city)}, India</div><div class="weather-now"><div><div class="weather-temp">{safe(fmt(row.temperature,"°",1))}<span style="font-size:30px;color:#B7C8DC">C</span></div><div class="weather-condition">{safe(condition)}</div></div><div class="weather-icon">{icon}</div></div><div class="weather-divider"></div><div class="weather-grid">{stat}</div></div>')
def hourly_cards(g):
    if g.empty:st.info('Hourly forecast unavailable.');return
    parts=[]
    for r in g.head(8).itertuples():
        c,ic=weather(r.weather_code)
        parts.append(f'<div class="hour" title="{safe(c)}"><small>{localtime(r.valid_at,"%H:%M")}</small><div class="em">{ic}</div><b>{fmt(r.temperature,"°",0)}</b><div class="rain">☂ {fmt(r.rain_probability,"%",0)}</div></div>')
    htmlbox('<div class="hour-grid">'+''.join(parts)+'</div>')
def daily_rows(g):
    by_date = {pd.Timestamp(row.valid_date).date(): row for row in g.itertuples()}
    parts = []
    for date in pd.date_range(now().date(), periods=7):
        day = date.strftime('%a, %d %b')
        row = by_date.get(date.date())
        if row is None:
            parts.append(
                f'<div class="day-row"><span class="day">{day}</span><span></span>'
                '<span class="min">Unavailable</span><span class="rain">—</span></div>'
            )
            continue
        condition, icon = weather(row.weather_code)
        high = fmt(row.temperature_max, '°', 0)
        low = fmt(row.temperature_min, '°', 0)
        rain = fmt(row.rain_probability, '%', 0)
        parts.append(
            f'<div class="day-row" title="{safe(condition)}"><span class="day">{day}</span>'
            f'<span style="font-size:18px">{icon}</span><span><b>{high}</b> '
            f'<span class="min">/ {low}</span></span><span class="rain">{rain}</span></div>'
        )
    htmlbox(''.join(parts))
def chart(fig,height=300,key=None):
    fig.update_layout(height=height,margin=dict(l=12,r=12,t=44,b=12),paper_bgcolor='rgba(0,0,0,0)',plot_bgcolor='rgba(0,0,0,0)',
        font=dict(color='#C2D0E2',family='DM Sans, sans-serif',size=11),legend=dict(orientation='h',y=1.12,x=0,title_text=''),
        colorway=COLORS,hoverlabel=dict(bgcolor='#22334A',font_color='#E8F2FF'),xaxis=dict(gridcolor='#303744'),yaxis=dict(gridcolor='#303744'))
    st.plotly_chart(fig,use_container_width=True,config={'displayModeBar':False},key=key)
def city_map(current,selected,height=270):
    rows=[]
    for i,(c,(lat,lon)) in enumerate(CITIES.items()):
        g=current[current.city==c]; r=g.iloc[0] if len(g) else None
        temp=fmt(r.temperature,'°C',0) if r is not None else '—'
        cond=weather(r.weather_code)[0] if r is not None else 'Unavailable'
        rows.append(dict(city=c,lat=lat,lon=lon,label=f'{c} · {temp}',condition=cond,color=COLORS[i],size=15 if c==selected else 11))
    g=pd.DataFrame(rows)
    # Bundled Natural Earth low-resolution outline, no external tiles/WebGL dependency.
    # Equirectangular city coordinates are rendered with aspect constraint.
    import json,math
    geo=json.loads((Path(__file__).parent/'assets/india.geojson').read_text())
    f=go.Figure()
    for feature in geo['features']:
        geom=feature['geometry']
        polygons=[geom['coordinates']] if geom['type']=='Polygon' else geom['coordinates']
        for poly in polygons:
            ring=poly[0]
            f.add_trace(go.Scatter(x=[p[0] for p in ring],y=[p[1] for p in ring],mode='lines',fill='toself',
                line=dict(color='#51677D',width=1.2),fillcolor='#212F3E',hoverinfo='skip',showlegend=False))
    f.add_trace(go.Scatter(x=g.lon,y=g.lat,mode='markers+text',text=g.label,textposition=['top center','bottom left','bottom center','middle right','top left'],
        textfont=dict(size=12,color='#F1F6FF'),marker=dict(size=g['size'],color=g.color,line=dict(color='#D4E7FC',width=1)),
        customdata=g[['city','condition']],hovertemplate='%{text}<br>%{customdata[1]}<extra></extra>',showlegend=False))
    f.update_layout(height=height,margin=dict(l=1,r=1,t=1,b=1),paper_bgcolor='#191D25',plot_bgcolor='#191D25',font_color='#DCE9FA',
      dragmode='pan',clickmode='event+select',xaxis=dict(visible=False,range=[66,99],fixedrange=False),
      yaxis=dict(visible=False,range=[5,36],scaleanchor='x',scaleratio=1/math.cos(math.radians(20)),fixedrange=False))
    selection=st.plotly_chart(f,use_container_width=True,on_select='rerun',selection_mode='points',key='city_map',config={'displayModeBar':False,'scrollZoom':True})
    point=selection.selection.points[0] if selection and selection.selection.points else None
    cd=point.get('customdata') if point else None
    marker_city=cd[0] if cd and cd[0] in CITIES else None
    previous=st.session_state.get('last_map_selection')
    st.session_state.last_map_selection=marker_city
    if marker_city and marker_city!=previous and marker_city!=selected:
        st.session_state['map_city']=marker_city;st.rerun()
    st.caption('Pan, zoom or select a city · Natural Earth outline, illustrative only.')
