# Submission: Problem 3, Adversarial Market-Making Agent

- **Name:** Sowshitha Raguru
- **College / Roll No.:** 23BRS1273
- **Repository:** https://github.com/iwantteaa/yubi-challenge-p3-adversarial-mm
- **Target Commit Hash:** [SHA]

## 1. Problem and approach
A market maker earns the spread from uninformed flow and loses to informed, toxic or manipulative flow. I built a
deterministic order-book simulator with adversaries, a risk gateway that every agent must pass through, and an adaptive
Avellaneda-Stoikov agent with three defences: learned fair-value signals, adverse-selection pricing, and one-sided-flow
quote pulling.

## 2. Architecture
`book.py` (price-time priority, self-trade prevention) → `engine.py` (step loop, mark-to-true-value accounting) →
`risk.py` (gateway) ↔ `agents/`. Adversaries live in `scenario.py`: an informed trader, a sniper, toxic bursts, jumps and a spoofer.
Agents see a book that excludes their own orders, and their quotes are one step stale, so adverse selection arises naturally.

## 3. Invariants and how they are enforced
- |position| ≤ 40 on the worst case: resting bids and asks are trimmed so the limit holds even if every order fills.
- Exact-int, size-, count- and band-checked, post-only orders. Self-crossing quote sets are rejected.
- Drawdown kill-switch: halt, cancel, unwind in 5-lot clips. Repeated exceptions halt the agent the same way.
- Tested by fuzzing hostile agents (crashes, NaN, floats, oversize, 12-order spam) with a book-integrity check
  every step, plus cash and inventory conservation and deterministic replay.

## 4. Results (held-out seeds 1001–1012, 288 runs)
- **0 inventory breaches.** The kill-switch fired 36 times for the naive agents and 0 times for adaptive.
- vs plain AS: +916% in toxic bursts, +48% in regime switches, +51% under jumps, with 48–73% lower drawdown there.
- Cost: about −4% PnL in calm, informed and spoofer markets, for 16–31% lower drawdown.
- The spoofer costs naive microprice 77% of its PnL and costs adaptive about 2%. The learned depth weight goes to 0.
- The naive fixed spread has the highest mean PnL in calm markets but 3–10× the drawdown, and it is halted in most toxic runs.

## 5. Ablation
Quote pulling and learned signals carry most of the toxic-regime gain. Toxicity widening adds little except under
jumps. I am reporting that rather than hiding it.

## 6. Robustness
Volatility ×1.5 and informed flow ×2, applied to all scenarios on unseen seeds: 0 breaches and 0 halts, and adaptive
keeps lower drawdown than AS in every scenario.

## 7. Limitations and scale
In the shared-market tournament, adaptive had the best mean but won 3 of 6 rounds. Competition compresses the edge, and
cancel-replace gives up queue priority. Everything is simulated, and the parameters were tuned on 5 dev seeds.
At 10× scale, the Python book loop is the bottleneck. The fixes would be an array book, vectorised flow and parallel seeds.

## 8. AI Assistance Audit Log
AI (Claude) generated most of the code. I reviewed it, ran it and corrected it:
1. **AS spread bug.** The generated half-spread formula multiplied the ln(1+γ/k)/γ term by zero. I caught it in
   review and fixed it.
2. **Signal double counting.** Summing three correlated signals overshot after jumps. The ablation showed it, so I scaled
   the sum by 1/√n.
3. **Toxicity decay.** I checked that the regression test fails when decay is disabled (toxicity stays frozen at about 9.9).
4. **Seed hygiene.** Tuning used seeds 1–5 only. Reported numbers use held-out seeds.

[Edit this section so it matches your own experience. You will be questioned on it.]
