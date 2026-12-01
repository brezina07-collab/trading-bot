"""Brokeři: kam bot posílá objednávky.

LocalPaperBroker  – virtuální účet v souboru (nic nikam neposílá, funguje bez registrace)
AlpacaPaperBroker – DEMO účet Alpaca (paper trading, 100 000 virtuálních $, zdarma, i pro ČR)

Skutečné peníze: tento kód je ZÁMĚRNĚ neumí. Alpaca klient je natvrdo paper=True.
"""
import json
import os
from . import config

SYMBOL = "BTC/USD"


class LocalPaperBroker:
    def __init__(self, path="results/local_paper_account.json"):
        self.path = path
        if os.path.exists(path):
            self.s = json.load(open(path, encoding="utf-8"))
        else:
            self.s = {"cash": config.START_CAPITAL, "btc": 0.0}

    def _save(self):
        json.dump(self.s, open(self.path, "w", encoding="utf-8"), indent=1)

    def equity(self, price):
        return self.s["cash"] + self.s["btc"] * price

    def btc_qty(self):
        return self.s["btc"]

    def buy_usd(self, usd, price):
        usd = min(usd, self.s["cash"])
        fill = price * (1 + config.SLIPPAGE)
        self.s["btc"] += usd * (1 - config.FEE) / fill
        self.s["cash"] -= usd
        self._save()
        return f"lokálně koupeno za {usd:,.2f} $"

    def protect(self, qty, stop_price):
        return f"pojistka (jen simulace) na {stop_price:,.0f} $"

    def cancel_protection(self):
        pass

    def sell_qty(self, qty, price):
        qty = min(qty, self.s["btc"])
        fill = price * (1 - config.SLIPPAGE)
        self.s["cash"] += qty * fill * (1 - config.FEE)
        self.s["btc"] -= qty
        self._save()
        return f"lokálně prodáno {qty:.6f} BTC"


class AlpacaPaperBroker:
    def __init__(self):
        from alpaca.trading.client import TradingClient
        key, secret = os.getenv("ALPACA_API_KEY"), os.getenv("ALPACA_SECRET_KEY")
        if not key or not secret:
            raise SystemExit("Chybí ALPACA_API_KEY / ALPACA_SECRET_KEY v souboru .env (návod v README).")
        self.c = TradingClient(key, secret, paper=True)  # NIKDY neměnit na False
        base = getattr(self.c._base_url, "value", str(self.c._base_url))
        if "paper-api.alpaca.markets" not in base:
            raise SystemExit("Bezpečnostní pojistka: klient není napojený na paper účet. Končím.")
        self.account_number = self.c.get_account().account_number

    def equity(self, price=None):
        return float(self.c.get_account().equity)

    def btc_qty(self):
        try:
            return float(self.c.get_open_position(SYMBOL.replace("/", "")).qty)
        except Exception:
            return 0.0

    def buy_usd(self, usd, price=None):
        from alpaca.trading.requests import MarketOrderRequest
        from alpaca.trading.enums import OrderSide, TimeInForce
        o = self.c.submit_order(MarketOrderRequest(symbol=SYMBOL, notional=round(usd, 2),
                                                   side=OrderSide.BUY, time_in_force=TimeInForce.GTC))
        return f"Alpaca DEMO nákup za {usd:,.2f} $ (objednávka {o.id})"

    def protect(self, qty, stop_price):
        """Pojistka na burze: stop příkaz, který burza provede hned, jak cena klesne na stop_price (hlídá ho 24/7)."""
        from alpaca.trading.requests import StopLimitOrderRequest
        from alpaca.trading.enums import OrderSide, TimeInForce
        self.cancel_protection()
        o = self.c.submit_order(StopLimitOrderRequest(symbol=SYMBOL, qty=round(qty, 8), side=OrderSide.SELL,
                                                      time_in_force=TimeInForce.GTC, stop_price=round(stop_price, 2),
                                                      limit_price=round(stop_price * 0.99, 2)))
        return f"pojistka nastavena na {stop_price:,.0f} $ (objednávka {o.id})"

    def cancel_protection(self):
        """Zruší všechny otevřené prodejní pojistky (před vlastním prodejem nebo posunutím pojistky)."""
        from alpaca.trading.requests import GetOrdersRequest
        from alpaca.trading.enums import QueryOrderStatus
        for o in self.c.get_orders(GetOrdersRequest(status=QueryOrderStatus.OPEN, symbols=[SYMBOL])):
            if str(o.side).lower().endswith("sell"):
                self.c.cancel_order_by_id(o.id)

    def sell_qty(self, qty, price=None):
        self.cancel_protection()
        from alpaca.trading.requests import MarketOrderRequest
        from alpaca.trading.enums import OrderSide, TimeInForce
        o = self.c.submit_order(MarketOrderRequest(symbol=SYMBOL, qty=round(qty, 8),
                                                   side=OrderSide.SELL, time_in_force=TimeInForce.GTC))
        return f"Alpaca DEMO prodej {qty:.6f} BTC (objednávka {o.id})"
