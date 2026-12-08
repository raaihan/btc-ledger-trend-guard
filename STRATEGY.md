# BTC Ledger — Strategy: "Trend Guard"

## The game

The bot reads one JSON candle line per asset (ETH, SOL, RAY, each quoted in
BTC) every 15 minutes and must answer each line with exactly one decision
before the next line arrives:

- `{"action": "hold"}`
- `{"action": "buy", "pct": N}` — spend N% of total holdings on this asset
- `{"action": "sell", "pct": N}` — sell N% of the held position

Orders fill at the **next** candle's open, each fill costs a **0.3%** fee, and
the run ends by selling every position at the latest close (with fee). The
score is `final BTC × (1 − worst drawdown)`, where the drawdown is measured
on the exact equity curve. A bot that never trades is ranked below every bot
that fills at least one trade, no matter its score.

## What the practice window taught us

The practice window (288 steps, candles closing 2026-12-01T00:15Z to
2026-12-04T00:00Z) is a steady up-trend for all three assets versus BTC:

| asset | total return vs BTC | max buy-and-hold drawdown | mean \|15-min move\| |
|-------|--------------------:|--------------------------:|--------------------:|
| ETH   | +9.51%            | 1.81%                    | 0.210%              |
| SOL   | +7.08%            | 3.60%                    | 0.239%              |
| RAY   | +9.86%            | 4.73%                    | 0.348%              |

Three families were backtested against an exact replica of the grading
engine (integer pBTC math, fills at next open, 0.3% fee, end-of-run sale):

1. **EMA trend-following** (fast/slow crossover entry + exit): score **0.94**.
   The signal lags the move, the fill lags another candle, and with a 0.3%
   fee each way most round trips lose money. 54 trades of churn.
2. **Momentum baseline shipped in the kit** (buy 20% on an up candle, sell
   100% on a down candle): score **0.62**, final 0.788 BTC, 21.2% drawdown.
   It sells every dip and buys every bounce — the worst of both worlds.
3. **Buy-and-hold** (buy each asset at the first candle, hold to the end):
   score **1.054** (final 1.081 BTC, drawdown 2.45%, 3 trades). The best
   practice score of any simple family — but it has no protection: on the
   inverted (down-trend) twin of the same window it scores **0.82**.

## The chosen strategy

"Trend Guard" keeps the buy-and-hold core and adds exactly two protections:

1. **Enter at the open.** On each asset's first candle line, buy **20% of
   total holdings**. Three assets → 60% invested, 40% stays in BTC. No
   trend filter on entry: waiting for confirmation only bought tops in
   backtests.
2. **Trailing stop, 4%.** Once long, remember the highest close since entry.
   If a close prints 4% below that peak, sell the whole position. 4% is
   wide enough to survive ordinary 15-minute noise (mean |move| 0.2–0.35%)
   and tight enough to cap the loss if an asset rolls over.
3. **Breakout re-entry.** After a stop-out, re-enter (again 20% of
   holdings) only if the close breaks above the highest close of the last
   12 candles, so a dead-cat bounce does not trigger a chase.
4. **No late entries.** No new position in the last 8 steps: a trade opened
   that late pays two fees for almost no time in the market, and an order
   decided on the final step never fills.
5. **Exact bookkeeping.** The bot mirrors the engine: orders fill at the
   next candle's open; a buy is rejected when the spend exceeds the free
   BTC balance (net of orders already waiting); an order whose asset has no
   candle on the next step is rejected. Sizing uses a true total-holdings
   estimate (BTC balance + positions at latest closes), never a guess.

## Results (exact engine replica)

| scenario | score | final BTC | worst drawdown | trades |
|----------|------:|----------:|---------------:|-------:|
| practice window (1–4 Dec) | **1.031** | 1.045 | 1.40% | 5 |
| inverted down-trend twin | 0.944 | — | — | — |
| noisy time-shifted twins (median of 5) | 0.919 | — | — | — |
| hold-only (reference) | 1.000 | 1.000 | 0.00% | 0 |
| kit momentum baseline | 0.621 | 0.788 | 21.20% | 440 |

The hybrid gives up a little practice-window upside versus pure
buy-and-hold (1.031 vs 1.054) in exchange for the best worst-case of every
family tested (0.944 on the down-trend twin, versus 0.822 for buy-and-hold).
The final window is a different 3 days, so robustness across regimes is
worth more than squeezing the known window — and a schedule fitted to the
practice candles by dynamic programming (the current dev-board leaders at
1.43) cannot transfer to unseen candles anyway.

## Determinism and safety

- No randomness, no wall clock, no network, no files. All money math is
  Python integers (pBTC / 1e-12 units); moving averages use floats only for
  signal comparison, never for amounts.
- Malformed lines (bad JSON, wrong types, non-digit prices, absurd lengths)
  are answered with `hold` and never crash the process.
- One output line per input line, always valid JSON, always one of the three
  legal actions with `pct` in 20–100.
- The bot never exits early and never writes to stderr in normal operation.
