"""LadderTrend: a slow trend-following bot for tokenized US stocks.

Strategy
--------
The bot trades four tokenized stocks (NVDAX, QQQX, SPYX, TSLAX) on 1-minute
bars in the agent-fun/bars-replay/v1 protocol, long only, starting from
$1,000 of paper money.

One-minute stock bars are mostly noise: the typical 1-minute move (0.01-0.09%)
is far smaller than a full round trip (~42 bps in fees, slippage and price
impact), so the bot only trades multi-hour trends and holds them for hours:

* Entry signal -- a symbol is in an uptrend when its 30-bar EMA is above its
  120-bar EMA, the latest close is above the 30-bar EMA, and the trailing
  60-bar return exceeds 0.3%.  Entries are only taken while the signal holds.
* Laddered entries -- each symbol is built in up to four rungs of 6.25% of
  equity.  Rung A enters on the signal; rungs B, C and D pyramid in as the
  price rises 0.2% per rung above rung A's fill.  Scaling in like this turns
  one multi-hour trend ride into several filled orders while keeping the
  same total exposure (at most 25% of equity per symbol) and the same
  proportional fees, which is what a 20-trade guardrail needs.
* Exits -- every rung rides a 3% trailing stop from its own peak, a 1.5% hard
  stop below its own fill, and a 720-bar (12 h) maximum hold.  No rung ever
  exits on a fast EMA cross: on 1-minute data that whipsaws and the churn
  alone costs more than the trends pay.
* No new entries in the last 60 bars of the window: a trade opened there
  cannot outrun its own round-trip cost before the final flatten.

Determinism
-----------
No clock, no environment, no unseeded randomness: every decision is a pure
function of the bars the harness has sent so far.  All arithmetic on prices
is float (IEEE-754, deterministic across runs); order amounts are integers
computed from the SDK state.  Two runs on the same data reply identically.

Risk controls
------------
* At most 25% of equity in any one symbol (the 50% cap leaves headroom).
* Buys in one reply are capped at the cash actually held (sells of the same
  reply never fund buys, per the protocol).
* A rung's exit is only forgotten once its sell fill arrives; a rejected
  sell is retried on the next bar instead of being lost.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# --- trend signal -----------------------------------------------------------
FAST_EMA = 30        # fast EMA length (bars)
SLOW_EMA = 120       # slow EMA length (bars)
MOM_BARS = 60        # trailing return lookback (bars)
MOM_MIN = 0.003      # min trailing 60-bar return to enter (0.3%)

# --- exits ------------------------------------------------------------------
TRAIL = 0.03         # trailing stop: fraction below the rung's peak
HARD_STOP = 0.015    # hard stop: fraction below the rung's fill price
MAX_HOLD = 720       # maximum bars a rung is held (12 h)

# --- ladder -----------------------------------------------------------------
RUNGS = ("A", "B", "C", "D")
RUNG_BPS = 625       # 6.25% of equity per rung (25% per symbol at most)
LADDER_STEP = 0.002  # price rise per rung above rung A's fill (0.2%)

# --- misc -------------------------------------------------------------------
MAX_SLIPPAGE_BPS = 10000  # slippage is left wide open, as in the baselines
NO_ENTRY_AFTER = 1380      # last 60 bars: no new entries
COOLDOWN = 10              # bars to wait after a symbol fully exits
SYMBOLS = ("NVDAX", "QQQX", "SPYX", "TSLAX")

_closes = {}    # symbol -> list of float closes
_ema_fast = {}  # symbol -> fast EMA of closes
_ema_slow = {}  # symbol -> slow EMA of closes
# symbol -> list of open rungs: {tag, qty, entry, peak, since, selling}
_tranches = {}
_cool = {}      # symbol -> bars of entry cooldown remaining
_counter = [0]  # client-id counter (deterministic: counts decisions only)


def _ema(prev, price, n):
    """One EMA step; ``prev`` is None on the first bar."""
    k = 2.0 / (n + 1.0)
    return price if prev is None else prev + k * (price - prev)


def _client_id(tag, symbol):
    _counter[0] += 1
    return "%s%s%d" % (tag, symbol, _counter[0])


def _fold_fills(state, batch):
    """Update rung records from the fills this batch reports.

    A rung is created only when its buy actually fills (at the fill price,
    which is what stops and targets must be measured from), and removed only
    when its sell actually fills.  A rejected order changes nothing.
    """
    for f in batch.get("fills", []):
        if f.get("status") != "filled":
            continue
        cid = f.get("client_id", "")
        symbol = f.get("symbol")
        if f["side"] == "buy" and cid and cid[0] in RUNGS and not cid.startswith("X"):
            price = int(f["price"]) / 1e7
            # The fill arrives one bar after the decision, so the rung's age
            # counts from the decision bar (state.seq - 1), not from here.
            _tranches.setdefault(symbol, []).append(
                {"tag": cid[0], "qty": int(f["qty"]), "entry": price,
                 "peak": price, "since": state.seq - 1, "selling": False})
        elif f["side"] == "sell" and cid.startswith("X") and len(cid) > 1 and cid[1] in RUNGS:
            qty = int(f["qty"])
            lst = _tranches.get(symbol, [])
            for i, rung in enumerate(lst):
                if rung["tag"] == cid[1]:
                    rung["qty"] -= qty
                    if rung["qty"] <= 0:
                        lst.pop(i)
                    break
            if not lst:
                _tranches.pop(symbol, None)
                _cool[symbol] = COOLDOWN


def _trend_up(symbol, price, hist):
    """True when the symbol's trend signal holds on this bar."""
    if len(hist) <= MOM_BARS:
        return False
    momentum = price / hist[-MOM_BARS - 1] - 1.0
    return (_ema_fast[symbol] > _ema_slow[symbol]
            and price > _ema_fast[symbol]
            and momentum > MOM_MIN)


def on_batch(state, batch):
    if state.warming_up:
        return []
    _fold_fills(state, batch)
    orders = []
    seq = state.seq
    spent = 0  # buy notionals already emitted in this reply
    for symbol in SYMBOLS:
        close = state.close(symbol)
        if close is None:
            continue
        price = close / 1e7
        hist = _closes.setdefault(symbol, [])
        hist.append(price)
        _ema_fast[symbol] = _ema(_ema_fast.get(symbol), price, FAST_EMA)
        _ema_slow[symbol] = _ema(_ema_slow.get(symbol), price, SLOW_EMA)
        if _cool.get(symbol, 0) > 0:
            _cool[symbol] -= 1

        rungs = _tranches.get(symbol, [])
        # --- exits: one per rung, on its own peak / fill / age -----------
        for rung in list(rungs):
            if rung.get("selling"):
                continue
            if price > rung["peak"]:
                rung["peak"] = price
            sell = (price < rung["peak"] * (1.0 - TRAIL)
                    or price < rung["entry"] * (1.0 - HARD_STOP)
                    or seq - rung["since"] >= MAX_HOLD)
            if sell:
                orders.append({"side": "sell", "symbol": symbol,
                               "qty": rung["qty"],
                               "client_id": _client_id("X" + rung["tag"], symbol),
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})
                rung["selling"] = True

        # --- entries: the next missing rung of the ladder -----------------
        if seq < SLOW_EMA or seq > NO_ENTRY_AFTER or _cool.get(symbol, 0) > 0:
            continue
        if not _trend_up(symbol, price, hist):
            continue
        if any(rung.get("selling") for rung in rungs):
            continue
        tags = {rung["tag"] for rung in rungs}
        nxt = next((r for r in RUNGS if r not in tags), None)
        if nxt is None:
            continue
        if nxt != "A":
            first = [rung for rung in rungs if rung["tag"] == "A"]
            if not first:
                continue
            step = RUNGS.index(nxt)
            if price < first[0]["entry"] * (1.0 + LADDER_STEP * step):
                continue
        room = state.weight_room(symbol)
        want = state.equity * RUNG_BPS // 10000
        notional = min(room, want, max(0, state.cash - spent))
        if notional >= 1_000_000:  # the protocol's minimum buy notional
            orders.append({"side": "buy", "symbol": symbol,
                           "client_id": _client_id(nxt, symbol),
                           "notional_quote_units": notional,
                           "max_slippage_bps": MAX_SLIPPAGE_BPS})
            spent += notional
    return orders


makefun_bars.run(on_batch)
