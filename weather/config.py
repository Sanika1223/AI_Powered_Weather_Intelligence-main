from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import os
from dotenv import load_dotenv

ROOT=Path(__file__).resolve().parents[1]
load_dotenv(ROOT/'.env')
TZ=ZoneInfo('Asia/Kolkata')
CITIES={
    'Nagpur': (21.1458,79.0882),
    'Pune': (18.5204,73.8567),
    'Bangalore': (12.9716,77.5946),
    'Hyderabad': (17.3850,78.4867),
    'Mumbai': (19.0760,72.8777),
}
DATABASE_URL=os.getenv('DATABASE_URL','postgresql://weather:weather_local_password@localhost:5432/weather')
REFRESH_MINUTES=max(15,int(os.getenv('REFRESH_MINUTES','60')))
HISTORY_DAYS=max(45,min(180,int(os.getenv('HISTORY_DAYS','90'))))
def now(): return datetime.now(TZ)
# Fixed normal period, not a moving baseline.
CLIMATE_BASE_START=1991
CLIMATE_BASE_END=2020
CLIMATE_ARCHIVE_LAG=6
EMISSIONS_REFRESH_DAYS=max(1,int(os.getenv('EMISSIONS_REFRESH_DAYS','7')))
CLIMATE_PREDICTION_DAYS=90
