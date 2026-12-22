"""Seasonal relative value on matched-delivery EIA futures settlements."""
import urllib.request,re,html,datetime as dt,numpy as np,itertools,collections
from concurrent.futures import ThreadPoolExecutor
IDS=['EPD2F_PE1','EPD2F_PE2','EPMRR_PE1','EPMRR_PE2']
def load(id_):
    url='https://www.eia.gov/dnav/pet/hist/EER_'+id_+'_Y35NY_DPGD.htm'
    with urllib.request.urlopen(url,timeout=30) as f: body=f.read().decode(errors='ignore')
    out={}
    for row in re.findall(r'<tr>(.*?)</tr>',body,re.S|re.I):
        vals=[html.unescape(re.sub(r'<[^>]*>','',v)).strip() for v in re.findall(r'<td[^>]*>(.*?)</td>',row,re.S|re.I)]
        if len(vals)!=6 or not re.match(r'^\d{4} [A-Z][a-z]{2}-\s*\d+',vals[0]):continue
        start=dt.datetime.strptime(vals[0].split(' to ')[0].replace(' ','').replace('-',''),'%Y%b%d').date()
        for j,p in enumerate(vals[1:]):
            try:out[start+dt.timedelta(j)]=float(p)
            except ValueError:pass
    if not out:raise ValueError('No prices at '+url)
    return out

def align(series):
    dates=sorted(d for d in set.intersection(*(set(a) for a in series)) if d<=dt.date(2024,4,5))
    levels=[]; contracts=[]
    for date in dates:
        rank=int(date.day>=20); contracts.append(date.year*12+date.month+rank)
        levels.append(series[rank][date]-series[2+rank][date])
    changes=[0.]
    for k,date in enumerate(dates[1:],1):
        old_rank=contracts[k-1]-date.year*12-date.month
        if old_rank not in (0,1):raise ValueError('No same-contract mark: '+str(date))
        same_contract=series[old_rank][date]-series[2+old_rank][date]
        changes.append(42*(same_contract-levels[k-1]))
    return dates,42*np.array(levels),np.cumsum(changes),np.r_[0,np.cumsum(np.diff(contracts)!=0)]

def signals(q):
    z=np.full(len(q),np.nan)
    for j in range(262,len(q)):
        h=q[[j-52*y+k for y in range(1,6) for k in range(-2,3)]]
        if h.std(ddof=1):z[j]=(q[j]-h.mean())/h.std(ddof=1)
    return np.where(z>1,-1,np.where(z < -1,1,0))

def test(dates,levels,cum,roll_count,start,end,lag,fee):
    w=[list(g)[-1] for _,g in itertools.groupby(range(len(dates)),lambda i:dates[i].isocalendar()[:2])]
    signal=signals(levels[w]); ix=[j for j in range(263+lag,len(w)) if start<=dates[w[j]].year<=end]
    total=peak=dd=0.; old=entries=0; values=[]; annual=collections.defaultdict(float)
    for j in ix:
        p=signal[j-lag-1]; k0,k1=w[j-1],w[j]
        x=p*(cum[k1]-cum[k0])-fee*(abs(p-old)+2*abs(p)*(roll_count[k1]-roll_count[k0]))
        if j==ix[-1]:x-=fee*abs(p)
        entries+=int(p!=old and p!=0); old=p; total+=x; peak=max(peak,total); dd=min(dd,total-peak); values.append(x); annual[dates[k1].year]+=x
    a=np.array(values); sh=np.mean(a)/np.std(a,ddof=1)*np.sqrt(52) if np.std(a,ddof=1) else 0.
    return dict(start=str(dates[w[ix[0]]]),end=str(dates[w[ix[-1]]]),weeks=len(ix),pnl=round(total,2),sharpe=round(float(sh),3),max_dd=round(dd,2),entries=entries,annual={k:round(v,2) for k,v in annual.items()})

def main():
    with ThreadPoolExecutor() as ex: prices=list(ex.map(load,IDS))
    data=align(prices)
    for start,end in [(2013,2019),(2020,2024)]:
        for lag in [1,2,3]:
            for fee in [0,.15,.3]: print(start,lag,fee,test(*data,start,end,lag,fee))
if __name__=='__main__':main()
