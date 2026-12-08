# BTC Ledger: Trend Guard

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/raaihan/btc-ledger-trend-guard/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/raaihan/btc-ledger-trend-guard/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Entry for the [BTC Ledger](https://make.fun/competitions/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
bounty on make.fun: trade ETH, SOL and RAY against BTC over 288 fifteen-minute
candles and keep the most BTC. Score = final BTC × (1 − worst drawdown).

## Strategy

"Trend Guard" — buy-and-hold from the first candle (20% of holdings per
asset, 60% invested / 40% in BTC), a 4% trailing stop per position, and
breakout re-entry (12-candle high) after a stop-out. No entries in the last
8 steps. Full reasoning, backtests and robustness checks in
[STRATEGY.md](STRATEGY.md).

Backtested on the practice window with an exact replica of the grading
engine: **score 1.031** (final 1.045 BTC, worst drawdown 1.40%, 5 trades),
vs 1.000 for hold-only and 0.621 for the kit momentum baseline. On the
inverted down-trend twin it scores 0.944 (pure buy-and-hold: 0.822).

## Run it

```sh
python3 -P -s main.py < candles.ndjson
```

One JSON candle line in, one JSON decision out (`hold`, `buy` or `sell` with
`pct`). Pure stdlib, deterministic, no network, no files.

## Files

- `main.py` — the bot (entrypoint)
- `STRATEGY.md` — strategy write-up and backtest results
- `LICENSE` — MIT

## License

MIT — see [LICENSE](LICENSE).
