import time, pickle, sys, warnings; warnings.filterwarnings('ignore')
from strategies import *
t0=time.time()
m5,m15,h1=load(); m15=features(m5,m15,h1)
m15=m15[m15.index>='2011-12-15']
cx=Ctx(m15); print('prep',round(time.time()-t0),'s', cx.n,'M15 bars; trend share',pd.Series(cx.trend).value_counts(normalize=True).round(2).to_dict())
sim=Sim(m5)
names={'A':sig_A,'B':sig_B,'C':sig_C,'D':sig_D,'E':sig_E,'F':sig_F,'G':sig_G,'EMApb':sig_ema_pullback,'Donch':sig_donchian,'SessBO':sig_session_breakout,'BBrev':sig_bb_reversion}
res={}
sel=sys.argv[1:] or list(names)
for k in sel:
    t1=time.time(); sg=names[k](cx); tr=execute(cx,sim,sg); res[k]=tr
    tr.to_pickle(os.path.join(DATA, f'tr_{k}.pkl'))
    print(k,'signals',len(sg),'trades',len(tr),f'{time.time()-t1:.0f}s',flush=True)
    for p,s in split_stats(tr).items(): print('   ',p,s)
