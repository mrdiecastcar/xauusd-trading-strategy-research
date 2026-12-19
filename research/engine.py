"""Backtest engine for XAUUSD research. Data = third-party M1 (assumed BID, broker server time).
All signals use only CLOSED bars. Entries execute on M5 bars after the signal bar closes.
Costs: spread (price units), entry slippage (market), stop slippage. Pessimistic intrabar rule: SL before TP.
"""
import os
import numpy as np, pandas as pd

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')

def load():
    m1 = pd.read_pickle(os.path.join(DATA, 'm1.pkl'))
    agg = dict(o='first', h='max', l='min', c='last', v='sum')
    m5 = m1.resample('5min').agg(agg).dropna()
    m15 = m1.resample('15min').agg(agg).dropna()
    h1 = m1.resample('1h').agg(agg).dropna()
    return m5, m15, h1

def wilder(x, n):
    return x.ewm(alpha=1.0 / n, adjust=False).mean()

def atr(df, n=14):
    pc = df.c.shift(1)
    tr = pd.concat([df.h - df.l, (df.h - pc).abs(), (df.l - pc).abs()], axis=1).max(axis=1)
    return wilder(tr, n)

def adx(df, n=14):
    up = df.h.diff(); dn = -df.l.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    a = atr(df, n)
    pdi = 100 * wilder(pd.Series(pdm, index=df.index), n) / a
    mdi = 100 * wilder(pd.Series(mdm, index=df.index), n) / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi)
    return wilder(dx, n)

def htf_to_m15(htf_feat, htf_minutes, m15):
    """Attach HTF features known at M15 bar close. HTF bar close time = start + period."""
    f = htf_feat.copy()
    f.index = f.index + pd.Timedelta(minutes=htf_minutes)  # close time
    f = f.sort_index()
    q = pd.DataFrame(index=m15.index + pd.Timedelta(minutes=15))  # M15 close times
    out = pd.merge_asof(q.reset_index().rename(columns={'datetime': 't'}), f.reset_index().rename(columns={'datetime': 't'}),
                        on='t', direction='backward')
    out.index = m15.index
    return out.drop(columns='t')

def features(m5, m15, h1):
    m15 = m15.copy()
    m15['atr'] = atr(m15, 14)
    m15['ema20'] = m15.c.ewm(span=20, adjust=False).mean()
    m15['sma20'] = m15.c.rolling(20).mean(); sd = m15.c.rolling(20).std()
    m15['bbu'] = m15.sma20 + 2 * sd; m15['bbl'] = m15.sma20 - 2 * sd
    hf = pd.DataFrame(index=h1.index)
    hf['e50'] = h1.c.ewm(span=50, adjust=False).mean()
    hf['e200'] = h1.c.ewm(span=200, adjust=False).mean()
    hf['hc'] = h1.c
    hf['adx'] = adx(h1, 14)
    hf['trend'] = np.where((hf.e50 > hf.e200) & (hf.hc > hf.e50), 1, np.where((hf.e50 < hf.e200) & (hf.hc < hf.e50), -1, 0))
    hh = htf_to_m15(hf[['trend', 'adx']], 60, m15)
    m15['trend'] = hh.trend.values; m15['adx'] = hh.adx.values
    # server-day levels
    day = m15.index.normalize()
    d = m15.groupby(day).agg(dh=('h', 'max'), dl=('l', 'min'))
    d['pdh'] = d.dh.shift(1); d['pdl'] = d.dl.shift(1)
    m15['pdh'] = d.pdh.reindex(day).values; m15['pdl'] = d.pdl.reindex(day).values
    m15['hour'] = m15.index.hour
    m15['day'] = day
    return m15

def pivots(m15, k=3):
    """confirmed swing highs/lows, returned as arrays flagged at confirmation index (j+k)."""
    h = m15.h.values; l = m15.l.values; n = len(h)
    ph = np.full(n, np.nan); pl = np.full(n, np.nan)  # value known at index j+k
    pidx_h = np.full(n, -1); pidx_l = np.full(n, -1)
    for j in range(k, n - k):
        if h[j] == h[j - k:j + k + 1].max() and (h[j - k:j] < h[j]).all():
            ph[j + k] = h[j]; pidx_h[j + k] = j
        if l[j] == l[j - k:j + k + 1].min() and (l[j - k:j] > l[j]).all():
            pl[j + k] = l[j]; pidx_l[j + k] = j
    return ph, pidx_h, pl, pidx_l

class Sim:
    def __init__(self, m5, spread=0.25, slip_entry=0.05, slip_stop=0.10, maxhold=96):
        self.t = m5.index.values; self.o = m5.o.values; self.h = m5.h.values; self.l = m5.l.values; self.c = m5.c.values
        self.spread = spread; self.se = slip_entry; self.ss = slip_stop; self.maxhold = maxhold

    def idx(self, ts):
        return int(np.searchsorted(self.t, np.datetime64(ts)))

    def run(self, d, i0, sl, tp, kind, limit=None, expiry=0, invalid=None, rr=2.0):
        """Simulate one trade. d=+1/-1. i0 = first M5 index at which order is live.
        kind 'mkt': fill at open[i0]. 'lim': fill when price trades through `limit` within expiry M5 bars;
        cancelled if price crosses `invalid` first. sl/tp are absolute bid-price levels (tp may be None->R handled by caller).
        Returns (r_net, exit_idx, risk) or None."""
        S = self.spread
        n = len(self.o)
        if i0 >= n - 2: return None
        if kind == 'mkt':
            fi = i0
            entry = self.o[fi] + (S + self.se if d == 1 else -self.se)  # long pays ask; short sells bid (minus slippage)
            start = fi
            fill_bar = False
        else:
            entry = None
            for k in range(i0, min(i0 + expiry, n - 2)):
                if invalid is not None:
                    if (d == 1 and self.l[k] <= invalid) or (d == -1 and self.h[k] >= invalid):
                        return None
                if d == 1 and self.l[k] + S <= limit:
                    entry = limit; fi = k; break
                if d == -1 and self.h[k] >= limit:
                    entry = limit; fi = k; break
            if entry is None: return None
            start = fi; fill_bar = True
        # risk in price terms measured from entry to sl on the respective side
        if d == 1:
            risk = entry - sl
        else:
            risk = sl - entry
        if risk <= 0.05: return None
        if tp is None: tp = entry + d * rr * risk
        end = min(start + self.maxhold, n - 1)
        for k in range(start, end + 1):
            hi = self.h[k]; lo = self.l[k]
            if d == 1:
                hit_sl = lo <= sl
                hit_tp = (hi >= tp) and not (fill_bar and k == start)
                if hit_sl:  # SL first (pessimistic); stop fills at sl minus slippage
                    exitp = sl - self.ss
                    return ((exitp - entry) / risk, k, risk)
                if hit_tp:
                    return ((tp - entry) / risk, k, risk)
            else:
                hit_sl = hi + S >= sl
                hit_tp = (lo + S <= tp) and not (fill_bar and k == start)
                if hit_sl:
                    exitp = sl + self.ss
                    return ((entry - exitp) / risk, k, risk)
                if hit_tp:
                    return ((entry - tp) / risk, k, risk)
        # time exit at close
        c = self.c[end]
        if d == 1: return ((c - entry) / risk, end, risk)
        return ((entry - (c + S)) / risk, end, risk)

def stats(tr, label=''):
    """tr: DataFrame with columns time, r. Returns dict."""
    if len(tr) == 0: return dict(n=0)
    r = tr.r.values
    w = r[r > 0]; l = r[r <= 0]
    eq = np.cumsum(r); dd = (np.maximum.accumulate(np.concatenate([[0], eq]))[1:] - eq).max()
    pf = w.sum() / abs(l.sum()) if len(l) and l.sum() != 0 else np.inf
    t = r.mean() / (r.std(ddof=1) / np.sqrt(len(r))) if len(r) > 2 and r.std() > 0 else 0
    return dict(n=len(r), wr=round(100 * (r > 0).mean(), 1), avgW=round(w.mean(), 2) if len(w) else 0,
                avgL=round(l.mean(), 2) if len(l) else 0, exp=round(r.mean(), 3), pf=round(pf, 2),
                totR=round(r.sum(), 1), ddR=round(dd, 1), t=round(t, 2))

PERIODS = {'IS 2012-18': ('2012-01-01', '2019-01-01'), 'VAL 2019-21': ('2019-01-01', '2022-01-01'), 'HOLD 2022-24': ('2022-01-01', '2024-02-01')}

def split_stats(tr):
    out = {}
    for k, (a, b) in PERIODS.items():
        s = tr[(tr.time >= a) & (tr.time < b)]
        out[k] = stats(s)
    out['ALL'] = stats(tr[tr.time >= '2012-01-01'])
    return out
