import warnings; warnings.filterwarnings('ignore')
import os
import numpy as np, pandas as pd
from engine import *

def prep_h1():
    m1=pd.read_pickle(os.path.join(DATA, 'm1.pkl')); agg=dict(o='first',h='max',l='min',c='last',v='sum')
    h=m1.resample('1h').agg(agg).dropna(); h=h[h.index>='2011-11-02']
    h['atr']=atr(h,14); h['e50']=h.c.ewm(span=50,adjust=False).mean(); h['e200']=h.c.ewm(span=200,adjust=False).mean()
    h['adx']=adx(h,14)
    return h

def trend_bt(h, N=48, k=3.0, filt='none', spread=0.25, slip_e=0.05, slip_s=0.10, adx_min=0, long_only=False, maxhold=24*30, start='2012-01-01'):
    o=h.o.values;hi=h.h.values;lo=h.l.values;c=h.c.values;a=h.atr.values;e50=h.e50.values;e200=h.e200.values;adxv=h.adx.values
    hh=pd.Series(hi).rolling(N).max().shift(1).values; ll=pd.Series(lo).rolling(N).min().shift(1).values
    n=len(h); t=h.index; rows=[]; i=300; 
    while i<n-2:
        sig=0
        up=(e50[i]>e200[i]); dn=(e50[i]<e200[i])
        if c[i]>hh[i] and (filt=='none' or up) and adxv[i]>=adx_min: sig=1
        elif c[i]<ll[i] and (filt=='none' or dn) and adxv[i]>=adx_min and not long_only: sig=-1
        if sig==0 or np.isnan(a[i]) or t[i]<pd.Timestamp(start)-pd.Timedelta(days=1): i+=1; continue
        j=i+1; d=sig
        entry=o[j]+(spread+slip_e if d==1 else -slip_e)
        R=k*a[i]
        stop=entry-d*R; ext=entry; exitp=None; end=min(j+maxhold,n-1)
        for q in range(j,end+1):
            if d==1:
                if lo[q]<=stop: exitp=stop-slip_s; break
                ext=max(ext,hi[q]); stop=max(stop,ext-R)   # trail updated after bar completes
            else:
                if hi[q]+spread>=stop: exitp=stop+slip_s; break
                ext=min(ext,lo[q]); stop=min(stop,ext+R)
        if exitp is None: q=end; exitp=c[q]-(0 if d==1 else -spread)*0 
        pnl=(exitp-entry)*d if d==1 else (entry-exitp)
        if d==-1 and exitp==c[end]: pnl=entry-(c[end]+spread)
        rows.append((t[j],d,pnl/R,pnl,R,q-j)); i=q+1
    return pd.DataFrame(rows,columns=['time','d','r','usd','R','bars'])

if __name__=='__main__':
    h=prep_h1(); print(len(h))
    res=[]
    for N in (24,48,96,192):
      for k in (2.0,3.0,4.0,5.0):
        for f in ('none','ema'):
            tr=trend_bt(h,N,k,f); sp=split_stats(tr)
            res.append((N,k,f,*[ (sp[p].get('n'),sp[p].get('exp'),sp[p].get('t')) for p in ['IS 2012-18','VAL 2019-21','HOLD 2022-24']]))
    df=pd.DataFrame(res,columns=['N','k','filt','IS','VAL','HOLD'])
    pd.set_option('display.width',250); pd.set_option('display.max_colwidth',40)
    print(df.sort_values('IS',key=lambda s:s.map(lambda x:x[1]),ascending=False).to_string(index=False))
