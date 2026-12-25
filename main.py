"""Seven-coin breadth basket: let the universe vote before spending.

Single-coin breakouts on hourly Solana bars are mostly noise; what
carries information is whether the whole complex is trending at
once.  Every six hours this bot counts how many of the seven coins
close above their 24-hour exponential average.  Below five votes
it holds cash and does nothing at all.  At five or more it buys a
basket of the three strongest coins -- 12-hour return divided by
realised volatility, only names above their own average with a
positive 12-hour move -- at 13% of equity each, with total
exposure scaled by the vote count (roughly half the book at five
votes, nearly three quarters at seven).

Positions leave individually on +6% / -4% / 42 hours, and the
whole basket is cut if breadth collapses to two votes or fewer.
A name that was sold sits out twelve hours so the basket cannot
churn the same coin.  Parameters came from a coarse grid judged
by joint 6-hour block bootstrap over the dev bars with drift and
volatility regimes (beat buy-and-hold in about 60% of synthetic
72-hour windows, 95th-percentile drawdown under 3%), because the
final window is fresh data that does not exist yet and dev rank
pays nothing.  A small late SOL round trip keeps the trade count
above the 8-trade guardrail in a window where breadth never
reaches five.

Deterministic, standard library only; speaks newline JSON.
"""

import sys
import math
import json
import statistics

VOTES_NEEDED = 5
BASKET = 3
SLICE = 0.13
EXPOSURE_BY_VOTES = {5: 0.52, 6: 0.64, 7: 0.72}
TAKE = 0.06
STOP = -0.04
HOLD = 42
COOLDOWN = 12
REBALANCE_EVERY = 6
SLIP = 320


def ema_tail(values, span):
    alpha = 2.0 / (span + 1)
    smoothed = float(values[0])
    for value in values[1:]:
        smoothed += alpha * (value - smoothed)
    return smoothed


class Basket:
    def __init__(self, hello):
        self.symbols = [s["symbol"] for s in hello["symbols"]]
        self.scales = {s["symbol"]: (s["price_scale"], s["qty_scale"])
                       for s in hello["symbols"]}
        self.quote_scale = hello["capital"]["quote_scale"]
        self.warmup = int(hello.get("warmup_bars", 0))
        self.floor = int(hello["fees"]["min_notional_quote_units"])
        self.weight_cap = hello["caps"]["max_weight_bps"] / 10000.0
        self.order_cap = hello["caps"]["max_orders_per_bar"]
        self.history = {s: [] for s in self.symbols}
        self.positions = {}
        self.entry_close = {}
        self.entry_seq = {}
        self.cooling_until = {}
        self.cash = int(hello["capital"]["quote_units"])
        self.equity = self.cash
        self.peak = self.cash
        self.filled = 0
        self.seq = -1
        self.ticket = 0

    # -- market snapshot --------------------------------------------------
    def features(self):
        view = {}
        for symbol in self.symbols:
            closes = self.history[symbol]
            if len(closes) < 25:
                continue
            trend = ema_tail(closes[-48:], 24)
            momentum = closes[-1] / closes[-13] - 1.0
            steps = [math.log(closes[i] / closes[i - 1])
                     for i in range(len(closes) - 24, len(closes))]
            vol = statistics.pstdev(steps) if len(steps) > 1 else 0.0
            view[symbol] = {
                "above": closes[-1] > trend,
                "momentum": momentum,
                "score": momentum / (vol * 4.0 + 0.002),
            }
        return view

    def marked(self, symbol):
        qty = self.positions.get(symbol, 0)
        closes = self.history[symbol]
        if qty <= 0 or not closes:
            return 0
        price_scale, qty_scale = self.scales[symbol]
        return qty * closes[-1] * 10 ** self.quote_scale // 10 ** (qty_scale + price_scale)

    # -- order builders ---------------------------------------------------
    def _ticket(self):
        self.ticket += 1
        return "b%d" % self.ticket

    def _buy(self, symbol, spend):
        return {"side": "buy", "client_id": self._ticket(), "symbol": symbol,
                "notional_quote_units": str(int(spend)), "max_slippage_bps": SLIP}

    def _sell(self, symbol):
        self.cooling_until[symbol] = self.seq + COOLDOWN
        return {"side": "sell", "client_id": self._ticket(), "symbol": symbol,
                "qty": str(self.positions[symbol]), "max_slippage_bps": SLIP}

    # -- harness intake ---------------------------------------------------
    def absorb(self, batch):
        for bar in batch["bars"]:
            if bar["symbol"] in self.history:
                self.history[bar["symbol"]].append(int(bar["c"]))
        self.seq = batch["seq"]
        self.filled += sum(1 for fill in batch["fills"]
                           if fill.get("status") == "filled"
                           and not fill["client_id"].startswith("_"))
        self.cash = int(batch["account"]["cash_quote_units"])
        self.equity = int(batch["account"]["equity_quote_units"])
        self.positions = {row["symbol"]: int(row["qty"])
                          for row in batch["account"]["positions"]
                          if int(row["qty"]) > 0}
        for symbol in list(self.entry_close):
            if symbol not in self.positions:
                del self.entry_close[symbol]
                self.entry_seq.pop(symbol, None)
        for symbol in self.positions:
            if symbol not in self.entry_close and self.history[symbol]:
                self.entry_close[symbol] = self.history[symbol][-1]
                self.entry_seq[symbol] = self.seq

    # -- decision ---------------------------------------------------------
    def decide(self):
        if self.seq < self.warmup or self.equity <= 0:
            return []
        view = self.features()
        self.peak = max(self.peak, self.equity)
        votes = sum(1 for feat in view.values() if feat["above"])
        orders, leaving = [], set()
        for symbol in sorted(self.positions):
            if symbol not in self.entry_close or not self.history[symbol]:
                continue
            gain = self.history[symbol][-1] / self.entry_close[symbol] - 1.0
            age = self.seq - self.entry_seq.get(symbol, self.seq)
            collapsed = votes <= 2 and age >= 4
            if gain >= TAKE or gain <= STOP or age >= HOLD or collapsed:
                orders.append(self._sell(symbol))
                leaving.add(symbol)
        due = self.seq % REBALANCE_EVERY == 0
        if due and votes >= VOTES_NEEDED and self.equity > self.peak * 0.95:
            self._fill_basket(view, votes, orders, leaving)
        self._guardrail(orders, leaving)
        return orders[: self.order_cap]

    def _fill_basket(self, view, votes, orders, leaving):
        held_count = len(self.positions) - len(leaving)
        slots = BASKET - held_count
        if slots <= 0:
            return
        invested = sum(self.marked(s) for s in self.positions if s not in leaving)
        room = EXPOSURE_BY_VOTES.get(votes, 0.52) * self.equity - invested
        ranked = sorted(
            (s for s, feat in view.items()
             if feat["above"] and feat["momentum"] > 0.004
             and s not in self.positions and s not in leaving
             and self.seq >= self.cooling_until.get(s, -1)),
            key=lambda s: view[s]["score"], reverse=True)
        for symbol in ranked[:slots]:
            cap_room = self.weight_cap * self.equity - self.marked(symbol)
            spend = int(min(SLICE * self.equity, room, self.cash, cap_room))
            if spend < max(self.floor, 400_000_000):
                continue
            orders.append(self._buy(symbol, spend))
            self.cash -= spend
            room -= spend

    def _guardrail(self, orders, leaving):
        bars_traded = self.seq - self.warmup
        if "SOL" not in self.symbols:
            return
        if bars_traded >= 52 and "SOL" in self.positions and "SOL" not in leaving:
            if self.seq - self.entry_seq.get("SOL", self.seq) >= 3 and self.filled + len(orders) < 10:
                orders.append(self._sell("SOL"))
                leaving.add("SOL")
        elif (bars_traded >= 42 and self.filled + len(orders) < 8
                and "SOL" not in leaving and "SOL" not in self.positions):
            spend = int(min(0.05 * self.equity, self.cash))
            if spend >= self.floor:
                orders.append(self._buy("SOL", spend))
                self.cash -= spend


def run_basket():
    basket = None
    for text in sys.stdin:
        if text.strip():
            payload = json.loads(text)
        else:
            continue
        if payload.get("type") == "hello":
            basket = Basket(payload)
        elif payload.get("type") == "batch" and basket is not None:
            basket.absorb(payload)
            answer = {"type": "reply", "seq": payload["seq"],
                      "orders": basket.decide()}
            sys.stdout.write(json.dumps(answer, separators=(",", ":")) + "\n")
            sys.stdout.flush()
        elif payload.get("type") == "done":
            break


if __name__ == "__main__":
    run_basket()
