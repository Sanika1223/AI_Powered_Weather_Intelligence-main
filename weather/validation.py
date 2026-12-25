from dataclasses import dataclass
from datetime import datetime
import math
from .config import TZ
@dataclass
class Quality:
    received:int=0
    written:int=0
    missing:int=0
    invalid:int=0
    duplicates:int=0
    skipped:int=0
    def number(self,v,low,high,integer=False):
        if v is None:
            self.missing+=1; return None
        try:
            if isinstance(v,bool): raise ValueError()
            n=float(v)
            if not math.isfinite(n) or not low<=n<=high or (integer and n!=int(n)): raise ValueError()
            return int(n) if integer else n
        except (ValueError,TypeError,OverflowError):
            self.invalid+=1; return None
    def timestamp(self,v):
        try: return datetime.fromisoformat(v).replace(tzinfo=TZ)
        except (TypeError,ValueError): self.invalid+=1; return None

# Plausibility rules, not climate anomaly thresholds. Invalid values become NULL.
RULES={'temperature_2m':(-90,65),'relative_humidity_2m':(0,100),'apparent_temperature':(-100,85),
       'weather_code':(0,99),'cloud_cover':(0,100),'pressure_msl':(850,1100),
       'wind_speed_10m':(0,400),'wind_direction_10m':(0,360),'visibility':(0,200000),
       'uv_index':(0,30),'precipitation_probability':(0,100),'temperature_2m_max':(-90,65),
       'temperature_2m_min':(-90,65),'rain_sum':(0,1500),'precipitation_probability_max':(0,100),
       'uv_index_max':(0,30),'rain':(0,500),'rain_previous_day1':(0,500),
       'temperature_2m_mean':(-90,65),'precipitation_sum':(0,1500),'relative_humidity_2m_mean':(0,100),
       'pm2_5':(0,10000),'pm10':(0,20000),'us_aqi':(0,1000),'nitrogen_dioxide':(0,10000),'ozone':(0,10000),'carbon_monoxide':(0,100000)}
CODES={0,1,2,3,45,48,51,53,55,56,57,61,63,65,66,67,71,73,75,77,80,81,82,85,86,95,96,99}
def clean(q,k,v):
    if k in ('sunrise','sunset'):
        if v is None: q.missing+=1; return None
        return q.timestamp(v)
    n=q.number(v,*RULES[k],integer=k=='weather_code')
    if k=='weather_code' and n is not None and n not in CODES:
        q.invalid+=1; return None
    return n

def records(block,variables,q):
    """Validate aligned arrays and deduplicate timestamps within one API response."""
    times=block.get('time')
    if not isinstance(times,list): raise ValueError('Missing time array')
    for k in variables:
        if k in block and (not isinstance(block[k],list) or len(block[k])!=len(times)):
            raise ValueError(f'Misaligned {k} array')
    seen=set()
    for i,raw in enumerate(times):
        q.received+=1
        t=q.timestamp(raw)
        if t is None: continue
        if t in seen: q.duplicates+=1; continue
        seen.add(t)
        yield t,[clean(q,k,block[k][i] if k in block else None) for k in variables]
