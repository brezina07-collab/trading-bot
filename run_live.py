"""Jeden cyklus chytrého bota: data -> nálada -> zprávy -> AI rada -> risk manager -> objednávka na DEMO účtu.

Spuštění:
    python run_live.py                   # virtuální lokální účet (nic nikam neposílá)
    python run_live.py --broker alpaca   # DEMO účet Alpaca (paper trading, virtuální peníze)
    python run_live.py --offline         # test bez internetu (data z CSV, bez zpráv)

Spouštěj 1× denně (Plánovač úloh ve Windows). Každé rozhodnutí se zapíše do results/journal.csv.
"""
import argparse
import csv
import json
import os
from datetime import datetime, timezone

import pandas as pd

from bot import agents, risk
from bot.backtest import load_data
from bot.broker import AlpacaPaperBroker, LocalPaperBroker
from bot.indicators import atr, rsi, sma
from bot.sentiment import fetch_fng_live, fetch_headlines, load_fng_history

STATE = "results/live_state.json"
JOURNAL = "results/journal.csv"


def load_env():
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass


def fetch_prices(offline: bool) -> pd.DataFrame:
    """Denní svíčky BTC/USD. Pořadí: Alpaca (zdarma, bez klíče) -> Binance -> lokální CSV."""
    if not offline:
        try:
            from alpaca.data.historical import CryptoHistoricalDataClient
            from alpaca.data.requests import CryptoBarsRequest
            from alpaca.data.timeframe import TimeFrame
            start = pd.Timestamp.utcnow() - pd.Timedelta(days=400)
            bars = CryptoHistoricalDataClient().get_crypto_bars(
                CryptoBarsRequest(symbol_or_symbols="BTC/USD", timeframe=TimeFrame.Day, start=start)).df
            df = bars.reset_index().set_index("timestamp")[["open", "high", "low", "close", "volume"]]
            df.columns = ["Open", "High", "Low", "Close", "Volume"]
            df.index = df.index.tz_localize(None).normalize()
            return df.iloc[:-1]  # dnešní svíčka není uzavřená
        except Exception as e:
            print(f"Alpaca data nedostupná ({type(e).__name__}), zkouším Binance…")
            try:
                from paper_trade import fetch_binance
                return fetch_binance()
            except Exception as e2:
                print(f"Binance nedostupná ({type(e2).__name__}), používám lokální CSV.")
    return load_data()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--broker", choices=["local", "alpaca"], default="local")
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()
    load_env()

    df = fetch_prices(a.offline)
    close = df["Close"]
    try:
        fng = load_fng_history() if a.offline else fetch_fng_live()
    except Exception:
        fng = load_fng_history()
    headlines = {} if a.offline else fetch_headlines()

    price = float(close.iloc[-1])
    market = {
        "datum posledni svicky": str(df.index[-1].date()),
        "cena": round(price, 2),
        "zmena 7 dni %": round((price / close.iloc[-8] - 1) * 100, 1),
        "zmena 30 dni %": round((price / close.iloc[-31] - 1) * 100, 1),
        "sma10": round(float(sma(close, 10).iloc[-1]), 2),
        "sma100": round(float(sma(close, 100).iloc[-1]), 2),
        "sma200": round(float(sma(close, 200).iloc[-1]), 2),
        "rsi14": round(float(rsi(close).iloc[-1]), 1),
        "fear_greed": int(fng.iloc[-1]) if len(fng) else None,
        "fear_greed_prumer_7d": round(float(fng.iloc[-7:].mean()), 1) if len(fng) else None,
    }
    trend_on = market["sma10"] > market["sma100"]

    votes = agents.load_external_council() or agents.ask_council(market, headlines)
    score = agents.council_score(votes)

    broker = AlpacaPaperBroker() if a.broker == "alpaca" else LocalPaperBroker()
    equity = broker.equity(price)
    state = json.load(open(STATE, encoding="utf-8")) if os.path.exists(STATE) else {"peak_equity": equity, "peak_since_entry": None}
    state["peak_equity"] = max(state["peak_equity"], equity)
    qty = broker.btc_qty()
    if qty > 0:
        state["peak_since_entry"] = max(state["peak_since_entry"] or price, price)
    else:
        state["peak_since_entry"] = None

    target_pct, why = risk.target_exposure(trend_on, score, equity, state["peak_equity"], price,
                                           state["peak_since_entry"], float(atr(df).iloc[-1]), risk.RiskRules())
    current_usd = qty * price
    diff = target_pct * equity - current_usd
    action = "žádná změna"
    if abs(diff) >= risk.RiskRules().min_rebalance_pct * equity:
        if diff > 0:
            action = broker.buy_usd(diff, price)
            state["peak_since_entry"] = state["peak_since_entry"] or price
        else:
            action = broker.sell_qty(min(qty, -diff / price), price)
            if target_pct == 0:
                state["peak_since_entry"] = None
    json.dump(state, open(STATE, "w", encoding="utf-8"), indent=1)

    print(f"\n=== {datetime.now():%Y-%m-%d %H:%M} | BTC {price:,.0f} $ | Fear&Greed {market['fear_greed']} ===")
    for v in votes:
        print(f"  {v['agent']:28} {v['signal']:4} ({v['jistota']:.1f}) [{v['zdroj']}] {v['duvod']}")
    print(f"  Skóre rady: {score:+.2f}")
    print(f"  Risk manager: {why}")
    print(f"  Cíl: {target_pct * 100:.0f} % účtu v BTC | Akce: {action}")
    print(f"  Účet: {broker.equity(price):,.2f} $ ({a.broker})")

    new = not os.path.exists(JOURNAL)
    with open(JOURNAL, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["cas_utc", "broker", "cena", "fear_greed", "trend", "skore_rady", "cil_pct", "akce", "duvod", "ucet_usd", "hlasy"])
        w.writerow([datetime.now(timezone.utc).isoformat(timespec="seconds"), a.broker, round(price, 2), market["fear_greed"],
                    int(trend_on), round(score, 3), target_pct, action, why, round(broker.equity(price), 2),
                    json.dumps(votes, ensure_ascii=False)])


if __name__ == "__main__":
    main()
