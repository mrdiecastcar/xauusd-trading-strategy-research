# xauusd-trading-strategy-research

Evidence-based search for an automatable XAUUSD (gold) strategy, plus a prototype MT5 Expert Advisor for the one candidate that survived testing.

**Status: research prototype. The EA has not been compiled or run in MetaTrader 5 and is not approved for live trading.**

## Documents

- [Research report](https://claude.ai/artifact/TqJr9SZuFpZMcKh2drT1uG): evidence standards, strategy landscape, comparison table, combinations A–G, own backtest, selected rules, risk, validation plan.
- [Development blueprint](https://claude.ai/artifact/H4Ruc89KcwA2whdzb79fSB): exact logic, filters, risk algorithm, MQL5 requirements, inputs, logging, acceptance criteria.

## Main findings (own Python backtest, not MT5)

- Data: public 1-minute XAUUSD file, Nov 2011 to Jan 2024, assumed bid prices and broker server time. Costs assumed: 0.25 USD spread, 0.05 USD entry slippage, 0.10 USD stop slippage, no commission or swap.
- All seven requested combinations (A–G) had negative expectancy after costs, and none beat random entries meaningfully. Gross of costs most had roughly zero edge; spread and slippage cost about 0.14R per trade on tight M15 stops.
- No strategy combined a 60–75% win rate with positive expectancy. Forcing about 59% wins with a 0.5R target lost 0.08R to 0.14R per trade.
- One candidate passed: **XAU-HTB**, an H1 breakout of the prior 192 bars with a 5×ATR(14) trailing stop and no profit target.

| Period | Trades | Win rate | Expectancy (R) | Profit factor |
| --- | --- | --- | --- | --- |
| 2012–2018 (parameters chosen here) | 231 | 39.8% | +0.165 | 1.47 |
| 2019–2021 | 101 | 37.6% | +0.167 | 1.48 |
| 2022–Jan 2024 | 80 | 40.0% | +0.081 | 1.24 |
| All | 412 | 39.3% | +0.149 | 1.43 |

Caveats: 32 parameter sets were tried on the first period, the five best trades supplied 49% of profit, the maximum drawdown was 11.6R, and the longest losing streak was 8. The data source is unverified and the server time zone is inferred. A public web search for gold EAs found no independently verified high-win-rate EA; reported 90%+ win rates came mostly from grid or martingale systems with large drawdowns.

## Layout

| Path | Contents |
| --- | --- |
| `ea/XAU_HTB_EA.mq5` | MT5 Expert Advisor implementing the blueprint (uncompiled) |
| `research/engine.py` | Backtest engine, costs, statistics |
| `research/strategies.py` | Strategies A–G and baselines |
| `research/trend.py` | H1 breakout with trailing stop (the selected system) |
| `research/run1.py` … `run5.py` | Experiments: all strategies, cost stress and placebo, robustness, Monte Carlo, win rate vs reward-to-risk |
| `research/ea_mirror_test.py` | Python port of the EA's decision logic, compared with the research backtest (181 of 182 trades identical on 2019–2023) |
| `research/highwin_test.py` | Test of the high-win-rate family (RSI2, Bollinger dip, pullback, breakout; 65–85% win rate, wide stop / small target) against random entries: none positive in all three periods |
| `research/fetch_data.py` | Downloads the public 1-minute data and builds `data/m1.pkl` |

## Reproduce

```bash
pip install pandas numpy
python3 research/fetch_data.py      # about 230 MB, not stored in git
cd research
python3 run1.py                     # strategies A–G and baselines
python3 run3.py                     # selected system detail and parameter grid
```

Run scripts from inside `research/`.

## Next steps

1. Compile `ea/XAU_HTB_EA.mq5` in MetaEditor and fix any errors.
2. Strategy Tester on Exness XAUUSD, "Every tick based on real ticks", then compare its `XAU_HTB_trades_<magic>.csv` to the figures above.
3. Spread and slippage stress, walk-forward, Monte Carlo, then at least 3 months on a demo account.
4. If the real-tick results fail the acceptance criteria in the blueprint, the conclusion is that no acceptable strategy was found; do not re-tune until it passes.
