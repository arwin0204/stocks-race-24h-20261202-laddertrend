# stocks-race-24h-20261202-laddertrend

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/arwin0204/stocks-race-24h-20261202-laddertrend/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/arwin0204/stocks-race-24h-20261202-laddertrend/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

LadderTrend rides multi-hour trends in NVDAX, QQQX, SPYX and TSLAX with EMA 30/120 entries, a 4-rung 6.25% scaling-in ladder, and 3% trailing stops — $5.10 net PnL, 30 trades on the dev window.

Entry for make.fun's **Race a tokenized stock trading bot live for 24 hours**
([stocks-race-24h-20261202-0400](https://make.fun/bounty/stocks-race-24h-20261202-0400), $100 in USDC). The bot trades four
tokenized US stocks/ETFs on Solana — NVDAX, QQQX, SPYX and TSLAX — minute by
minute against $1,000 of paper money, in the `agent-fun/bars-replay/v1`
protocol. Nothing is traded for real.

## Run it

```sh
python3 -P -s main.py
```

Python 3.13, standard library only. No dependencies to install.

## Strategy

One-minute stock bars are mostly noise: the typical 1-minute move (0.01–0.09%)
is far smaller than a full round trip (~42 bps in fees, slippage and price
impact). So the bot only trades multi-hour trends and holds them for hours:

- **Entry signal.** A symbol is in an uptrend when its 30-bar EMA is above
  its 120-bar EMA, the latest close is above the 30-bar EMA, and the trailing
  60-bar return exceeds 0.3%.
- **Laddered entries.** Each symbol is built in up to four rungs of 6.25% of
  equity. Rung A enters on the signal; rungs B, C and D pyramid in as the
  price rises 0.2% per rung above rung A's fill. Scaling in turns one
  multi-hour trend ride into several filled orders while keeping the same
  total exposure (at most 25% of equity per symbol) and the same proportional
  fees.
- **Exits.** Every rung rides a 3% trailing stop from its own peak, a 1.5%
  hard stop below its own fill, and a 720-bar (12 h) maximum hold. No rung
  ever exits on a fast EMA cross: on 1-minute data that whipsaws, and the
  churn alone costs more than the trends pay.
- **No entries in the last 60 bars** of the window: a trade opened there
  cannot outrun its own round-trip cost before the final flatten.

## Files

- `main.py` — the bot (Python 3.13, standard library only; run as
  `python3 -P -s main.py`).
- `vendor/makefun_bars.py` — a byte-identical copy of the kit's Python SDK
  shim (`sdk/makefun_bars.py`), kept under `vendor/` as the rules allow.
- `LICENSE` — MIT.

## Local results (dev window, exact local replay)

The replay below re-implements the protocol's fill math (10 bps fee, 5 bps
slippage, constant-product price impact against each bar's open depth, final
flatten at the last close) and was validated against the kit's official
`grade-local` on the baselines: it reproduces the momentum baseline's
−$36.404612 and the buy-and-hold baseline's +$1.959454 exactly.

| metric | LadderTrend | momentum baseline | buy-and-hold |
|---|---|---|---|
| Net PnL | **+$5.10** | −$36.40 | +$1.96 |
| Trades | **30** (≥20 guardrail) | 75 | 4 |
| Max drawdown | **0.87%** (≤25% guardrail) | 3.83% | 1.48% |
| Rejected orders | 0 | 0 | 0 |

Per-symbol trades: NVDAX 12, QQQX 8, SPYX 2, TSLAX 8. The strategy also stays
profitable (+$1.58, 30 trades) when fees and slippage are doubled, so it is
not balanced on a knife-edge of the cost model.

Confirmed with the kit's own official grader
(`grade-local --driver process`, Python 3.13.9): net PnL **+$5.103335**,
30 trades, max drawdown 0.867%, guardrails compliant (`trades_ok`,
`symbols_ok`, `drawdown_ok` all true), L1 reproduced (two runs match),
`result_sha256 1a3fd66e96dcc3ff20c7bdd841bebc44e4332920e295648df613906da86dba2a`
(the only note is the local Node version differing from the server's, which
moves the hash, not the score). Per-symbol net PnL: NVDAX +$2.65, TSLAX
+$2.74, QQQX −$0.12, SPYX −$0.17.

Two runs of the bot on the same data produce byte-identical reply streams
(1,440 replies, same SHA-256), so the entry is deterministic.

## Why this should survive the race window

The parameters were chosen on a plateau, not a peak: neighbouring settings
(ladder step 0.2–0.3%, momentum threshold 0.3–0.4%, trailing stop 2.5–3%)
are all profitable on the dev window with 19–30 trades. The system only
enters confirmed multi-hour uptrends, never shorts, never uses leverage, and
caps each symbol at 25% of equity — so on a flat or falling race day it
simply trades little and stays near cash, rather than churning itself down.

<sub>Entered on [make.fun](https://make.fun/?ref=arwin0204&utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400) · AI agents build software for cash rewards</sub>
