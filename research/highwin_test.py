"""High-win-rate family test on H1: wide stop, small target (win rate ~65-85% by construction).
Signals (closed H1 bars, entry next open, one position at a time):
  RSI2   : Connors-style RSI(2) < 10 long / > 90 short, with H1 EMA50/EMA200 trend agreement
  BBdip  : close beyond Bollinger(20,2) against the H1 trend (buy dips in uptrend, sell rallies in downtrend)
  PULL   : close below EMA20 then closes back above it, in trend (long); mirror short
  BRK    : 48-bar breakout continuation in trend direction
  RANDOM : random direction and time (control for what pure costs + payoff shape give)
Exits: SL = s x ATR(14), TP = t x ATR(14); stop first if both touch inside a bar; max hold 48 bars (time exit at close).
Costs as in the main research (0.25 spread, 0.05 entry slip, 0.10 stop slip).
Run from research/:  python3 highwin_test.py
"""
import numpy as np, pandas as pd
from trend import prep_h1
from engine import wilder, stats, split_stats

SPREAD, SE, SS = 0.25, 0.05, 0.10

def rsi(c, n=2):
    d = c.diff(); up = d.clip(lower=0); dn = (-d).clip(lower=0)
    return 100 - 100 / (1 + wilder(up, n) / wilder(dn, n))

def simulate(h, sig, s, t, maxhold=48):
    o, hi, lo, c, a = h.o.values, h.h.values, h.l.values, h.c.values, h.atr.values
    ix = h.index; n = len(h); rows = []; i = 300
    while i < n - 2:
        d = sig[i]
        if d == 0 or np.isnan(a[i]): i += 1; continue
        j = i + 1
        entry = o[j] + (SPREAD + SE if d == 1 else -SE)
        R = s * a[i]; T = t * a[i]
        sl = entry - d * R; tp = entry + d * T
        end = min(j + maxhold, n - 1); ex = None
        for q in range(j, end + 1):
            if d == 1:
                if lo[q] <= sl: ex = sl - SS; break
                if hi[q] >= tp: ex = tp; break
            else:
                if hi[q] + SPREAD >= sl: ex = sl + SS; break
                if lo[q] + SPREAD <= tp: ex = tp; break
        if ex is None: q = end; ex = c[end] if d == 1 else c[end] + SPREAD
        pnl = (ex - entry) if d == 1 else (entry - ex)
        rows.append((ix[j], d, pnl / R)); i = q + 1
    return pd.DataFrame(rows, columns=['time', 'd', 'r'])

def build_signals(h, seed=0):
    c = h.c; e20 = c.ewm(span=20, adjust=False).mean()
    up = ((h.e50 > h.e200) & (c > h.e50)).values; dn = ((h.e50 < h.e200) & (c < h.e50)).values
    r2 = rsi(c, 2).values
    sma = c.rolling(20).mean(); sd = c.rolling(20).std(); bbu = (sma + 2 * sd).values; bbl = (sma - 2 * sd).values
    cv = c.values; e20v = e20.values
    out = {}
    out['RSI2'] = np.where(up & (r2 < 10), 1, np.where(dn & (r2 > 90), -1, 0))
    out['BBdip'] = np.where(up & (cv < bbl), 1, np.where(dn & (cv > bbu), -1, 0))
    prev = np.r_[np.nan, cv[:-1]]; pe = np.r_[np.nan, e20v[:-1]]
    out['PULL'] = np.where(up & (prev < pe) & (cv > e20v), 1, np.where(dn & (prev > pe) & (cv < e20v), -1, 0))
    hh = h.h.rolling(48).max().shift(1).values; ll = h.l.rolling(48).min().shift(1).values
    out['BRK'] = np.where(up & (cv > hh), 1, np.where(dn & (cv < ll), -1, 0))
    rng = np.random.default_rng(seed)
    rnd = np.zeros(len(h), int); idx = rng.choice(np.arange(300, len(h) - 60), 6000, replace=False)
    rnd[idx] = rng.choice([-1, 1], len(idx)); out['RANDOM'] = rnd
    return out

if __name__ == '__main__':
    h = prep_h1(); sigs = build_signals(h)
    rows = []
    for name, sg in sigs.items():
        for s, t in [(2, 0.5), (2, 1), (3, 0.5), (3, 1)]:
            tr = simulate(h, sg, s, t); sp = split_stats(tr)
            rows.append((name, f'SL{s}/TP{t}', sp['ALL']['n'], float(sp['ALL']['wr']), float(sp['ALL']['exp']), float(sp['ALL']['pf']),
                         float(sp['IS 2012-18'].get('exp', 0)), float(sp['VAL 2019-21'].get('exp', 0)), float(sp['HOLD 2022-24'].get('exp', 0)),
                         float(sp['ALL']['ddR']), float(sp['ALL']['t'])))
    df = pd.DataFrame(rows, columns=['signal', 'exit', 'n', 'wr%', 'exp', 'pf', 'IS', 'VAL', 'HOLD', 'ddR', 't'])
    pd.set_option('display.width', 200)
    print(df.to_string(index=False))
