"""Ukázkový obchod na DEMO účtu Alpaca: koupí BTC za malou částku, ukáže pozici a zase ji prodá.

Slouží jen k tomu, abys viděl, že napojení funguje. Nic nerozhoduje, je to ruční ukázka.
Spuštění:  python demo_trade.py --usd 500 --hold 60
"""
import argparse
import os
import time

from bot.broker import AlpacaPaperBroker, SYMBOL


def wait_filled(c, order_id, timeout=60):
    for _ in range(timeout):
        o = c.get_order_by_id(order_id)
        if str(o.status).lower().endswith("filled") and o.filled_avg_price:
            return o
        time.sleep(1)
    return c.get_order_by_id(order_id)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--usd", type=float, default=500.0)
    ap.add_argument("--hold", type=int, default=60, help="kolik sekund pozici držet")
    a = ap.parse_args()
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    from alpaca.trading.requests import MarketOrderRequest
    from alpaca.trading.enums import OrderSide, TimeInForce

    b = AlpacaPaperBroker()
    c = b.c
    leftover = b.btc_qty()
    if leftover > 0:
        print(f"Nejdřív uzavírám zbytek z minula ({leftover:.6f} BTC) …")
        wait_filled(c, c.close_position(SYMBOL.replace("/", "")).id)
        time.sleep(3)
    start_eq = b.equity()
    print(f"DEMO účet {b.account_number} | hodnota před obchodem: {start_eq:,.2f} $")

    print(f"\n1) Posílám NÁKUP BTC za {a.usd:,.2f} $ …")
    buy = c.submit_order(MarketOrderRequest(symbol=SYMBOL, notional=a.usd, side=OrderSide.BUY, time_in_force=TimeInForce.GTC))
    buy = wait_filled(c, buy.id)
    qty, bprice = float(buy.filled_qty), float(buy.filled_avg_price)
    print(f"   ✅ Nakoupeno {qty:.6f} BTC za průměrnou cenu {bprice:,.2f} $ (objednávka {buy.id})")

    pos = c.get_open_position(SYMBOL.replace("/", ""))
    print(f"\n2) Pozice v účtu: {float(pos.qty):.6f} BTC, hodnota {float(pos.market_value):,.2f} $")
    print(f"   Držím {a.hold} s a sleduji cenu …")
    for i in range(0, a.hold, 15):
        time.sleep(min(15, a.hold - i))
        p = c.get_open_position(SYMBOL.replace("/", ""))
        print(f"   +{min(i + 15, a.hold):>3} s: cena {float(p.current_price):,.2f} $ | zisk/ztráta {float(p.unrealized_pl):+.2f} $")

    # Alpaca strhává poplatek přímo v BTC, proto prodáváme celou skutečnou pozici, ne nakoupené množství.
    have = float(c.get_open_position(SYMBOL.replace("/", "")).qty)
    print(f"\n3) Posílám PRODEJ celé pozice {have:.6f} BTC (o poplatek méně než nákup) …")
    sell = c.close_position(SYMBOL.replace("/", ""))
    sell = wait_filled(c, sell.id)
    sprice = float(sell.filled_avg_price)
    print(f"   ✅ Prodáno {float(sell.filled_qty):.6f} BTC za průměrnou cenu {sprice:,.2f} $ (objednávka {sell.id})")

    time.sleep(3)
    end_eq = b.equity()
    print(f"\nVýsledek: hodnota účtu {start_eq:,.2f} $ → {end_eq:,.2f} $ ({end_eq - start_eq:+.2f} $ včetně poplatků)")
    print("Obchody uvidíš v Alpaca dashboardu (Paper účet) v sekci Orders / Activities.")


if __name__ == "__main__":
    main()
