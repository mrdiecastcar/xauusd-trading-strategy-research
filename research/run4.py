import warnings; warnings.filterwarnings('ignore')
from trend import *
h=prep_h1(); base=trend_bt(h,192,5.0,'none')
r=base.r.values; rng=np.random.default_rng(1); dds=[];fin=[]
for _ in range(5000):
    x=rng.choice(r,size=len(r),replace=True); eq=np.cumprod(1+0.01*x); pk=np.maximum.accumulate(np.concatenate([[1],eq]))[1:]; dds.append(((pk-eq)/pk).max()); fin.append(eq[-1])
dds=np.array(dds);fin=np.array(fin)
print('MC bootstrap, 1pct risk/trade, 412 trades: median maxDD',round(100*np.median(dds),1),'95th pct maxDD',round(100*np.percentile(dds,95),1),'P(final<start)',round((fin<1).mean(),3),'median growth x',round(np.median(fin),2))
# placebo with same exit: random entry bars/directions, same count, same k (trail 5 ATR), spacing same
o=h.o.values;hi=h.h.values;lo=h.l.values;c=h.c.values;a=h.atr.values;t=h.index
def trail(j,d,k=5.0,spread=0.25,slip_e=0.05,slip_s=0.10,maxhold=720):
    n=len(h); entry=o[j]+(spread+slip_e if d==1 else -slip_e); R=k*a[j-1]; stop=entry-d*R; ext=entry; end=min(j+maxhold,n-1); ex=None
    for q in range(j,end+1):
        if d==1:
            if lo[q]<=stop: ex=stop-slip_s;break
            ext=max(ext,hi[q]); stop=max(stop,ext-R)
        else:
            if hi[q]+spread>=stop: ex=stop+slip_s;break
            ext=min(ext,lo[q]); stop=min(stop,ext+R)
    if ex is None: q=end; ex=c[end] if d==1 else c[end]+spread
    return ((ex-entry) if d==1 else (entry-ex))/R, q
rng=np.random.default_rng(7); means=[]
valid=np.where((t>=pd.Timestamp('2012-01-01'))&(t<pd.Timestamp('2024-01-01')))[0]
for trial in range(200):
    j=valid[0]; rs=[]
    while len(rs)<412 and j<valid[-1]-800:
        j+=int(rng.integers(20,200)); d=int(rng.choice([-1,1])); r_,q=trail(j,d); rs.append(r_); j=q+1
    means.append(np.mean(rs))
means=np.array(means); print('placebo (random entry, same 5ATR trail exit): mean exp %.3f, sd %.3f, 95th pct %.3f, max %.3f ; actual 0.149 beats %.1f%% of placebos'%(means.mean(),means.std(),np.percentile(means,95),means.max(),100*(means<0.149).mean()))
# trade-level stats of selected: USD
print('median USD pnl per oz winners/losers',base[base.usd>0].usd.median().round(1),base[base.usd<=0].usd.median().round(1))
print('long wr',(base[base.d==1].r>0).mean().round(3),'short wr',(base[base.d==-1].r>0).mean().round(3))
# H1 vs daily-bias: share of profit from 2020 etc.
print('R by year',base.groupby(base.time.dt.year).r.sum().round(1).to_dict())
print('worst 12-month rolling R:',base.set_index('time').r.resample('M').sum().rolling(12).sum().min().round(1))
