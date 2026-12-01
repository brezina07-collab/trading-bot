"""Paper trading = bot 'obchoduje' den po dni, ale jen s virtuálními penězi.

Režim 1 – přehrávání historie (funguje hned, bez internetu):
    python paper_trade.py --replay 2025-06-01
    -> bot projde dny od zadaného data, jako by běžel naživo, a vypisuje rozhodnutí.

Režim 2 – denní běh s čerstvými daty z Binance (jen veřejné ceny, žádný účet ani klíče):
    python paper_trade.py --live
    -> stáhne denní svíčky BTC/USDT, rozhodne, uloží stav do results/paper_state.json.
    Spouštěj 1× denně (např. Plánovač úloh ve Windows).

Bot NIKDY neposílá skutečné objednávky. Je to simulace na učení.
"""
import argparse
import json
import os
import urllib.request
import pandas as pd
from bot import config
from bot.backtest import load_data
from bot.strategies import STRATEGIES

STATE_FILE = "results/paper_state.json"
STRATEGY = "SMA crossover"          # kterou strategii bot používá
PARAMS = {"fast": 10, "slow": 100}  # nastavení z run_backtest.py (nejlepší na tréninku)


def fetch_binance(days: int = 400) -> pd.DataFrame:
    """Veřejná denní data z Binance (bez API klíče)."""
    url = f"https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1d&limit={days}"
    with urllib.request.urlopen(url, timeout=20) as r:
        rows = json.load(r)
    df = pd.DataFrame(rows, columns=["t", "Open", "High", "Low", "Close", "Volume", *range(6)])
    df["Date"] = pd.to_datetime(df["t"], unit="ms")
    df = df.set_index("Date")[["Open", "High", "Low", "Close", "Volume"]].astype(float)
    return df.iloc[:-1]  # poslední svíčka ještě není uzavřená -> vynechat


def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {"cash": config.START_CAPITAL, "btc": 0.0, "last_date": None, "log": []}


def save_state(state: dict):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


def step(state: dict, df: pd.DataFrame, i: int) -> str:
    """Jeden den: podle signálu ze včerejška obchoduj na dnešním Open."""
    fn = STRATEGIES[STRATEGY][0]
    want = int(fn(df.iloc[:i], **PARAMS).iloc[-1])  # bot vidí jen data DO včerejška
    row, date = df.iloc[i], df.index[i].date().isoformat()
    action = "drží"
    if want == 1 and state["btc"] == 0 and state["cash"] > 0:
        price = row.Open * (1 + config.SLIPPAGE)
        state["btc"] = state["cash"] * (1 - config.FEE) / price
        state["cash"], action = 0.0, f"KOUPIL za {price:,.0f} $"
    elif want == 0 and state["btc"] > 0:
        price = row.Open * (1 - config.SLIPPAGE)
        state["cash"] = state["btc"] * price * (1 - config.FEE)
        state["btc"], action = 0.0, f"PRODAL za {price:,.0f} $"
    value = state["cash"] + state["btc"] * row.Close
    state["last_date"] = date
    state["log"].append({"date": date, "action": action, "value": round(value, 2)})
    return f"{date}  {action:22}  hodnota účtu: {value:>10,.2f} $"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", help="přehrát historii od data (YYYY-MM-DD)")
    ap.add_argument("--live", action="store_true", help="stáhnout čerstvá data z Binance")
    a = ap.parse_args()

    if a.replay:
        df = load_data()
        state = {"cash": config.START_CAPITAL, "btc": 0.0, "last_date": None, "log": []}
        start = df.index.searchsorted(pd.Timestamp(a.replay))
        for i in range(max(start, 1), len(df)):
            line = step(state, df, i)
            if "drží" not in line:
                print(line)
        print(line)
    else:
        df = fetch_binance() if a.live else load_data()
        state = load_state()
        last = pd.Timestamp(state["last_date"]) if state["last_date"] else df.index[-2]
        new = [i for i in range(1, len(df)) if df.index[i] > last]
        if not new:
            print("Žádný nový den ke zpracování.")
        for i in new:
            print(step(state, df, i))
    save_state(state)
    v = state["log"][-1]["value"] if state["log"] else config.START_CAPITAL
    print(f"\nVirtuální účet: {v:,.2f} $ (start {config.START_CAPITAL:,.0f} $) | stav v {STATE_FILE}")


if __name__ == "__main__":
    main()
