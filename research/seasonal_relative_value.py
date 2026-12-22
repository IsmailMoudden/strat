"""Seasonal reversal on public spot series; research only."""
import argparse, hashlib, io, json, urllib.request
import numpy as np
import pandas as pd
NY='DDFUELNYH'
PAIRS={'gasoline':'DGASNYH','gulf':'DDFUELUSGULF'}
def run(raw, other, end='2026-12-15'):
    f=pd.read_csv(io.BytesIO(raw),index_col=0,parse_dates=True)[[NY,other]].apply(pd.to_numeric,errors='coerce').sort_index().dropna().loc[:end]
    if not f.index.is_unique or f.empty: raise ValueError('Invalid series dates')
    q=(42*(f[NY]-f[other])).resample('W-FRI').last().loc[:end]
    h=pd.concat([q.shift(52*j+k) for j in range(1,6) for k in [-2,-1,0,1,2]],axis=1)
    sd=h.std(axis=1,ddof=0)
    z=((q-h.mean(axis=1))/sd.where(sd>0)).where(h.count(axis=1)>=20)
    rev=(-np.sign(z)).where(z.abs()>1,0.)
    out={'source_sha256':hashlib.sha256(raw).hexdigest(),'common_daily_n':len(f),'last_complete_week':str(q.index[-1].date()),'results':[]}
    for lag in [1,2,3]:
        for name,pos in [('seasonal_reversal',rev.shift(lag)),('momentum4',np.sign(q.diff(4)).shift(lag)),('static_long',pd.Series(1.,index=q.index))]:
            a=pd.DataFrame({'p':pos,'dy':q.shift(-1)-q}).loc['2020':]
            if a.iloc[:-1].isna().any().any(): raise ValueError('Missing interior week')
            a=a.dropna(); turn=a.p.diff().abs(); turn.iloc[0]=abs(a.p.iloc[0]); turn.iloc[-1]+=abs(a.p.iloc[-1])
            for fee in [0.,.15,.30]:
                n=a.p*a.dy-fee*turn; c=n.cumsum()
                out['results'].append(dict(strategy=name,signal_lag_weeks=lag,cost_per_unit_bbl=fee,n_weeks=len(n),net_per_unit_bbl=round(n.sum(),4),annualized_sharpe=round(n.mean()/n.std()*52**.5,4) if n.std()>0 else None,max_drawdown_per_unit_bbl=round((c-c.cummax().clip(lower=0)).min(),4),yearly_net=n.groupby(n.index.year).sum().round(4).to_dict()))
    return out
if __name__=='__main__':
    p=argparse.ArgumentParser(description='Spot research only; no broker or orders.')
    p.add_argument('--pair',choices=PAIRS,default='gasoline'); p.add_argument('--csv'); p.add_argument('--end',default='2026-12-15'); a=p.parse_args(); other=PAIRS[a.pair]
    if a.csv:
        with open(a.csv,'rb') as f: raw=f.read()
    else:
        with urllib.request.urlopen(f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={NY},{other}',timeout=30) as f: raw=f.read()
    print(json.dumps(run(raw,other,a.end),indent=2))
