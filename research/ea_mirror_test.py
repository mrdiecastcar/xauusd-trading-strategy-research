"""Literal Python port of the EA's decision logic (ea/XAU_HTB_EA.mq5), compared with the research backtest (trend.py).

What it checks (it cannot check MQL5 syntax or broker behaviour):
  1. EA-style signal (800-bar window, SMA-seeded Wilder ATR, HH/LL over bars 2..193) vs the research signal.
  2. EA-style trade loop (entry at next-bar open, trail from closed-bar extreme, time exit, exit-bar cooldown,
     optional 23:00-01:00 rollover block) vs the research trade list.
Run from research/:  python3 ea_mirror_test.py
"""
import numpy as np, pandas as pd
from trend import prep_h1, trend_bt
from engine import stats

SPREAD, SLIP_E, SLIP_S = 0.25, 0.05, 0.10
N, K, MAXHOLD = 192, 5.0, 720

def ea_atr_sma_seed(tr, last, period=14):
    atr = tr[1:period + 1].mean()
    for i in range(period + 1, last + 1):
        atr += (tr[i] - atr) / period
    return atr

def mirror(h, start, end, rollover_block):
    o, hi, lo, c = h.o.values, h.h.values, h.l.values, h.c.values
    pc = np.r_[np.nan, c[:-1]]
    tr = np.nanmax(np.c_[hi - lo, np.abs(hi - pc), np.abs(lo - pc)], axis=1)
    t = h.index
    n = len(h)
    trades = []
    pos = None                 # dict(dir, entry, R0, sl, ebar)
    last_exit_bar = -1
    f0 = int(np.searchsorted(t, pd.Timestamp(start)))
    f1 = int(np.searchsorted(t, pd.Timestamp(end)))
    for f in range(max(f0, 900), f1):        # f = forming bar index (new bar just opened at its open price o[f])
        # --- intrabar stop check on bar f-1 happened already below; here: new-bar processing at open of f ---
        if pos is not None:
            ebar = pos['ebar']
            shift = f - ebar                     # shift of entry bar as seen from the new forming bar f
            if shift >= MAXHOLD + 1:
                ex = c[f - 1]                    # research closes at close of bar entry+720 == f-1
                trades.append((t[pos['ebar']], pos['dir'], pos['pnl_fn'](ex), pos['R0'], f - 1 - ebar)); pos = None
                last_exit_bar = f - 1
            else:
                seg_h = hi[ebar:f].max(); seg_l = lo[ebar:f].min()
                if pos['dir'] > 0: pos['sl'] = max(pos['sl'], max(pos['entry'], seg_h) - pos['R0'])
                else:              pos['sl'] = min(pos['sl'], min(pos['entry'], seg_l) + pos['R0'])
        if pos is None:
            sig_bar = f - 1
            if sig_bar <= last_exit_bar:
                pass
            else:
                hh = hi[sig_bar - N:sig_bar].max(); ll = lo[sig_bar - N:sig_bar].min()
                d = 1 if c[sig_bar] > hh else (-1 if c[sig_bar] < ll else 0)
                hour = t[f].hour
                blocked = rollover_block and (hour >= 23 or hour < 1)
                if d != 0 and not blocked:
                    win0 = sig_bar - 798
                    atr = ea_atr_sma_seed(tr[win0:sig_bar + 1], sig_bar - win0)
                    R = K * atr
                    if d > 0:
                        entry = o[f] + SPREAD + SLIP_E
                        pos = dict(dir=1, entry=entry, R0=R, sl=entry - R, ebar=f,
                                   pnl_fn=lambda ex, e=entry, R=R: (ex - e) / R)
                    else:
                        entry = o[f] - SLIP_E
                        pos = dict(dir=-1, entry=entry, R0=R, sl=entry + R, ebar=f,
                                   pnl_fn=lambda ex, e=entry, R=R: (e - (ex + SPREAD)) / R)
        # --- price path inside bar f (stop check uses the stop set at its open) ---
        if pos is not None:
            if pos['dir'] > 0 and lo[f] <= pos['sl']:
                ex = pos['sl'] - SLIP_S
                trades.append((t[pos['ebar']], 1, (ex - pos['entry']) / pos['R0'], pos['R0'], f - pos['ebar'])); pos = None; last_exit_bar = f
            elif pos['dir'] < 0 and hi[f] + SPREAD >= pos['sl']:
                ex = pos['sl'] + SLIP_S
                trades.append((t[pos['ebar']], -1, (pos['entry'] - ex) / pos['R0'], pos['R0'], f - pos['ebar'])); pos = None; last_exit_bar = f
    return pd.DataFrame(trades, columns=['time', 'd', 'r', 'R', 'bars'])

if __name__ == '__main__':
    h = prep_h1()
    # ---- 1. indicator agreement: EA 800-bar SMA-seeded ATR vs research full-history EWM ATR ----
    o, hi, lo, c = h.o.values, h.h.values, h.l.values, h.c.values
    pc = np.r_[np.nan, c[:-1]]
    tr = np.nanmax(np.c_[hi - lo, np.abs(hi - pc), np.abs(lo - pc)], axis=1)
    idx = np.random.default_rng(0).choice(np.arange(5000, len(h) - 5), 300, replace=False)
    rel = [abs(ea_atr_sma_seed(tr[i - 798:i + 1], 798) / h.atr.values[i] - 1) for i in idx]
    print('ATR: EA(800-bar, SMA seed) vs research(full history): max rel diff %.2e, mean %.2e' % (max(rel), np.mean(rel)))

    # ---- 2. trade-list agreement on 2019-2023 ----
    S, E = '2019-01-01', '2024-01-01'
    ref = trend_bt(h, N, K, 'none', start=S)
    ref = ref[(ref.time >= S) & (ref.time < E)].reset_index(drop=True)
    for roll in (False, True):
        m = mirror(h, S, E, rollover_block=roll)
        m = m[(m.time >= S) & (m.time < E)].reset_index(drop=True)
        common = set(ref.time) & set(m.time)
        print('\nrollover block %s: research %d trades, EA-mirror %d trades, same entry time: %d' % (roll, len(ref), len(m), len(common)))
        print('  research:', {k: float(v) for k, v in stats(ref).items()})
        print('  EA mirror:', {k: float(v) for k, v in stats(m).items()})
        if roll is False:
            a = ref.set_index('time').loc[sorted(common)]; b = m.set_index('time').loc[sorted(common)]
            print('  on common trades: max |R diff| = %.4f, direction mismatches = %d' % ((a.r - b.r).abs().max(), int((a.d != b.d).sum())))
