"""Transparent time-series seasonal regression; not a physical forecast or climate projection."""
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from .config import CLIMATE_BASE_START,CLIMATE_BASE_END

METRICS={'temperature_mean':('Mean temperature','°C'),'rainfall_mm':('Rainfall','mm/day'),'humidity_mean':('Mean humidity','%')}

def features(dates):
    d=pd.DatetimeIndex(dates)
    # Cyclic calendar harmonics, no future weather inputs, plus gradual linear trend.
    age=(d-pd.Timestamp('2000-01-01')).days.to_numpy()/365.2425
    phase=2*np.pi*(d.dayofyear.to_numpy()-1)/365.2425
    return np.column_stack([age/10]+[f(k*phase) for k in range(1,5) for f in (np.sin,np.cos)])

def clamp(a,metric):
    if metric=='rainfall_mm':return np.maximum(a,0)
    if metric=='humidity_mean':return np.clip(a,0,100)
    return a

def calendar_normals(g,metric):
    d=pd.to_datetime(g.valid_date); base=g.loc[d.dt.year.between(CLIMATE_BASE_START,CLIMATE_BASE_END),['valid_date',metric]].dropna().copy()
    base['day']=pd.to_datetime(base.valid_date).dt.strftime('%m-%d')
    n=base.groupby('day')[metric].agg(['mean','count'])
    return n.loc[n['count']>=25,'mean']

def fit_predictions(history,metric,issued_on,horizon=90):
    if metric not in METRICS:raise ValueError('Unsupported climate metric')
    g=history[['valid_date',metric]].dropna().copy()
    g['valid_date']=pd.to_datetime(g.valid_date)
    g=g[g.valid_date<pd.Timestamp(issued_on)].sort_values('valid_date').drop_duplicates('valid_date')
    if g.empty:raise ValueError('No complete climate archive values')
    end=g.valid_date.max()
    if (pd.Timestamp(issued_on)-end).days>15:raise ValueError('Climate archive is stale; refresh before training')
    recent=g[g.valid_date>=end-pd.DateOffset(years=10)].copy()
    # Three disjoint chronological sets: train; calibration; untouched test.
    test_start=end-pd.Timedelta(days=364);cal_start=test_start-pd.Timedelta(days=365)
    train=recent[recent.valid_date<cal_start];cal=recent[(recent.valid_date>=cal_start)&(recent.valid_date<test_start)];test=recent[recent.valid_date>=test_start]
    if len(train)<1095 or len(cal)<330 or len(test)<330:raise ValueError('Need at least 3 training years and near-complete calibration/test years')
    def model(x):
        return Ridge(alpha=2.0).fit(features(x.valid_date),x[metric].to_numpy())
    estimator=model(train)
    def predict(est,x):return clamp(est.predict(features(x)),metric)
    # Central empirical residual interval, calibrated separately and tested out of sample.
    cal_err=cal[metric].to_numpy()-predict(estimator,cal.valid_date)
    q10,q90=np.quantile(cal_err,[.1,.9])
    q10=min(float(q10),0.);q90=max(float(q90),0.)
    y=test[metric].to_numpy();yhat=predict(estimator,test.valid_date)
    lo=clamp(yhat+q10,metric);hi=clamp(yhat+q90,metric)
    err=yhat-y
    # Historical monthly mean trained on training period only (no leakage).
    monthly=train.groupby(train.valid_date.dt.month)[metric].mean()
    base=test.valid_date.dt.month.map(monthly).to_numpy()
    if not np.isfinite(base).all():raise ValueError('Incomplete seasonal training months')
    # Fit final model on all available recent observations after honest evaluation.
    final=model(recent); dates=pd.date_range(pd.Timestamp(issued_on)+pd.Timedelta(days=1),periods=horizon,freq='D')
    p=predict(final,dates)
    normals=calendar_normals(g,metric)
    n=pd.Series(dates.strftime('%m-%d')).map(normals).to_numpy()
    forecast=pd.DataFrame({'valid_date':dates,'predicted':p,'lower_bound':clamp(p+q10,metric),'upper_bound':clamp(p+q90,metric),'normal':n,'anomaly':p-n})
    meta={'training_end':end.date(),'model':'Ridge seasonal harmonic regression','train_n':len(train),'calibration_n':len(cal),'test_n':len(test),'test_start':test.valid_date.min().date(),'test_end':end.date(),
          'mae':float(np.mean(abs(err))),'rmse':float(np.sqrt(np.mean(err**2))),'bias':float(np.mean(err)),
          'baseline_mae':float(np.mean(abs(base-y))),'interval_coverage':float(np.mean((y>=lo)&(y<=hi)))}
    return {'forecast':forecast,'metadata':meta}
