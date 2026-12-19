//+------------------------------------------------------------------+
//|                                                 XAU_HTB_EA.mq5   |
//|  XAUUSD H1 Channel Breakout with Volatility Trail ("XAU-HTB")    |
//|  Implements: XAUUSD PROFESSIONAL PRICE ACTION EA - BLUEPRINT     |
//|  STATUS: research prototype. Not validated on MT5 real ticks.    |
//|  Do not trade live until the blueprint acceptance criteria pass. |
//+------------------------------------------------------------------+
#property copyright "XAU-HTB research prototype"
#property version   "1.00"
#property strict

#include <Trade\Trade.mqh>

//--- inputs (defaults = blueprint values; only the first six lines were researched)
input long   InpMagic              = 240001;   // Magic number
input int    InpChannelBars        = 192;      // Breakout lookback (H1 bars)
input int    InpATRPeriod          = 14;       // Wilder ATR period
input double InpTrailATRMult       = 5.0;      // Initial stop / trail distance in ATR
input int    InpMaxHoldBars        = 720;      // Time exit (H1 bars)
input double InpRiskPercent        = 0.5;      // Risk per trade, % of equity
input double InpMaxSpreadUSD       = 0.45;     // Spread cap at order time (price units)
input double InpMaxRiskUSD         = 120.0;    // Reject trades whose stop distance exceeds this
input int    InpEntryWindowMin     = 10;       // Minutes into the bar during which entry may fill
input int    InpMaxSlippagePts     = 50;       // Order deviation (points)
input double InpMaxFillSlipUSD     = 0.50;     // Log threshold for fill slippage
input double InpDailyLossPercent   = 2.0;      // Daily loss lock (% of day-start equity)
input double InpHaltDDPercent      = 10.0;     // Block entries when equity < peak by this %
input double InpKillDDPercent      = 15.0;     // Close all + disable when equity < peak by this %
input int    InpPauseAfterLosses   = 8;        // Consecutive losses before alert + pause (0=off)
input int    InpPauseDays          = 5;        // Pause length (calendar days)
input double InpMaxMarginUse       = 30.0;     // Max % of free margin the order may use
input int    InpRolloverStartHour  = 23;       // Server-time entry block start (hour)
input int    InpRolloverEndHour    = 1;        // Server-time entry block end (hour)
input bool   InpUseSession         = false;    // Optional session window
input int    InpSessionStartHour   = 10;       // Session start (server hour)
input int    InpSessionEndHour     = 20;       // Session end (server hour, inclusive)
input bool   InpUseNews            = false;    // Optional news block
input int    InpNewsMinutes        = 30;       // Minutes before/after event
input string InpNewsCsv            = "XAU_HTB_news.csv"; // Tester: one server-time datetime per line (Common\Files)
input double InpADXMin             = 0.0;      // Optional H1 ADX(14) gate (0 = off)
input bool   InpUseEMATrend        = false;    // Optional EMA50/EMA200 agreement filter
input bool   InpResetKill          = false;    // Set true once to clear a kill-switch state
input int    InpLogLevel           = 2;        // 0 errors, 1 trades, 2 decisions, 3 debug

//--- constants
#define BARS_NEEDED   800
#define MIN_HISTORY   700

//--- state
CTrade   g_trade;
datetime g_lastBar        = 0;
int      g_sigDir         = 0;       // pending signal: +1 buy, -1 sell, 0 none
datetime g_sigBar         = 0;       // open time of the bar in which the signal is valid
double   g_sigR           = 0.0;     // R computed at signal bar
int      g_attempts       = 0;
ulong    g_lastAttemptMs  = 0;
datetime g_dayStamp       = 0;
double   g_dayStartEq     = 0.0;
string   g_pfx;                      // global-variable prefix
datetime g_newsTimes[];              // tester news list
bool     g_newsLoaded     = false;
double   g_pendingIntended = 0.0;
bool     g_started        = false;   // start-up snapshot done
string   g_status         = "starting";
double   g_hh = 0, g_ll = 0, g_atr = 0, g_close1 = 0;
datetime g_panelTime      = 0;

//+------------------------------------------------------------------+
//| helpers: logging and global variables                            |
//+------------------------------------------------------------------+
void Log(const int lvl, const string msg)
  {
   if(InpLogLevel >= lvl)
      Print("[XAU-HTB] ", msg);
  }

string GVName(const string k) { return g_pfx + k; }
double GVGet(const string k, const double def)
  { return GlobalVariableCheck(GVName(k)) ? GlobalVariableGet(GVName(k)) : def; }
void   GVSet(const string k, const double v) { GlobalVariableSet(GVName(k), v); }

//+------------------------------------------------------------------+
//| find this EA's position                                          |
//+------------------------------------------------------------------+
bool FindPos(ulong &ticket, long &type, double &openPrice, double &sl, datetime &openTime)
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong t = PositionGetTicket(i);
      if(t == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      ticket    = t;
      type      = PositionGetInteger(POSITION_TYPE);
      openPrice = PositionGetDouble(POSITION_PRICE_OPEN);
      sl        = PositionGetDouble(POSITION_SL);
      openTime  = (datetime)PositionGetInteger(POSITION_TIME);
      return true;
     }
   return false;
  }

bool HasPos()
  {
   ulong t; long ty; double op, sl; datetime ot;
   return FindPos(t, ty, op, sl, ot);
  }

//+------------------------------------------------------------------+
//| indicators on a chronological MqlRates array (index n-1 = newest)|
//+------------------------------------------------------------------+
double TrueRange(const MqlRates &r[], const int i)
  {
   double hl = r[i].high - r[i].low;
   if(i == 0) return hl;
   double hc = MathAbs(r[i].high - r[i-1].close);
   double lc = MathAbs(r[i].low  - r[i-1].close);
   return MathMax(hl, MathMax(hc, lc));
  }

// Wilder ATR (SMA seed over first `period` true ranges), value at index `last`
double WilderATR(const MqlRates &r[], const int last, const int period)
  {
   double s = 0.0;
   for(int i = 1; i <= period; i++) s += TrueRange(r, i);
   double atr = s / period;
   for(int i = period + 1; i <= last; i++)
      atr += (TrueRange(r, i) - atr) / period;
   return atr;
  }

// Wilder ADX (ewm-style smoothing seeded by the first value), value at index `last`
double WilderADX(const MqlRates &r[], const int last, const int period)
  {
   double a = 1.0 / period;
   double atrS = TrueRange(r, 0), pS = 0.0, mS = 0.0, adx = 0.0;
   bool   seeded = false;
   for(int i = 1; i <= last; i++)
     {
      double up = r[i].high - r[i-1].high;
      double dn = r[i-1].low - r[i].low;
      double pdm = (up > dn && up > 0) ? up : 0.0;
      double mdm = (dn > up && dn > 0) ? dn : 0.0;
      atrS += a * (TrueRange(r, i) - atrS);
      pS   += a * (pdm - pS);
      mS   += a * (mdm - mS);
      double pdi = (atrS > 0) ? 100.0 * pS / atrS : 0.0;
      double mdi = (atrS > 0) ? 100.0 * mS / atrS : 0.0;
      double dx  = (pdi + mdi > 0) ? 100.0 * MathAbs(pdi - mdi) / (pdi + mdi) : 0.0;
      if(!seeded) { adx = dx; seeded = true; }
      else adx += a * (dx - adx);
     }
   return adx;
  }

double EMAat(const MqlRates &r[], const int last, const int period)
  {
   double k = 2.0 / (period + 1.0);
   double e = r[0].close;
   for(int i = 1; i <= last; i++) e += k * (r[i].close - e);
   return e;
  }

//+------------------------------------------------------------------+
//| gates                                                            |
//+------------------------------------------------------------------+
bool InHourWindow(const int hour, const int startH, const int endH, const bool endInclusive)
  {
   if(startH <= endH)
      return endInclusive ? (hour >= startH && hour <= endH) : (hour >= startH && hour < endH);
   // wraps midnight
   return endInclusive ? (hour >= startH || hour <= endH) : (hour >= startH || hour < endH);
  }

void LoadNewsCsv()
  {
   g_newsLoaded = true;
   ArrayResize(g_newsTimes, 0);
   int h = FileOpen(InpNewsCsv, FILE_READ | FILE_TXT | FILE_COMMON | FILE_ANSI);
   if(h == INVALID_HANDLE)
     {
      Log(0, "News CSV not found in Common\\Files: " + InpNewsCsv + " (news filter has no events)");
      return;
     }
   while(!FileIsEnding(h))
     {
      string line = FileReadString(h);
      StringTrimLeft(line); StringTrimRight(line);
      if(StringLen(line) < 10) continue;
      datetime t = StringToTime(line);
      if(t > 0)
        {
         int n = ArraySize(g_newsTimes);
         ArrayResize(g_newsTimes, n + 1);
         g_newsTimes[n] = t;
        }
     }
   FileClose(h);
   Log(1, "News CSV loaded: " + IntegerToString(ArraySize(g_newsTimes)) + " events");
  }

bool NewsBlocked(const datetime now)
  {
   if(!InpUseNews) return false;
   int win = InpNewsMinutes * 60;
   if(MQLInfoInteger(MQL_TESTER))
     {
      if(!g_newsLoaded) LoadNewsCsv();
      for(int i = 0; i < ArraySize(g_newsTimes); i++)
         if(MathAbs((long)(now - g_newsTimes[i])) <= win) return true;
      return false;
     }
   MqlCalendarValue vals[];
   int n = CalendarValueHistory(vals, now - win, now + win, NULL, "USD");
   if(n <= 0) return false;
   for(int i = 0; i < n; i++)
     {
      MqlCalendarEvent ev;
      if(!CalendarEventById(vals[i].event_id, ev)) continue;
      if(ev.importance == CALENDAR_IMPORTANCE_HIGH) return true;
     }
   return false;
  }

// weekday filter: forex/metal closed Sat, and Sunday before opening; broker handles actual hours
bool MarketDayOK(const datetime now)
  {
   MqlDateTime dt; TimeToStruct(now, dt);
   return !(dt.day_of_week == 6);
  }

//--- recent bars must be continuous (no gap > 2h except across a weekend)
bool RecentDataOK(const MqlRates &r[], const int last)
  {
   for(int i = last; i > last - 6; i--)
     {
      long gap = (long)(r[i].time - r[i-1].time);
      if(gap > 2 * 3600)
        {
         MqlDateTime d; TimeToStruct(r[i-1].time, d);
         bool weekend = (d.day_of_week == 5 || d.day_of_week == 6 || d.day_of_week == 0);
         if(!weekend) return false;
        }
     }
   return true;
  }

//+------------------------------------------------------------------+
//| account-level risk state                                         |
//+------------------------------------------------------------------+
void UpdateDayAndPeak()
  {
   double eq = AccountInfoDouble(ACCOUNT_EQUITY);
   datetime today = (datetime)(TimeCurrent() / 86400 * 86400);
   if(today != g_dayStamp)
     {
      g_dayStamp   = today;
      g_dayStartEq = eq;
     }
   double hwm = GVGet("hwm", 0.0);
   if(eq > hwm) GVSet("hwm", eq);
  }

bool RiskGatesPass(string &why)
  {
   double eq  = AccountInfoDouble(ACCOUNT_EQUITY);
   double hwm = GVGet("hwm", eq);
   if(GVGet("killed", 0.0) > 0.5) { why = "kill-switch active"; return false; }
   if(hwm > 0 && eq < hwm * (1.0 - InpHaltDDPercent / 100.0)) { why = "drawdown halt"; return false; }
   if(g_dayStartEq > 0 && eq < g_dayStartEq * (1.0 - InpDailyLossPercent / 100.0)) { why = "daily loss limit"; return false; }
   double pu = GVGet("pause_until", 0.0);
   if(pu > 0 && (double)TimeCurrent() < pu) { why = "loss-streak pause"; return false; }
   return true;
  }

void CheckKillSwitch()
  {
   if(GVGet("killed", 0.0) > 0.5) return;
   double eq  = AccountInfoDouble(ACCOUNT_EQUITY);
   double hwm = GVGet("hwm", eq);
   if(hwm > 0 && eq < hwm * (1.0 - InpKillDDPercent / 100.0))
     {
      GVSet("killed", 1.0);
      Log(0, "KILL SWITCH: equity " + DoubleToString(eq, 2) + " is below peak " + DoubleToString(hwm, 2));
      Alert("XAU-HTB: kill switch triggered, closing positions and disabling");
      ulong t; long ty; double op, sl; datetime ot;
      if(FindPos(t, ty, op, sl, ot)) g_trade.PositionClose(t);
     }
  }

//+------------------------------------------------------------------+
//| sizing                                                           |
//+------------------------------------------------------------------+
double CalcLots(const int dir, const double price, const double R, double &riskMoney)
  {
   riskMoney = AccountInfoDouble(ACCOUNT_EQUITY) * InpRiskPercent / 100.0;
   double profit = 0.0;
   ENUM_ORDER_TYPE ot = (dir > 0) ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   double target = (dir > 0) ? price - R : price + R;
   if(!OrderCalcProfit(ot, _Symbol, 1.0, price, target, profit))
     {
      Log(0, "OrderCalcProfit failed, err=" + IntegerToString(GetLastError()));
      return 0.0;
     }
   double lossPerLot = MathAbs(profit);
   if(lossPerLot <= 0) return 0.0;
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double vmin = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double vmax = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   double lots = MathFloor(riskMoney / lossPerLot / step + 1e-9) * step;
   if(lots < vmin)
     {
      Log(1, "Skip: lots " + DoubleToString(lots, 3) + " below minimum " + DoubleToString(vmin, 3) +
            " (risk money " + DoubleToString(riskMoney, 2) + ", loss/lot " + DoubleToString(lossPerLot, 2) + ")");
      return 0.0;
     }
   lots = MathMin(lots, vmax);
   int vd = (int)MathMax(0, MathRound(-MathLog10(step)));
   return NormalizeDouble(lots, vd);
  }

//+------------------------------------------------------------------+
//| signal evaluation on a newly opened H1 bar                       |
//+------------------------------------------------------------------+
// arm=false: compute and log the current state only (used once at start-up); no order is armed
void EvaluateSignal(const datetime barTime, const bool arm = true)
  {
   g_sigDir = 0; g_attempts = 0;
   MqlRates r[];
   ArraySetAsSeries(r, false);
   int got = CopyRates(_Symbol, PERIOD_H1, 0, BARS_NEEDED, r);
   if(got < MIN_HISTORY)
     {
      g_status = "waiting for H1 history (" + IntegerToString(got) + "/" + IntegerToString(MIN_HISTORY) + " bars)";
      g_lastBar = 0;   // retry on the next tick instead of waiting for the next bar
      Log(2, "Not enough history: " + IntegerToString(got));
      return;
     }
   int last = got - 2;          // bar 1 = last closed bar (index got-1 is the forming bar)
   if(!RecentDataOK(r, last)) { g_status = "blocked: data gap in recent bars"; Log(2, "Blocked: data gap in recent bars"); return; }

   double hh = -DBL_MAX, ll = DBL_MAX;
   for(int i = last - InpChannelBars; i <= last - 1; i++)
     {
      if(r[i].high > hh) hh = r[i].high;
      if(r[i].low  < ll) ll = r[i].low;
     }
   double atr   = WilderATR(r, last, InpATRPeriod);
   double close1 = r[last].close;
   int dir = 0;
   if(close1 > hh) dir = 1;
   else if(close1 < ll) dir = -1;

   string why = "";
   if(dir != 0)
     {
      double R = InpTrailATRMult * atr;
      MqlDateTime dt; TimeToStruct(TimeCurrent(), dt);
      if(!MarketDayOK(TimeCurrent())) why = "market day";
      else if(HasPos()) why = "position open";
      else if(InHourWindow(dt.hour, InpRolloverStartHour, InpRolloverEndHour, false)) why = "rollover window";
      else if(InpUseSession && !InHourWindow(dt.hour, InpSessionStartHour, InpSessionEndHour, true)) why = "session";
      else if(NewsBlocked(TimeCurrent())) why = "news";
      else if(InpADXMin > 0 && WilderADX(r, last, 14) < InpADXMin) why = "ADX gate";
      else if(InpUseEMATrend && ((dir > 0 && !(EMAat(r, last, 50) > EMAat(r, last, 200))) ||
                                 (dir < 0 && !(EMAat(r, last, 50) < EMAat(r, last, 200))))) why = "EMA trend";
      else if(r[last].time <= (datetime)(long)GVGet("last_exit_bar", 0.0)) why = "exit-bar cooldown";   // signal bar must close after the exit bar (as in the research)
      else if(R > InpMaxRiskUSD) why = "risk distance too large";
      else if(!RiskGatesPass(why)) { }
      if(why == "" && arm)
        {
         g_sigDir = dir; g_sigBar = barTime; g_sigR = R;
        }
     }
   g_hh = hh; g_ll = ll; g_atr = atr; g_close1 = close1;
   g_status = (dir == 0) ? "waiting for breakout"
              : (why != "" ? "breakout " + string(dir > 0 ? "BUY" : "SELL") + " blocked: " + why
                           : (arm ? "SIGNAL " + string(dir > 0 ? "BUY" : "SELL") + " armed, entering"
                                  : "breakout present at start; waits for next bar (start-up snapshot)"));
   Log(2, StringFormat("bar=%s close1=%.2f HH=%.2f LL=%.2f ATR=%.2f R=%.2f signal=%s block=%s",
                       TimeToString(barTime), close1, hh, ll, atr, InpTrailATRMult * atr,
                       dir > 0 ? "BUY" : (dir < 0 ? "SELL" : "NONE"), why == "" ? "-" : why));
   if(InpLogLevel >= 3)
     {
      for(int i = last; i > last - 20 && i >= 0; i--)
         Print("[XAU-HTB][dbg] ", TimeToString(r[i].time), " O=", r[i].open, " H=", r[i].high, " L=", r[i].low, " C=", r[i].close);
     }
  }

//+------------------------------------------------------------------+
//| order entry (called on ticks while a signal is pending)          |
//+------------------------------------------------------------------+
void TryEnter()
  {
   if(g_sigDir == 0) return;
   datetime now = TimeCurrent();
   if(now > g_sigBar + InpEntryWindowMin * 60)
     { Log(1, "Signal expired unfilled"); g_sigDir = 0; return; }
   if(g_attempts >= 3) { g_sigDir = 0; return; }
   ulong ms = GetTickCount64();
   if(g_attempts > 0 && ms - g_lastAttemptMs < 500) return;
   if(HasPos()) { g_sigDir = 0; return; }

   MqlTick tk;
   if(!SymbolInfoTick(_Symbol, tk)) return;
   double spread = tk.ask - tk.bid;
   if(spread > InpMaxSpreadUSD) { Log(3, "spread too wide: " + DoubleToString(spread, 3)); return; }  // keep waiting inside window

   int    dir   = g_sigDir;
   double R     = g_sigR;
   double price = (dir > 0) ? tk.ask : tk.bid;
   long   stopsLvl = SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL);
   double minDist  = stopsLvl * _Point;
   if(R < 3.0 * spread || R < minDist)
     { Log(1, "Skip: stop distance " + DoubleToString(R, 2) + " too small vs spread/stops level"); g_sigDir = 0; return; }

   double sl = (dir > 0) ? price - R : price + R;
   sl = NormalizeDouble(sl, _Digits);

   double riskMoney = 0;
   double lots = CalcLots(dir, price, R, riskMoney);
   if(lots <= 0) { g_sigDir = 0; return; }

   // margin check
   double margin = 0;
   ENUM_ORDER_TYPE ot = (dir > 0) ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   if(OrderCalcMargin(ot, _Symbol, lots, price, margin))
     {
      double freeM = AccountInfoDouble(ACCOUNT_MARGIN_FREE);
      if(margin > freeM * InpMaxMarginUse / 100.0)
        { Log(1, "Skip: margin " + DoubleToString(margin, 2) + " exceeds limit of free margin " + DoubleToString(freeM, 2)); g_sigDir = 0; return; }
     }

   g_attempts++; g_lastAttemptMs = ms;
   g_pendingIntended = price;
   bool ok = (dir > 0) ? g_trade.Buy(lots, _Symbol, 0.0, sl, 0.0, "XAU-HTB")
                       : g_trade.Sell(lots, _Symbol, 0.0, sl, 0.0, "XAU-HTB");
   uint rc = g_trade.ResultRetcode();
   if(!ok || (rc != TRADE_RETCODE_DONE && rc != TRADE_RETCODE_PLACED))
     {
      Log(0, "Order failed rc=" + IntegerToString((int)rc) + " " + g_trade.ResultRetcodeDescription() +
             " attempt " + IntegerToString(g_attempts));
      return;   // retry on a later tick within the window (max 3 attempts)
     }

   // verify position and stop
   ulong t; long ty; double op, psl; datetime pot;
   if(!FindPos(t, ty, op, psl, pot))
     { Log(0, "Order reported done but no position found"); return; }
   if(psl <= 0.0)
     {
      Log(0, "CRITICAL: position without stop, closing");
      Alert("XAU-HTB: position opened without stop, closing");
      g_trade.PositionClose(t);
      g_sigDir = 0;
      return;
     }
   double fillSlip = MathAbs(op - g_pendingIntended);
   if(fillSlip > InpMaxFillSlipUSD) Log(0, "Fill slippage " + DoubleToString(fillSlip, 2) + " above threshold");
   // store state for trailing / restart safety; R0 measured from actual fill
   double R0 = MathAbs(op - psl);
   GVSet("R0", R0);
   GVSet("entry_price", op);
   GVSet("entry_time", (double)pot);
   GVSet("entry_dir", (double)dir);
   GVSet("risk_money", riskMoney);
   GVSet("entry_spread", spread);
   Log(1, StringFormat("ENTRY %s lots=%.2f price=%.2f fill_slip=%.2f spread=%.2f R=%.2f SL=%.2f risk=%.2f equity=%.2f",
                       dir > 0 ? "BUY" : "SELL", lots, op, fillSlip, spread, R0, psl, riskMoney, AccountInfoDouble(ACCOUNT_EQUITY)));
   g_sigDir = 0;
  }

//+------------------------------------------------------------------+
//| trailing stop + time exit, once per new bar                      |
//+------------------------------------------------------------------+
void ManagePosition()
  {
   ulong t; long ty; double op, sl; datetime ot;
   if(!FindPos(t, ty, op, sl, ot)) return;
   int dir = (ty == POSITION_TYPE_BUY) ? 1 : -1;
   double R0 = GVGet("R0", 0.0);
   if(R0 <= 0.0) R0 = MathAbs(op - sl);          // fallback if state lost
   datetime entryTime = (datetime)(long)GVGet("entry_time", (double)ot);
   double entryPrice  = GVGet("entry_price", op);

   int entryShift = iBarShift(_Symbol, PERIOD_H1, entryTime, false);
   if(entryShift < 0) return;

   // time exit: close of bar (entry bar + MaxHold) has passed
   if(entryShift >= InpMaxHoldBars + 1)
     {
      Log(1, "Time exit after " + IntegerToString(entryShift) + " bars");
      GVSet("exit_reason", 2.0);
      g_trade.PositionClose(t);
      return;
     }

   // extreme since entry among closed bars (shift 1..entryShift)
   double E = entryPrice;
   if(entryShift >= 1)
     {
      if(dir > 0)
        {
         int idx = iHighest(_Symbol, PERIOD_H1, MODE_HIGH, entryShift, 1);
         if(idx >= 0) E = MathMax(E, iHigh(_Symbol, PERIOD_H1, idx));
        }
      else
        {
         int idx = iLowest(_Symbol, PERIOD_H1, MODE_LOW, entryShift, 1);
         if(idx >= 0) E = MathMin(E, iLow(_Symbol, PERIOD_H1, idx));
        }
     }
   double newSL = (dir > 0) ? MathMax(sl, E - R0) : MathMin(sl, E + R0);
   newSL = NormalizeDouble(newSL, _Digits);
   bool improved = (dir > 0) ? (newSL > sl + _Point / 2) : (newSL < sl - _Point / 2);
   if(!improved) return;

   // respect broker stop level relative to the current price
   MqlTick tk; if(!SymbolInfoTick(_Symbol, tk)) return;
   double minDist = SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * _Point;
   if(dir > 0 && newSL > tk.bid - minDist) newSL = NormalizeDouble(tk.bid - minDist, _Digits);
   if(dir < 0 && newSL < tk.ask + minDist) newSL = NormalizeDouble(tk.ask + minDist, _Digits);
   improved = (dir > 0) ? (newSL > sl + _Point / 2) : (newSL < sl - _Point / 2);
   if(!improved) return;

   if(g_trade.PositionModify(t, newSL, 0.0))
      Log(1, StringFormat("TRAIL %s SL %.2f -> %.2f (E=%.2f R0=%.2f)", dir > 0 ? "BUY" : "SELL", sl, newSL, E, R0));
   else
      Log(0, "PositionModify failed rc=" + IntegerToString((int)g_trade.ResultRetcode()) + " " + g_trade.ResultRetcodeDescription());
  }

//+------------------------------------------------------------------+
//| trade log: one CSV row per closed trade, plus streak accounting  |
//+------------------------------------------------------------------+
void LogClosedTrade(const ulong dealTicket)
  {
   double profit = HistoryDealGetDouble(dealTicket, DEAL_PROFIT) +
                   HistoryDealGetDouble(dealTicket, DEAL_SWAP) +
                   HistoryDealGetDouble(dealTicket, DEAL_COMMISSION);
   double exitPrice = HistoryDealGetDouble(dealTicket, DEAL_PRICE);
   double lots      = HistoryDealGetDouble(dealTicket, DEAL_VOLUME);
   datetime exitTime = (datetime)HistoryDealGetInteger(dealTicket, DEAL_TIME);
   int    dir        = (int)GVGet("entry_dir", 0);
   double entryPrice = GVGet("entry_price", 0);
   double R0         = GVGet("R0", 0);
   double riskMoney  = GVGet("risk_money", 0);
   datetime entryTime = (datetime)(long)GVGet("entry_time", 0);
   double resR = (R0 > 0 && dir != 0) ? (exitPrice - entryPrice) * dir / R0 : 0.0;
   double resRmoney = (riskMoney > 0) ? profit / riskMoney : 0.0;
   int barsHeld = (entryTime > 0) ? (int)((exitTime - entryTime) / 3600) : 0;

   string fn = "XAU_HTB_trades_" + IntegerToString((long)InpMagic) + ".csv";
   int h = FileOpen(fn, FILE_READ | FILE_WRITE | FILE_CSV | FILE_COMMON | FILE_ANSI, ';');
   if(h != INVALID_HANDLE)
     {
      if(FileSize(h) == 0)
         FileWrite(h, "open_time", "close_time", "dir", "entry", "exit", "R0", "lots",
                   "result_R_price", "result_R_money", "result_money", "spread_entry", "bars_held");
      FileSeek(h, 0, SEEK_END);
      FileWrite(h, TimeToString(entryTime, TIME_DATE | TIME_SECONDS), TimeToString(exitTime, TIME_DATE | TIME_SECONDS),
                dir > 0 ? "BUY" : "SELL", DoubleToString(entryPrice, _Digits), DoubleToString(exitPrice, _Digits),
                DoubleToString(R0, 2), DoubleToString(lots, 2), DoubleToString(resR, 3), DoubleToString(resRmoney, 3),
                DoubleToString(profit, 2), DoubleToString(GVGet("entry_spread", 0), 3), barsHeld);
      FileClose(h);
     }
   Log(1, StringFormat("EXIT %s price=%.2f result=%.2f (%.2fR price, %.2fR money) bars=%d",
                       dir > 0 ? "BUY" : "SELL", exitPrice, profit, resR, resRmoney, barsHeld));

   GVSet("last_exit_bar", (double)(((long)exitTime / 3600) * 3600));   // open time of the H1 bar in which the exit happened

   // consecutive-loss accounting
   double streak = GVGet("loss_streak", 0);
   if(profit < 0) streak += 1; else streak = 0;
   GVSet("loss_streak", streak);
   if(InpPauseAfterLosses > 0 && streak >= InpPauseAfterLosses)
     {
      GVSet("pause_until", (double)(TimeCurrent() + (long)InpPauseDays * 86400));
      GVSet("loss_streak", 0);
      Alert("XAU-HTB: ", IntegerToString((int)streak), " consecutive losses, pausing entries for ", IntegerToString(InpPauseDays), " days");
     }
  }

//+------------------------------------------------------------------+
void OnTradeTransaction(const MqlTradeTransaction &trans, const MqlTradeRequest &request, const MqlTradeResult &result)
  {
   if(trans.type != TRADE_TRANSACTION_DEAL_ADD) return;
   ulong deal = trans.deal;
   if(!HistoryDealSelect(deal)) return;
   if(HistoryDealGetString(deal, DEAL_SYMBOL) != _Symbol) return;
   if(HistoryDealGetInteger(deal, DEAL_MAGIC) != InpMagic) return;
   if((ENUM_DEAL_ENTRY)HistoryDealGetInteger(deal, DEAL_ENTRY) != DEAL_ENTRY_OUT) return;
   LogClosedTrade(deal);
  }

//--- on-chart status panel (updated at most once per second)
void UpdatePanel()
  {
   datetime now = TimeCurrent();
   if(now == g_panelTime) return;
   g_panelTime = now;
   MqlTick tk; double spr = 0;
   if(SymbolInfoTick(_Symbol, tk)) spr = tk.ask - tk.bid;
   string why = "";
   RiskGatesPass(why);
   string txt = "XAU-HTB  (H1 channel breakout, " + IntegerToString(InpChannelBars) + " bars, " + DoubleToString(InpTrailATRMult, 1) + "xATR trail)\n";
   txt += "Status: " + g_status + "\n";
   if(g_hh > 0)
      txt += StringFormat("Last closed H1: %.2f   Buy above %.2f   Sell below %.2f   ATR %.2f   stop would be %.2f\n",
                          g_close1, g_hh, g_ll, g_atr, InpTrailATRMult * g_atr);
   txt += StringFormat("Spread %.2f (cap %.2f)   Equity %.2f   Risk %.2f%%\n", spr, InpMaxSpreadUSD, AccountInfoDouble(ACCOUNT_EQUITY), InpRiskPercent);
   txt += "AutoTrading: " + string(TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) ? "ON" : "OFF  (enable the toolbar button)") +
          "   Account gates: " + (why == "" ? "OK" : why) + "\n";
   txt += "Next evaluation: when the next H1 bar opens (" + TimeToString(g_lastBar + 3600, TIME_DATE | TIME_MINUTES) + " server time)";
   Comment(txt);
  }

//+------------------------------------------------------------------+
int OnInit()
  {
   if(StringFind(_Symbol, "XAU") < 0 && StringFind(_Symbol, "GOLD") < 0)
     Print("[XAU-HTB] WARNING: symbol ", _Symbol, " does not look like gold; this EA was researched on XAUUSD only");
   if(Period() != PERIOD_H1)
     Print("[XAU-HTB] NOTE: attach to any chart; logic always uses H1 bars of ", _Symbol);
   if(!MQLInfoInteger(MQL_TESTER) && !TerminalInfoInteger(TERMINAL_TRADE_ALLOWED))
      Print("[XAU-HTB] WARNING: AutoTrading is OFF in the terminal toolbar; the EA will run but cannot place orders until you enable it");
   if(InpChannelBars < 10 || InpATRPeriod < 2 || InpTrailATRMult <= 0 || InpRiskPercent <= 0 || InpRiskPercent > 5)
     { Print("[XAU-HTB] Invalid inputs"); return INIT_PARAMETERS_INCORRECT; }
   // make sure the symbol is in Market Watch and ask the terminal to load H1 history; do not abort if it is still loading
   SymbolSelect(_Symbol, true);
   {
      MqlRates warm[];
      int w = CopyRates(_Symbol, PERIOD_H1, 0, BARS_NEEDED, warm);
      if(w < MIN_HISTORY)
         Print("[XAU-HTB] WARNING: only ", w, " H1 bars available right now; history is still loading. The EA will keep retrying.");
   }

   g_pfx = "XAUHTB_" + IntegerToString((long)InpMagic) + "_" + _Symbol + "_";
   if(MQLInfoInteger(MQL_TESTER)) g_pfx = "TST_" + g_pfx;      // keep tester state separate
   g_trade.SetExpertMagicNumber(InpMagic);
   g_trade.SetDeviationInPoints(InpMaxSlippagePts);
   g_trade.SetAsyncMode(false);
   long fm = SymbolInfoInteger(_Symbol, SYMBOL_FILLING_MODE);
   if((fm & SYMBOL_FILLING_FOK) != 0)      g_trade.SetTypeFilling(ORDER_FILLING_FOK);
   else if((fm & SYMBOL_FILLING_IOC) != 0) g_trade.SetTypeFilling(ORDER_FILLING_IOC);
   else                                    g_trade.SetTypeFilling(ORDER_FILLING_RETURN);

   if(MQLInfoInteger(MQL_TESTER))
     {
      GlobalVariableDel(GVName("hwm")); GlobalVariableDel(GVName("killed")); GlobalVariableDel(GVName("loss_streak"));
      GlobalVariableDel(GVName("pause_until")); GlobalVariableDel(GVName("last_exit_bar"));
     }
   if(InpResetKill) { GVSet("killed", 0.0); GVSet("hwm", AccountInfoDouble(ACCOUNT_EQUITY)); Print("[XAU-HTB] Kill-switch cleared; set InpResetKill=false"); }
   if(GVGet("hwm", 0.0) <= 0) GVSet("hwm", AccountInfoDouble(ACCOUNT_EQUITY));
   g_dayStamp = 0; UpdateDayAndPeak();
   g_lastBar = iTime(_Symbol, PERIOD_H1, 0);        // do not act on the bar that is already open at start
   Log(1, StringFormat("Init OK: %s channel=%d ATR=%d trail=%.1f risk=%.2f%% maxSpread=%.2f", _Symbol,
                       InpChannelBars, InpATRPeriod, InpTrailATRMult, InpRiskPercent, InpMaxSpreadUSD));
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   Comment("");
   Log(1, "Deinit reason=" + IntegerToString(reason));
  }

//+------------------------------------------------------------------+
void OnTick()
  {
   UpdateDayAndPeak();
   CheckKillSwitch();
   if(GVGet("killed", 0.0) > 0.5) return;

   datetime bt = iTime(_Symbol, PERIOD_H1, 0);
   if(bt == 0) { g_status = "waiting for H1 bars"; UpdatePanel(); return; }
   if(!g_started)
     {
      // start-up snapshot: show the live state immediately, never arms an order
      g_started = true;
      g_lastBar = bt;
      if(!HasPos()) EvaluateSignal(bt, false);
      else g_status = "position open, trailing stop";
     }
   else if(bt != g_lastBar)
     {
      g_lastBar = bt;
      if(HasPos()) { g_sigDir = 0; ManagePosition(); g_status = "position open, trailing stop"; }
      else         EvaluateSignal(bt, true);
     }
   if(g_sigDir != 0 && !HasPos()) TryEnter();
   UpdatePanel();
  }
//+------------------------------------------------------------------+
