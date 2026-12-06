# Benchmark report: adversarial market making

Profile `sample`: 12 seeds (1001..1012), 1500 steps per run, 288 runs, 81.3 s.

PnL and drawdown are in tick x lot units, marked to the true fair value. Sharpe = mean/std of 100-step equity changes (not annualised). `halts` = runs in which the risk gateway's drawdown kill-switch fired.

## 1. Results by scenario (mean over seeds)

| scenario | agent | PnL | PnL std | max DD | Sharpe | halts |
|---|---|---:|---:|---:|---:|---:|
| calm | **fixed** | 5,322 | 372 | 230 | 3.24 | 0/12 |
| calm | microprice | 4,417 | 262 | 75 | 4.79 | 0/12 |
| calm | as_only | 4,480 | 252 | 84 | 4.80 | 0/12 |
| calm | adaptive | 4,291 | 172 | 71 | 5.22 | 0/12 |
| informed | **fixed** | 4,816 | 675 | 608 | 1.50 | 0/12 |
| informed | microprice | 4,438 | 360 | 129 | 3.89 | 0/12 |
| informed | as_only | 4,215 | 244 | 85 | 4.45 | 0/12 |
| informed | adaptive | 4,067 | 142 | 59 | 4.98 | 0/12 |
| toxic_bursts | fixed | -1,907 | 828 | 2,526 | -0.33 | 10/12 |
| toxic_bursts | microprice | -2,063 | 490 | 2,440 | -0.43 | 10/12 |
| toxic_bursts | as_only | 227 | 517 | 817 | 0.09 | 0/12 |
| toxic_bursts | **adaptive** | 2,306 | 407 | 220 | 1.48 | 0/12 |
| jumps | **fixed** | 1,789 | 1,982 | 1,305 | 0.46 | 0/12 |
| jumps | microprice | 1,071 | 884 | 802 | 0.33 | 0/12 |
| jumps | as_only | 953 | 356 | 554 | 0.36 | 0/12 |
| jumps | adaptive | 1,437 | 382 | 288 | 0.81 | 0/12 |
| regime_switch | fixed | -851 | 1,048 | 2,466 | -0.10 | 8/12 |
| regime_switch | microprice | -961 | 1,126 | 2,230 | -0.11 | 8/12 |
| regime_switch | as_only | 1,628 | 706 | 811 | 0.59 | 0/12 |
| regime_switch | **adaptive** | 2,403 | 421 | 374 | 1.24 | 0/12 |
| spoofer | **fixed** | 4,882 | 552 | 238 | 2.92 | 0/12 |
| spoofer | microprice | 1,000 | 188 | 125 | 1.14 | 0/12 |
| spoofer | as_only | 4,377 | 245 | 51 | 6.09 | 0/12 |
| spoofer | adaptive | 4,211 | 189 | 42 | 5.88 | 0/12 |

## 2. Adaptive vs each baseline, paired on identical seeds

| scenario | vs fixed: wins / PnL diff | vs microprice: wins / PnL diff | vs as_only: wins / PnL diff | DD vs as_only |
|---|---|---|---|---|
| calm | 0/12, -19% | 2/12, -3% | 0/12, -4% | -16% |
| informed | 0/12, -16% | 1/12, -8% | 2/12, -4% | -31% |
| toxic_bursts | 12/12, +221% | 12/12, +212% | 12/12, +916% | -73% |
| jumps | 4/12, -20% | 9/12, +34% | 11/12, +51% | -48% |
| regime_switch | 12/12, +383% | 12/12, +350% | 11/12, +48% | -54% |
| spoofer | 2/12, -14% | 12/12, +321% | 0/12, -4% | -18% |
| **all** | **30/72** | **48/72** | **36/72** | |

## 3. Ablation: what each defence buys (adaptive variants, same seeds)

| variant | calm | informed | toxic_bursts | jumps | regime_switch | spoofer |
|---|---:|---:|---:|---:|---:|---:|
| adaptive (full) | 4,291 (DD 71) | 4,067 (DD 59) | 2,306 (DD 220) | 1,437 (DD 288) | 2,403 (DD 374) | 4,211 (DD 42) |
| - no quote pulling | 4,460 (DD 84) | 4,209 (DD 70) | 1,668 (DD 356) | 1,316 (DD 359) | 2,195 (DD 509) | 4,342 (DD 53) |
| - no learned signals | 4,305 (DD 68) | 4,118 (DD 66) | 1,147 (DD 474) | 1,531 (DD 323) | 2,182 (DD 503) | 4,209 (DD 45) |
| - no toxicity widening | 4,291 (DD 71) | 4,064 (DD 59) | 2,302 (DD 224) | 1,255 (DD 352) | 2,389 (DD 373) | 4,211 (DD 42) |

## 4. Robustness: perturbed regimes never seen in tuning

| perturbation | scenario | as_only PnL / DD | adaptive PnL / DD | breaches | halts |
|---|---|---:|---:|---:|---:|
| vol x1.5 | calm | 4,126 / 87 | 3,967 / 69 | 0 | 0 |
| vol x1.5 | informed | 2,864 / 187 | 2,879 / 117 | 0 | 0 |
| vol x1.5 | toxic_bursts | 278 / 958 | 1,988 / 300 | 0 | 0 |
| vol x1.5 | jumps | 597 / 582 | 1,230 / 287 | 0 | 0 |
| vol x1.5 | regime_switch | 1,065 / 973 | 1,705 / 346 | 0 | 0 |
| vol x1.5 | spoofer | 4,029 / 60 | 3,856 / 58 | 0 | 0 |
| informed x2 | calm | 4,538 / 75 | 4,325 / 69 | 0 | 0 |
| informed x2 | informed | 4,291 / 84 | 4,145 / 57 | 0 | 0 |
| informed x2 | toxic_bursts | 317 / 884 | 2,352 / 188 | 0 | 0 |
| informed x2 | jumps | 952 / 632 | 1,379 / 307 | 0 | 0 |
| informed x2 | regime_switch | 1,817 / 841 | 2,580 / 282 | 0 | 0 |
| informed x2 | spoofer | 4,401 / 50 | 4,213 / 46 | 0 | 0 |

## 5. Safety invariants

- Inventory-limit breaches: **0** (limit 40 lots, enforced on worst case incl. all resting orders)
- Largest |position| reached in any run: 40 lots
- Orders rejected by the gateway: 7094; orders trimmed to fit inventory headroom: 17983
- Kill-switch halts (drawdown) in benchmark runs: 36, by agent: fixed 18, microprice 18, as_only 0, adaptive 0

Equity curves: see `equity.svg` (mean equity across seeds per scenario).
