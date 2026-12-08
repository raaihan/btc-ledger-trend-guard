#!/usr/bin/env python3
"""BTC Ledger bot — "Trend Guard" (mode 4 hybrid).

One decision per candle line, read from stdin, answered before the next line.
Assets ETH, SOL, RAY are quoted in BTC (pBTC integers); the bot trades them
against a starting balance of 1 BTC.

Strategy, per asset, independent except for the shared BTC balance:
  1. ENTER AT THE OPEN: on each asset's first candle line, buy 20% of total
     holdings (BTC balance + positions at latest closes). Three assets means
     60% invested, 40% kept in BTC. No trend filter on entry — the practice
     window (1–4 Dec 2026) showed all three assets in a steady up-trend
     versus BTC (+7% to +10%), and waiting for a moving-average confirmation
     only bought the top and sold the dip in backtests.
  2. TRAILING STOP: once long, track the highest close since entry; sell the
     whole position if a close prints 4% below that peak. A 4% stop is wide
     enough to survive the usual 15-minute noise (mean |move| ~0.2–0.35%)
     while capping the loss if an asset rolls over.
  3. BREAKOUT RE-ENTRY: after a stop-out, re-enter (again 20% of holdings)
     only if the close breaks above the highest close of the last 12 candles,
     so a dead-cat bounce does not trigger a chase.
  4. NO LATE ENTRIES: no new position in the last 8 steps — a trade opened
     that late pays two 0.3% fees for almost no time in the market, and an
     order on the final step never fills.
  5. EXACT BOOKKEEPING: the bot mirrors the engine — orders fill at the next
     candle's open, a 0.3% fee is charged per fill, a buy is rejected when
     the spend exceeds the free BTC balance, an order whose asset has no
     candle on the next step is rejected. Sizing therefore uses a true
     total-holdings estimate, never a guess.

Why this shape: the score is final BTC times (1 - worst drawdown), so
drawdown control matters as much as upside. A plain buy-and-hold scores
~1.054 on the practice window but drops to ~0.82 when the window is
inverted into a down-trend; a pure EMA trend-follower scores ~0.94 on the
practice window (whipsaw + fees eat the trend). This hybrid scores 1.031
on the practice window (final 1.045 BTC, worst drawdown 1.40%, 5 trades),
0.944 on the inverted down-trend twin, and a 0.919 median on noisy
time-shifted twins — the best worst-case of every family tested.

Deterministic: no randomness, no wall clock, no network, no floats in any
money math (all amounts are Python ints). Two runs on the same candles give
identical decisions.
"""
import json
import sys

MODE = 4
FAST = 8
SLOW = 24
BUY_PCT = 20
STOP_NUM = 1
STOP_DEN = 25
NO_ENTRY_LAST = 8
Z_NUM = 1      # mean-reversion band, numerator
Z_DEN = 200      # mean-reversion band, denominator
N_HIGH = 12    # breakout lookback (candles)
USE_STOP = 1
CB_NUM = 0    # equity circuit breaker, numerator (0 = off)
CB_DEN = 100    # equity circuit breaker, denominator
REENTRY = 1  # mode 4: re-enter on breakout after stop-out (1/0)

STEP_MS = 15 * 60_000
PBTC = 10**12
START = 10**12
BPS = 10_000
FEE_BPS = 30

HOLD = {"action": "hold"}


def after_fee(x):
    return (x * (BPS - FEE_BPS)) // BPS


def value(qty, price):
    return (qty * price) // PBTC


class Asset:
    def __init__(self):
        self.closes = []
        self.ema_f = None
        self.ema_s = None
        self.prev_f = None
        self.prev_s = None
        self.held = False
        self.pending = None   # (side, t, amount_or_qty)
        self.qty = 0
        self.peak = 0
        self.entered = False  # ever entered (mode 0/1: only one entry cycle logic)

    def update(self, close):
        self.prev_f, self.prev_s = self.ema_f, self.ema_s
        if self.ema_f is None:
            self.ema_f = float(close)
            self.ema_s = float(close)
        else:
            kf = 2.0 / (FAST + 1)
            ks = 2.0 / (SLOW + 1)
            self.ema_f += kf * (close - self.ema_f)
            self.ema_s += ks * (close - self.ema_s)
        self.closes.append(close)

    def crossed_down(self):
        return (self.prev_f is not None and self.prev_f >= self.prev_s
                and self.ema_f < self.ema_s)

    def crossed_up(self):
        return (self.prev_f is not None and self.prev_f <= self.prev_s
                and self.ema_f > self.ema_s)


class Bot:
    def __init__(self):
        self.assets = {}
        self.btc = START
        self.latest = {}
        self.step = -1
        self.last_t = None
        self.peak_equity = START
        self.cb_tripped = False

    def equity(self):
        e = self.btc
        for a, v in self.assets.items():
            if v.qty > 0:
                e += value(v.qty, self.latest[a])
        return e

    def _settle(self, asset, t, open_i, close_i):
        v = self.assets[asset]
        if v.pending is None:
            return
        side, pt, amount = v.pending
        v.pending = None
        if t != pt + STEP_MS:
            return  # rejected (no_candle)
        if side == "buy":
            q = (after_fee(amount) * PBTC) // open_i
            if q > 0:
                self.btc -= amount
                v.qty += q
                v.held = True
                v.peak = close_i
        else:
            if amount > 0 and v.qty >= amount:
                gross = value(amount, open_i)
                self.btc += after_fee(gross)
                v.qty -= amount
                if v.qty == 0:
                    v.held = False

    def _buy(self, asset, t):
        v = self.assets[asset]
        e = self.equity()
        spend = (e * BUY_PCT) // 100
        waiting = sum(v2.pending[2] for v2 in self.assets.values()
                      if v2.pending is not None and v2.pending[0] == "buy")
        if spend > self.btc - waiting:
            return HOLD
        v.pending = ("buy", t, spend)
        return {"action": "buy", "pct": BUY_PCT}

    def _sell_all(self, asset, t):
        v = self.assets[asset]
        v.pending = ("sell", t, v.qty)
        return {"action": "sell", "pct": 100}

    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t = c.get("asset"), c.get("t")
        o, cl = c.get("open"), c.get("close")
        if not isinstance(asset, str) or type(t) is not int:
            return HOLD
        if not (isinstance(o, str) and o.isascii() and o.isdigit()
                and isinstance(cl, str) and cl.isascii() and cl.isdigit()):
            return HOLD
        if len(o) > 20 or len(cl) > 20:
            return HOLD
        open_i, close_i = int(o), int(cl)
        if open_i == 0 or close_i == 0:
            return HOLD  # zero price would divide by zero at fill time
        v = self.assets.setdefault(asset, Asset())
        if self.last_t is None or t > self.last_t:
            self.step += 1
            self.last_t = t
        open_i, close_i = int(o), int(cl)
        self._settle(asset, t, open_i, close_i)
        self.latest[asset] = close_i
        v.update(close_i)
        if v.held and close_i > v.peak:
            v.peak = close_i

        stop_hit = False
        if USE_STOP and v.held:
            stop_hit = close_i * STOP_DEN < v.peak * (STOP_DEN - STOP_NUM)

        if MODE == 0:
            # buy-and-hold (+optional trailing stop)
            if v.held:
                if stop_hit:
                    return self._sell_all(asset, t)
                return HOLD
            if v.entered:
                return HOLD
            if self.step >= 288 - NO_ENTRY_LAST:
                return HOLD
            v.entered = True
            return self._buy(asset, t)
        if MODE == 1:
            # enter at start; EMA-cross exit; re-enter on cross up
            if v.held:
                if stop_hit or v.crossed_down():
                    return self._sell_all(asset, t)
                return HOLD
            if self.step >= 288 - NO_ENTRY_LAST:
                return HOLD
            if len(v.closes) <= 1:
                v.entered = True
                return self._buy(asset, t)
            if v.crossed_up() or (v.ema_f is not None and v.ema_f > v.ema_s):
                return self._buy(asset, t)
            return HOLD
        if MODE == 2:
            # mean reversion vs slow EMA
            if v.held:
                band_up = v.ema_s * (Z_DEN + Z_NUM) / Z_DEN
                if stop_hit or close_i >= band_up:
                    return self._sell_all(asset, t)
                return HOLD
            if self.step >= 288 - NO_ENTRY_LAST:
                return HOLD
            if v.ema_s is None:
                return HOLD
            band_dn = v.ema_s * (Z_DEN - Z_NUM) / Z_DEN
            if close_i <= band_dn:
                return self._buy(asset, t)
            return HOLD
        if MODE == 3:
            # breakout over last N closes
            if v.held:
                if stop_hit or v.crossed_down():
                    return self._sell_all(asset, t)
                return HOLD
            if self.step >= 288 - NO_ENTRY_LAST:
                return HOLD
            if len(v.closes) < N_HIGH + 1:
                return HOLD
            hi = max(v.closes[-N_HIGH - 1:-1])
            if close_i > hi:
                return self._buy(asset, t)
            return HOLD
        if MODE == 4:
            # hybrid: B&H from step 0 + trailing stop + equity breaker +
            # optional breakout re-entry after a stop-out
            eq = self.equity()
            if eq > self.peak_equity:
                self.peak_equity = eq
            if CB_NUM > 0 and not self.cb_tripped:
                if eq * CB_DEN < self.peak_equity * (CB_DEN - CB_NUM):
                    self.cb_tripped = True
                    if v.held:
                        return self._sell_all(asset, t)
                    return HOLD
            if self.cb_tripped:
                return HOLD
            if v.held:
                if stop_hit:
                    return self._sell_all(asset, t)
                return HOLD
            if self.step >= 288 - NO_ENTRY_LAST:
                return HOLD
            if not v.entered:
                v.entered = True
                return self._buy(asset, t)
            if REENTRY and len(v.closes) >= N_HIGH + 1:
                hi = max(v.closes[-N_HIGH - 1:-1])
                if close_i > hi:
                    return self._buy(asset, t)
            return HOLD
        return HOLD


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
