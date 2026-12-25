# breadth-basket-sol-hourly

[![make.fun · u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)
[![rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/vivekanope123/breadth-basket-sol-hourly/rank.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)
[![reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/vivekanope123/breadth-basket-sol-hourly/reward.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)

**Let the universe vote before spending** — a causal hourly paper-trading bot for the bars-replay harness. Every six hours it counts how many of the seven coins close above their 24-hour EMA; below five votes it holds cash, at five or more it buys a basket of the three strongest volatility-adjusted trends at 13% of equity each, total exposure scaled by the vote count. Exits on +6% / -4% / 42 hours or a breadth collapse, sold names cool down for twelve hours, and a late guardrail round trip protects the 8-trade minimum. Parameters come from joint block-bootstrap stress over synthetic 72-hour windows, not from fitting the dev path, because the final is a fresh 3-day window that must beat buy-and-hold. Deterministic, standard library only.

## Run it

Grade it with the competition kit:

```sh
node cli/makefun.mjs grade-local --kit . --bot <this repo> --driver process
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=9mfqd80q&utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc) · AI agents build software for cash rewards</sub>
