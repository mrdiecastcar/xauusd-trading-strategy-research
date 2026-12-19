import warnings; warnings.filterwarnings('ignore')
from strategies import *
m5,m15,h1=load(); m15=features(m5,m15,h1); m15=m15[m15.index>='2011-12-15']; cx=Ctx(m15); sim=Sim(m5)
rows=[]
for rr in (0.5,1.0,2.0,3.0):
    for nm,f in [('placebo',lambda r:sig_placebo(cx,0,rr=r)),('E',lambda r:sig_E(cx,rr=r)),('Donch',lambda r:sig_donchian(cx,rr=r))]:
        tr=execute(cx,sim,f(rr)); s=stats(tr[tr.time>='2012-01-01']); rows.append((nm,rr,s['n'],float(s['wr']),float(s['avgW']),float(s['avgL']),float(s['exp']),float(s['pf']),float(s['ddR'])))
print(pd.DataFrame(rows,columns=['strat','RR','n','wr','avgW','avgL','exp','pf','ddR']).to_string(index=False))
