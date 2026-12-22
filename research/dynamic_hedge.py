"""Rolling hedge-ratio research on public spot prices, with costs."""
import csv, urllib.request
import numpy as np
URL = 'https://fred.stlouisfed.org/graph/fredgraph.csv?id=DDFUELNYH,DCOILWTICO,DCOILBRENTEU'
CUTOFF = '2026-12-15'

def features(y, x, fixed=False, window=126):
    z = np.full(len(x), np.nan); beta = z.copy(); gate = z.copy()
    for t in range(window, len(x)):
        a, b = x[t-window:t], y[t-window:t]
        ac = a-a.mean(); den = ac@ac
        if den == 0 and not fixed: continue
        hratio = 1. if fixed else (ac@(b-b.mean()))/den
        if not .2 <= hratio <= 2.5: continue
        h = b-hratio*a; d = np.diff(h); sd = h.std(ddof=1)
        if not sd or not d.std(ddof=1): continue
        z[t] = (y[t]-hratio*x[t]-h.mean())/sd
        beta[t] = hratio; gate[t] = d[-20:].std(ddof=1)/d.std(ddof=1)
    return z, beta, gate

def backtest(d,y,x,features_,start,end,cost,filter_vol,lag=5,size=250.):
    z,b,g=features_; marks=[i for i,s in enumerate(d) if start<=s<=end and i>=127+lag]
    pos=0; hedge=0.; peak=equity=100_000.; dd=0.; pn=[]; entries=0
    for i in marks:
        t=i-lag-1; p=pos; h=hedge
        if not np.isfinite(z[t]): p=h=0.
        elif pos and pos*z[t]>=0: p=h=0.
        elif not pos and abs(z[t])>=2 and (not filter_vol or g[t]<=1.5):
            p=-int(np.sign(z[t])); h=b[t]; entries+=1
        pnl=size*(p*(y[i]-y[i-1])-p*h*(x[i]-x[i-1]))
        pnl-=cost*size*(abs(p-pos)*abs(y[i-1])+abs(p*h-pos*hedge)*abs(x[i-1]))
        if i==marks[-1]: pnl-=cost*size*abs(p)*(abs(y[i])+h*abs(x[i]))
        pos,hedge=p,h; pn.append(pnl); equity+=pnl; peak=max(peak,equity); dd=min(dd,equity/peak-1)
    p=np.array(pn); sharpe=np.sqrt(252)*p.mean()/p.std(ddof=1) if p.std(ddof=1) else 0.
    return {'start':d[marks[0]],'end':d[marks[-1]],'n':len(marks),'pnl':round(equity-100_000,2),'sharpe':round(float(sharpe),3),'dd_pct':round(100*dd,2),'entries':entries}

def main():
    with urllib.request.urlopen(URL,timeout=30) as f: rows=list(csv.reader(f.read().decode().splitlines()))[1:]
    for j,name in [(2,'WTI'),(3,'Brent')]:
        obs=[(r[0],42*float(r[1]),float(r[j])) for r in rows if r[1] and r[j] and r[0]<=CUTOFF]
        d=[r[0] for r in obs]; y,x=np.array([r[1:] for r in obs]).T
        for model,veto in [('fixed',False),('ols',False),('ols_veto',True)]:
            f=features(y,x,fixed=model=='fixed')
            for start,end in [('2007','2014-12-31'),('2015','2019-12-31'),('2020',CUTOFF)]:
                for c in ([0,.001,.0025,.005] if start=='2020' else [.001]):
                    print(name,model,c,backtest(d,y,x,f,start,end,c,veto))
if __name__=='__main__': main()
