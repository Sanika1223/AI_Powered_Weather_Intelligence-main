from contextlib import contextmanager
import psycopg
from psycopg.rows import dict_row
import pandas as pd
from .config import ROOT,DATABASE_URL,CITIES

@contextmanager
def connect():
    with psycopg.connect(DATABASE_URL,connect_timeout=8,row_factory=dict_row) as conn:
        yield conn

def init():
    with connect() as conn:
        conn.execute((ROOT/'sql/schema.sql').read_text())
        with conn.cursor() as cur:
            cur.executemany('INSERT INTO cities VALUES (%s,%s,%s) ON CONFLICT DO NOTHING',[(c,*p) for c,p in CITIES.items()])

def _read_frame(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [column.name for column in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def frame(sql, params=()):
    with connect() as conn:
        return _read_frame(conn, sql, params)


def write(conn,table,columns,rows):
    if not rows: return 0
    # Callers supply only internal table/column constants.
    from psycopg import sql
    q=sql.SQL('INSERT INTO {} ({}) VALUES ({}) ON CONFLICT DO NOTHING').format(
        sql.Identifier(table),sql.SQL(',').join(map(sql.Identifier,columns)),sql.SQL(',').join(sql.Placeholder()*len(columns)))
    with conn.cursor() as cur:
        cur.executemany(q,rows)
        return max(cur.rowcount,0)

def latest_success(city,source):
    with connect() as conn:
        return conn.execute("SELECT max(finished_at) AS t FROM pipeline_runs WHERE city=%s AND source=%s AND status='success'",(city,source)).fetchone()['t']

def read_all():
    with connect() as conn:
        return {
          'current':_read_frame(conn, 'SELECT l.*,c.latitude,c.longitude FROM latest_current l JOIN cities c USING(city) ORDER BY city'),
          'hourly':_read_frame(conn, 'SELECT * FROM hourly_forecast h WHERE fetched_at=(SELECT max(fetched_at) FROM hourly_forecast WHERE city=h.city) ORDER BY valid_at'),
          'daily':_read_frame(conn, 'SELECT * FROM daily_forecast d WHERE fetched_at=(SELECT max(fetched_at) FROM daily_forecast WHERE city=d.city) ORDER BY valid_date'),
          'history':_read_frame(conn, 'SELECT * FROM historical_daily ORDER BY valid_date,city'),
          'errors':_read_frame(conn, 'SELECT * FROM rainfall_verification ORDER BY valid_date,city'),
          'runs':_read_frame(conn, 'SELECT * FROM pipeline_runs ORDER BY finished_at DESC LIMIT 500'),
          'climate':_read_frame(conn, 'SELECT * FROM climate_daily ORDER BY valid_date,city'),
          'environment':_read_frame(conn, 'SELECT * FROM latest_environmental ORDER BY city'),
          'environment_history':_read_frame(conn, "SELECT * FROM environmental_indicators WHERE valid_at>=now()-interval '90 days' ORDER BY valid_at,city"),
          'emissions':_read_frame(conn, 'SELECT * FROM latest_emissions ORDER BY period,city,sector'),
          'predictions':_read_frame(conn, 'SELECT * FROM latest_climate_predictions ORDER BY valid_date,city,metric'),
          'prediction_runs':_read_frame(conn, 'SELECT * FROM latest_climate_prediction_runs ORDER BY city,metric'),
          'counts':_read_frame(conn, """SELECT (SELECT count(*) FROM current_weather) AS current,
            (SELECT count(*) FROM hourly_forecast) AS hourly,(SELECT count(*) FROM daily_forecast) AS daily,
            (SELECT count(*) FROM historical_daily) AS history,(SELECT count(*) FROM archived_forecast_daily) AS archived,
            (SELECT count(*) FROM climate_daily) AS climate,(SELECT count(*) FROM environmental_indicators) AS environment,
            (SELECT count(*) FROM climate_emissions) AS emissions,(SELECT count(*) FROM climate_predictions) AS predictions,
            (SELECT count(*) FROM climate_prediction_runs) AS model_runs""")
        }
