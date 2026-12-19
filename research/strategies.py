import numpy as np, pandas as pd
from engine import *

SESS = (10, 20)   # server-hour window for SIGNAL bars (London open .. late NY), assumed EET/EEST-like server time
RR = 2.0

def in_sess(h): return SESS[0] <= h <= SESS[1]

# ---------- helpers ----------
class Ctx:
    def __init__(self, m15):
        self.m = m15
        self.o = m15.o.values; self.h = m15.h.values; self.l = m15.l.values; self.c = m15.c.values
        self.atr = m15.atr.values; self.hour = m15.hour.values; self.trend = m15.trend.values
        self.ema20 = m15.ema20.values; self.adx = m15.adx.values
        self.n = len(m15)
        self.ph, self.pih, self.pl, self.pil = pivots(m15, 3)
        self.t = m15.index

def S(i, d, kind='mkt', sl=None, tp=None, limit=None, expiry=0, invalid=None, rr=RR, tag=''):
    return dict(i=i, d=d, kind=kind, sl=sl, tp=tp, limit=limit, expiry=expiry, invalid=invalid, rr=rr, tag=tag)

def clampsl(entry_ref, sl, d, atr, lo=0.7, hi=3.0):
    dist = (entry_ref - sl) if d == 1 else (sl - entry_ref)
    return lo * atr <= dist <= hi * atr

# ---------- baselines ----------
def sig_placebo(cx, seed=0, per_day=2, sl_atr=1.5, rr=RR):
    rng = np.random.default_rng(seed); out = []
    days = pd.Series(np.arange(cx.n), index=cx.m.index).groupby(cx.m.day.values)
    for _, idxs in days:
        cand = [i for i in idxs.values if in_sess(cx.hour[i]) and not np.isnan(cx.atr[i])]
        if len(cand) < 5: continue
        for i in rng.choice(cand, size=min(per_day, len(cand)), replace=False):
            d = int(rng.choice([-1, 1]))
            ref = cx.c[i]
            out.append(S(i, d, 'mkt', sl=ref - d * sl_atr * cx.atr[i], rr=rr, tag='placebo'))
    return sorted(out, key=lambda s: s['i'])

def sig_ema_pullback(cx, rr=RR):
    out = []
    for i in range(250, cx.n):
        if not in_sess(cx.hour[i]) or np.isnan(cx.adx[i]): continue
        a = cx.atr[i]; t = cx.trend[i]
        if t == 1 and cx.l[i] <= cx.ema20[i] < cx.c[i] and cx.c[i] > cx.o[i]:
            out.append(S(i, 1, sl=cx.c[i] - 1.5 * a, rr=rr))
        elif t == -1 and cx.h[i] >= cx.ema20[i] > cx.c[i] and cx.c[i] < cx.o[i]:
            out.append(S(i, -1, sl=cx.c[i] + 1.5 * a, rr=rr))
    return out

def sig_donchian(cx, n=96, rr=RR):
    out = []
    hh = pd.Series(cx.h).rolling(n).max().shift(1).values; ll = pd.Series(cx.l).rolling(n).min().shift(1).values
    for i in range(250, cx.n):
        if not in_sess(cx.hour[i]): continue
        a = cx.atr[i]
        if cx.c[i] > hh[i] and cx.trend[i] >= 0: out.append(S(i, 1, sl=cx.c[i] - 2 * a, rr=rr))
        elif cx.c[i] < ll[i] and cx.trend[i] <= 0: out.append(S(i, -1, sl=cx.c[i] + 2 * a, rr=rr))
    return out

def sig_session_breakout(cx, rr=RR):
    """Range 02:00-09:59 server (Asian/pre-London). First M15 close beyond range +0.1ATR during 10:00-13:59 -> trade breakout."""
    out = []; m = cx.m
    for day, idxs in pd.Series(np.arange(cx.n), index=m.index).groupby(m.day.values):
        ix = idxs.values
        rg = [i for i in ix if 2 <= cx.hour[i] <= 9]
        if len(rg) < 20: continue
        hi = cx.h[rg].max(); lo = cx.l[rg].min()
        for i in ix:
            if 10 <= cx.hour[i] <= 13:
                a = cx.atr[i]
                if cx.c[i] > hi + 0.1 * a: out.append(S(i, 1, sl=cx.c[i] - 1.5 * a, rr=rr)); break
                if cx.c[i] < lo - 0.1 * a: out.append(S(i, -1, sl=cx.c[i] + 1.5 * a, rr=rr)); break
    return out

def sig_bb_reversion(cx, adx_max=100):
    out = []; bbl = cx.m.bbl.values; bbu = cx.m.bbu.values; mid = cx.m.sma20.values
    for i in range(250, cx.n):
        if not in_sess(cx.hour[i]) or np.isnan(cx.adx[i]) or cx.adx[i] > adx_max: continue
        a = cx.atr[i]
        if cx.c[i] < bbl[i] and cx.c[i] > cx.o[i]: out.append(S(i, 1, sl=cx.c[i] - 1.5 * a, tp=mid[i], tag='bb'))
        elif cx.c[i] > bbu[i] and cx.c[i] < cx.o[i]: out.append(S(i, -1, sl=cx.c[i] + 1.5 * a, tp=mid[i], tag='bb'))
    return out

# ---------- user strategies A-G ----------
def sig_A(cx, rr=RR, tol=0.5, minpiv=2):
    """HTF trend + S/R zone (>=2 confirmed M15 swing pivots within +-tol ATR, last 300 bars) + rejection pin bar."""
    out = []; piv_l = []; piv_h = []
    for i in range(250, cx.n):
        if not np.isnan(cx.pl[i]): piv_l.append((cx.pil[i], cx.pl[i]))
        if not np.isnan(cx.ph[i]): piv_h.append((cx.pih[i], cx.ph[i]))
        if not in_sess(cx.hour[i]) or cx.trend[i] == 0 or np.isnan(cx.adx[i]): continue
        a = cx.atr[i]; rg = cx.h[i] - cx.l[i]
        if rg <= 0: continue
        body = abs(cx.c[i] - cx.o[i])
        if cx.trend[i] == 1:
            lw = min(cx.o[i], cx.c[i]) - cx.l[i]
            if lw >= 2 * body and lw >= 0.5 * a and cx.c[i] >= cx.l[i] + 0.6 * rg:
                # pivots strictly older than the signal bar, formed >=4 bars ago (already filtered by confirmation)
                cnt = sum(1 for (j, p) in piv_l if i - j <= 300 and j < i - 4 and abs(p - cx.l[i]) <= tol * a)
                if cnt >= minpiv:
                    sl = cx.l[i] - 0.25 * a
                    if clampsl(cx.c[i], sl, 1, a): out.append(S(i, 1, sl=sl, rr=rr))
        else:
            uw = cx.h[i] - max(cx.o[i], cx.c[i])
            if uw >= 2 * body and uw >= 0.5 * a and cx.c[i] <= cx.h[i] - 0.6 * rg:
                cnt = sum(1 for (j, p) in piv_h if i - j <= 300 and j < i - 4 and abs(p - cx.h[i]) <= tol * a)
                if cnt >= minpiv:
                    sl = cx.h[i] + 0.25 * a
                    if clampsl(cx.c[i], sl, -1, a): out.append(S(i, -1, sl=sl, rr=rr))
    return out

def _sweep_mss_fvg(cx, need_trend=False, use_ob=False, rr=RR, sweep_max_age=60, mss_window=8, fvg_expiry=12):
    """B (and D with need_trend/use_ob): liquidity sweep of confirmed swing -> MSS (displacement close beyond last
    opposite swing) -> FVG formed in the displacement leg -> limit entry at FVG midpoint (or OB midpoint)."""
    out = []
    last_pl = None; last_ph = None  # (idx, price) confirmed
    pend = None  # pending setups
    used = set()
    for i in range(250, cx.n):
        if not np.isnan(cx.pl[i]): last_pl = (cx.pil[i], cx.pl[i])
        if not np.isnan(cx.ph[i]): last_ph = (cx.pih[i], cx.ph[i])
        a = cx.atr[i]
        if np.isnan(a): continue
        # --- try to complete pending (sweep seen earlier) ---
        for p in list(pend or []):
            d = p['d']; s = p['s']
            if i - s > mss_window + 1: pend.remove(p); continue
            if i <= s: continue
            body = abs(cx.c[i] - cx.o[i])
            if d == 1:
                if cx.l[i] < p['ext']: pend.remove(p); continue   # new extreme -> invalid
                if cx.c[i] > p['mss'] and body >= 0.6 * a and cx.c[i] > cx.o[i]:
                    # FVG: bars x-2,x,x with low[x] > high[x-2], x in (s..i]
                    fvg = None
                    for x in range(i, s, -1):
                        if x - 2 >= s - 1 and cx.l[x] > cx.h[x - 2]:
                            fvg = (cx.h[x - 2], cx.l[x]); break
                    if fvg is None: continue
                    ent = (fvg[0] + fvg[1]) / 2
                    if use_ob:
                        ob = None
                        for x in range(i - 1, s - 1, -1):
                            if cx.c[x] < cx.o[x]: ob = (cx.l[x], cx.h[x]); break
                        if ob is None: continue
                        ent = (ob[0] + ob[1]) / 2
                    sl = p['ext'] - 0.1 * a
                    if ent >= cx.c[i] or not clampsl(ent, sl, 1, a, 0.5, 3.5): pend.remove(p); continue
                    if in_sess(cx.hour[i]) and (not need_trend or cx.trend[i] == 1):
                        out.append(S(i, 1, 'lim', sl=sl, limit=ent, expiry=fvg_expiry * 3, invalid=p['ext'], rr=rr))
                    pend.remove(p)
            else:
                if cx.h[i] > p['ext']: pend.remove(p); continue
                if cx.c[i] < p['mss'] and body >= 0.6 * a and cx.c[i] < cx.o[i]:
                    fvg = None
                    for x in range(i, s, -1):
                        if x - 2 >= s - 1 and cx.h[x] < cx.l[x - 2]:
                            fvg = (cx.h[x], cx.l[x - 2]); break
                    if fvg is None: continue
                    ent = (fvg[0] + fvg[1]) / 2
                    if use_ob:
                        ob = None
                        for x in range(i - 1, s - 1, -1):
                            if cx.c[x] > cx.o[x]: ob = (cx.l[x], cx.h[x]); break
                        if ob is None: continue
                        ent = (ob[0] + ob[1]) / 2
                    sl = p['ext'] + 0.1 * a
                    if ent <= cx.c[i] or not clampsl(ent, sl, -1, a, 0.5, 3.5): pend.remove(p); continue
                    if in_sess(cx.hour[i]) and (not need_trend or cx.trend[i] == -1):
                        out.append(S(i, -1, 'lim', sl=sl, limit=ent, expiry=fvg_expiry * 3, invalid=p['ext'], rr=rr))
                    pend.remove(p)
        # --- detect new sweep on bar i ---
        if pend is None: pend = []
        if last_pl is not None and i - last_pl[0] <= sweep_max_age and last_pl[0] not in used:
            lvl = last_pl[1]
            if cx.l[i] < lvl - 0.05 * a and cx.c[i] > lvl and last_ph is not None and last_ph[0] > last_pl[0] - 0:
                mss = last_ph[1]
                pend.append(dict(d=1, s=i, ext=cx.l[i], mss=mss)); used.add(last_pl[0])
        if last_ph is not None and i - last_ph[0] <= sweep_max_age and last_ph[0] not in used:
            lvl = last_ph[1]
            if cx.h[i] > lvl + 0.05 * a and cx.c[i] < lvl and last_pl is not None:
                mss = last_pl[1]
                pend.append(dict(d=-1, s=i, ext=cx.h[i], mss=mss)); used.add(last_ph[0])
    return out

def sig_B(cx, rr=RR): return _sweep_mss_fvg(cx, False, False, rr)
def sig_D(cx, rr=RR): return _sweep_mss_fvg(cx, True, True, rr)

def sig_C(cx, rr=RR, lookback=32):
    """Breakout of prior 32-bar (8h) extreme with momentum bar (body>=0.7ATR, close in top/bottom 30%), HTF trend agrees,
    limit retest at level+-0.1ATR within 10 bars; invalid if close beyond level by 0.3ATR."""
    out = []
    hh = pd.Series(cx.h).rolling(lookback).max().shift(1).values; ll = pd.Series(cx.l).rolling(lookback).min().shift(1).values
    for i in range(250, cx.n):
        if not in_sess(cx.hour[i]) or np.isnan(cx.adx[i]): continue
        a = cx.atr[i]; rg = cx.h[i] - cx.l[i]
        if rg <= 0: continue
        body = abs(cx.c[i] - cx.o[i])
        if cx.c[i] > hh[i] and body >= 0.7 * a and cx.c[i] >= cx.h[i] - 0.3 * rg and cx.trend[i] == 1:
            L = hh[i]; ent = L + 0.1 * a; sl = L - 0.8 * a
            if ent < cx.c[i] and clampsl(ent, sl, 1, a, 0.5, 3.5): out.append(S(i, 1, 'lim', sl=sl, limit=ent, expiry=30, invalid=sl, rr=rr))
        elif cx.c[i] < ll[i] and body >= 0.7 * a and cx.c[i] <= cx.l[i] + 0.3 * rg and cx.trend[i] == -1:
            L = ll[i]; ent = L - 0.1 * a; sl = L + 0.8 * a
            if ent > cx.c[i] and clampsl(ent, sl, -1, a, 0.5, 3.5): out.append(S(i, -1, 'lim', sl=sl, limit=ent, expiry=30, invalid=sl, rr=rr))
    return out

def sig_E(cx, rr=RR, confirm=True):
    """Previous-day high/low sweep: wick beyond PDH/PDL by >=0.1ATR, close back inside, confirming candle direction."""
    out = []; pdh = cx.m.pdh.values; pdl = cx.m.pdl.values; done = set()
    for i in range(250, cx.n):
        if not in_sess(cx.hour[i]) or np.isnan(pdh[i]): continue
        a = cx.atr[i]; day = cx.m.day.values[i]
        rg = cx.h[i] - cx.l[i]
        if rg <= 0: continue
        if cx.h[i] > pdh[i] + 0.1 * a and cx.c[i] < pdh[i] and (day, 'h') not in done:
            if (not confirm) or (cx.c[i] < cx.o[i] and cx.c[i] <= cx.l[i] + 0.5 * rg):
                sl = cx.h[i] + 0.2 * a; done.add((day, 'h'))
                if clampsl(cx.c[i], sl, -1, a, 0.5, 3.5): out.append(S(i, -1, sl=sl, rr=rr))
        elif cx.l[i] < pdl[i] - 0.1 * a and cx.c[i] > pdl[i] and (day, 'l') not in done:
            if (not confirm) or (cx.c[i] > cx.o[i] and cx.c[i] >= cx.h[i] - 0.5 * rg):
                sl = cx.l[i] - 0.2 * a; done.add((day, 'l'))
                if clampsl(cx.c[i], sl, 1, a, 0.5, 3.5): out.append(S(i, 1, sl=sl, rr=rr))
    return out

def sig_F(cx, rr=RR, hi=25, lo=18):
    """Regime switch on H1 ADX: >hi -> EMA pullback trend-follow; <lo -> Bollinger reversion; else flat."""
    a1 = sig_ema_pullback(cx, rr); a2 = sig_bb_reversion(cx)
    out = []
    for s in a1:
        if cx.adx[s['i']] > hi: out.append(s)
    for s in a2:
        if cx.adx[s['i']] < lo: out.append(s)
    return sorted(out, key=lambda s: s['i'])

def sig_G(cx, rr=RR, imp_body=1.3, maxage=200):
    """Simplified supply/demand: impulse bar (body>=1.3ATR) after a base candle defines a zone (base candle high/low).
    First return into a fresh zone with a rejection close (sweep of zone edge & close inside/beyond) triggers entry."""
    out = []; zones = []  # dict(d, lo, hi, born, fresh)
    for i in range(250, cx.n):
        a = cx.atr[i]
        if np.isnan(a): continue
        body = cx.c[i] - cx.o[i]
        if abs(body) >= imp_body * a and (cx.h[i] - cx.l[i]) >= 1.6 * a:
            j = i - 1
            if body > 0 and cx.c[j] <= cx.o[j]: zones.append(dict(d=1, lo=cx.l[j], hi=cx.h[j], born=i, used=False))
            elif body < 0 and cx.c[j] >= cx.o[j]: zones.append(dict(d=-1, lo=cx.l[j], hi=cx.h[j], born=i, used=False))
        zones = [z for z in zones if i - z['born'] <= maxage and not z['used']]
        if not in_sess(cx.hour[i]): continue
        for z in zones:
            if i <= z['born'] + 2: continue
            if z['d'] == 1 and cx.l[i] <= z['hi'] and cx.l[i] >= z['lo'] - 0.5 * a:
                z['used'] = True
                if cx.c[i] > z['lo'] and cx.c[i] > cx.o[i] and cx.trend[i] >= 0:
                    sl = min(cx.l[i], z['lo']) - 0.2 * a
                    if clampsl(cx.c[i], sl, 1, a, 0.5, 3.5): out.append(S(i, 1, sl=sl, rr=rr))
            elif z['d'] == -1 and cx.h[i] >= z['lo'] and cx.h[i] <= z['hi'] + 0.5 * a:
                z['used'] = True
                if cx.c[i] < z['hi'] and cx.c[i] < cx.o[i] and cx.trend[i] <= 0:
                    sl = max(cx.h[i], z['hi']) + 0.2 * a
                    if clampsl(cx.c[i], sl, -1, a, 0.5, 3.5): out.append(S(i, -1, sl=sl, rr=rr))
    return out

# ---------- runner ----------
def execute(cx, sim, sigs, max_per_day=3, cooldown=0):
    """One position at a time, max trades/day. Entry live at the M5 bar following the signal bar's close."""
    rows = []; busy_until = -1; perday = {}
    t = cx.t
    for s in sigs:
        i = s['i']
        close_time = t[i] + pd.Timedelta(minutes=15)
        i0 = sim.idx(close_time)
        if i0 <= busy_until: continue
        day = cx.m.day.values[i]
        if perday.get(day, 0) >= max_per_day: continue
        res = sim.run(s['d'], i0, s['sl'], s['tp'], s['kind'], limit=s['limit'], expiry=s['expiry'], invalid=s['invalid'], rr=s['rr'])
        if res is None: continue
        r, k, risk = res
        busy_until = k + cooldown; perday[day] = perday.get(day, 0) + 1
        rows.append((close_time, s['d'], r, risk, k))
    return pd.DataFrame(rows, columns=['time', 'd', 'r', 'risk', 'exit'])
