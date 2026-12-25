from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle
from .analytics import executive,by_city,anomalies,fmt,latest_history
from .config import now
from .climate_analytics import summary as climate_summary,climate_daily,complete_months,shared_month,emissions_totals
from .climate_model import METRICS
def report(data):
    out=BytesIO(); doc=SimpleDocTemplate(out,pagesize=A4,leftMargin=36,rightMargin=36,topMargin=36,bottomMargin=36)
    styles=getSampleStyleSheet(); story=[]
    def p(s,style='BodyText'):story.append(Paragraph(escape(str(s)),styles[style]))
    def table(headers,rows):
        t=Table([headers]+rows,repeatRows=1,hAlign='LEFT'); t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#14263B')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('FONTSIZE',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),7),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.whitesmoke,colors.HexColor('#E6EFF8')])]))
        story.append(t);story.append(Spacer(1,12))
    p('Weather Intelligence | Analytical Brief','Title');p(f'Generated {now():%d %b %Y %H:%M} IST. Open-Meteo / ERA5 reference.')
    p('Executive summary','Heading2')
    for line in executive(data):p(line)
    p('Current conditions (latest stored, not necessarily fresh)','Heading2')
    table(['City','Temp (C)','Humidity (%)','Wind (km/h)'],[[r.city,fmt(r.temperature),fmt(r.humidity),fmt(r.wind_speed)] for r in data['current'].itertuples()])
    p('Seven reference-day averages and rainfall totals','Heading2')
    h=latest_history(data['history']); rows=[]
    for c,g in h.groupby('city'):
        if len(g)==7:rows.append([c,fmt(g.temperature_mean.mean()),fmt(g.humidity_mean.mean()),fmt(g.rain_mm.sum(min_count=7))])
    table(['City','Mean temp (C)','Mean humidity (%)','Rain (mm)'],rows)
    p('24-hour lead forecast accuracy','Heading2')
    p('Forecast minus ERA5 reanalysis; all matched city-days. Bias > 0 means overforecasting. ERA5 is not gauge observation.')
    table(['City','Pairs','MAE (mm)','RMSE (mm)','Bias (mm)'],[[r.city,str(r.n),fmt(r.mae,digits=2),fmt(r.rmse,digits=2),fmt(r.bias,digits=2)] for r in by_city(data['errors']).itertuples()])
    p('Most recent anomaly flags','Heading2')
    a=anomalies(data['history']).sort_values('date',ascending=False).head(15)
    if a.empty:p('No flagged records or insufficient baseline coverage.')
    else:table(['City','Date','Metric','Value','Baseline'],[[r.city,str(r.date),r.metric,fmt(r.value),fmt(r.baseline)] for r in a.itertuples()])
    p('Methodology: prior 30 days, at least 21 complete values; robust MAD threshold and metric-specific minimum deviation. Statistical anomaly does not establish cause.')
    p('Live Climate Impact Intelligence','Heading1')
    p('Climate Impact Executive Summary','Heading2')
    for line in climate_summary(data):p(line)
    h=climate_daily(data); m=shared_month(complete_months(h))
    p('Latest shared complete reference month','Heading2')
    if m.empty:p('Comparable climate reference month not available.')
    else:table(['City','Period','Temp (C)','Temp anomaly (C)','Rain (mm)','Rain deviation (mm)'],[[r.city,r.period.strftime('%b %Y'),fmt(r.temperature_mean),fmt(r.temperature_anomaly,digits=2),fmt(r.rainfall_mm),fmt(r.rainfall_deviation)] for r in m.itertuples()])
    em=shared_month(emissions_totals(data))
    p('Climate TRACE monthly CO2 inventory estimates','Heading2')
    p('Modelled urban-area estimates in million metric tonnes CO2; forestry and land use excluded. Not direct measurements.')
    if em.empty:p('No shared reporting period.')
    else:table(['Urban area','Reporting period','Mt CO2'],[[r.area_name,r.period.strftime('%b %Y'),fmt(r.tonnes_co2/1e6,digits=3)] for r in em.itertuples()])
    runs=data.get('prediction_runs')
    if runs is not None and not runs.empty:
        p('Seasonal model evaluation','Heading2')
        p('Chronological calibration/test; units differ by metric. Empirical 80% residual intervals; not operational weather forecasts.')
        table(['City','Indicator','MAE','RMSE','Bias','Coverage (%)'],[[r.city,METRICS[r.metric][0],fmt(r.mae,digits=2),fmt(r.rmse,digits=2),fmt(r.bias,digits=2),fmt(r.interval_coverage*100,digits=1)] for r in runs.itertuples()])
    pred=data.get('predictions')
    if pred is not None and not pred.empty:
        p('30-day seasonal temperature scenario','Heading2')
        rows=[]
        for city,g in pred[pred.metric=='temperature_mean'].sort_values('valid_date').groupby('city'):
            g=g.head(30);rows.append([city,str(g.valid_date.min())+' to '+str(g.valid_date.max()),fmt(g.predicted.mean(),digits=2),fmt(g.anomaly.mean(),digits=2)])
        table(['City','Scenario dates','Mean prediction (C)','Mean anomaly (C)'],rows)
    p('Source notes: Open-Meteo ERA5 1991–2020 normal; CAMS model current air quality; Climate TRACE v7 monthly CO2 estimates. Different geographic and time scopes do not imply causality.')
    doc.build(story);return out.getvalue()
