import warnings; warnings.filterwarnings('ignore')
from strategies import *
m5,m15,h1=load(); m15=features(m5,m15,h1); m15=m15[m15.index>='2011-12-15']; cx=Ctx(m15)
names={'A':sig_A,'B':sig_B,'C':sig_C,'D':sig_D,'E':sig_E,'F':sig_F,'G':sig_G,'EMApb':sig_ema_pullback,'Donch':sig_donchian,'SessBO':sig_session_breakout,'BBrev':sig_bb_reversion}
sigs={k:f(cx) for k,f in names.items()}
def run(sim,sg): 
    tr=execute(cx,sim,sg); s=stats(tr[tr.time>='2012-01-01']); return s
rows=[]
for label,kw in [('gross(0 cost)',dict(spread=0,slip_entry=0,slip_stop=0)),('base .25+.05/.10',dict()),('stress .45',dict(spread=0.45)),('stress .70',dict(spread=0.70))]:
    sim=Sim(m5,**kw)
    for k,sg in sigs.items():
        s=run(sim,sg); rows.append((label,k,s['n'],s['wr'],s['exp'],s['pf'],s['t']))
    # placebo, 5 seeds
    ex=[];ws=[]
    for sd in range(5):
        tr=execute(cx,sim,sig_placebo(cx,sd),max_per_day=3); s=stats(tr[tr.time>='2012-01-01']); ex.append(s['exp']); ws.append(s['wr']); n=s['n']
    rows.append((label,'PLACEBO(rand,SL1.5ATR,2R) mean of 5',n,round(np.mean(ws),1),round(np.mean(ex),3),np.nan,np.nan))
df=pd.DataFrame(rows,columns=['cost','strat','n','wr','exp','pf','t'])
pd.set_option('display.width',200); pd.set_option('display.max_rows',100)
print(df.pivot(index='strat',columns='cost',values='exp').round(3))
print(df[df.cost=='base .25+.05/.10'][['strat','n','wr','exp','pf','t']].to_string(index=False))
df.to_pickle(os.path.join(DATA, 'run2.pkl'))
