import warnings; warnings.filterwarnings('ignore')
from trend import *
h=prep_h1()
def show(lbl,tr):
    sp=split_stats(tr); print(lbl)
    for p,s in sp.items(): print('   ',p,{k:(float(v) if hasattr(v,'item') else v) for k,v in s.items()})
base=trend_bt(h,192,5.0,'none'); show('N192 k5 none (IS-selected)',base)
print('avg R/USD risk',base.R.mean().round(1),'median hold h',base.bars.median(),'trades/yr',len(base)/12.1)
print('long/short',base.groupby('d').r.agg(['count','mean']).round(3).to_dict())
print('by year R:',base.groupby(base.time.dt.year).r.sum().round(1).to_dict())
print('top-5 trades share of total R:',round(base.r.nlargest(5).sum()/base.r.sum(),2),' total R',round(base.r.sum(),1),' max single loss R',round(base.r.min(),2),'max win',round(base.r.max(),1))
# cost stress
for sp_ in (0.25,0.45,0.70,1.0):
    tr=trend_bt(h,192,5.0,'none',spread=sp_); s=stats(tr[tr.time>='2012-01-01']); print('spread',sp_,s)
# neighbourhood robustness: all configs N>=96,k>=3 average expectancy by period
rows=[]
for N in (96,144,192,240):
    for k in (3.0,4.0,5.0,6.0):
        tr=trend_bt(h,N,k,'none'); sp=split_stats(tr); rows.append((N,k,sp['IS 2012-18']['exp'],sp['VAL 2019-21']['exp'],sp['HOLD 2022-24']['exp'],sp['ALL']['exp'],sp['ALL']['n'],sp['ALL']['wr'],sp['ALL']['pf'],sp['ALL']['ddR']))
nb=pd.DataFrame(rows,columns=['N','k','IS','VAL','HOLD','ALL','n','wr','pf','ddR']); print(nb.round(3).to_string(index=False))
print('neighbourhood mean exp IS/VAL/HOLD',nb[['IS','VAL','HOLD']].mean().round(3).to_dict(),' share of configs with ALL>0:',(nb.ALL>0).mean())
# Monte Carlo: bootstrap trade order/resample with 1% risk per trade
r=base.r.values; rng=np.random.default_rng(1); dds=[];fin=[]
for _ in range(5000):
    x=rng.choice(r,size=len(r),replace=True); eq=np.cumprod(1+0.01*x); pk=np.maximum.accumulate(np.concatenate([[1],eq]))[1:]; dds.append(((pk-eq)/pk).max()); fin.append(eq[-1])
dds=np.array(dds);fin=np.array(fin); print('MC 1%risk compounding: median DD %.1f%%, 95th pct DD %.1f%%, P(final<1)=%.2f, median final x%.2f'%(100*np.median(dds),100*np.percentile(dds,95),(fin<1).mean(),np.median(fin)))
# placebo: random-direction trend entries with same trailing exit
rng=np.random.default_rng(5); ex=[]
base_idx=None
