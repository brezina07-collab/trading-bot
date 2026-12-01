"""Backtest = přehrání strategie na historii, včetně poplatků a skluzu."""
import numpy as np
import pandas as pd
from . import config


def load_data(path: str = config.DATA_FILE) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["Date"]).set_index("Date").sort_index()
    return df[["Open", "High", "Low", "Close", "Volume"]].astype(float)


def run(df: pd.DataFrame, signal: pd.Series, capital: float = config.START_CAPITAL) -> dict:
    """Simulace den po dni. Signál ze zavření dne D -> obchod na Open dne D+1."""
    target = signal.shift(1).fillna(0).astype(int)  # zpoždění o den = žádný pohled do budoucna
    cash, btc = capital, 0.0
    equity, trades = [], []
    entry_price = entry_date = None

    for date, row, want in zip(df.index, df.itertuples(), target):
        if want == 1 and btc == 0:                       # NÁKUP
            price = row.Open * (1 + config.SLIPPAGE)
            btc = cash * (1 - config.FEE) / price
            cash, entry_price, entry_date = 0.0, price, date
        elif want == 0 and btc > 0:                      # PRODEJ
            price = row.Open * (1 - config.SLIPPAGE)
            cash = btc * price * (1 - config.FEE)
            trades.append({"buy_date": entry_date.date().isoformat(), "buy": round(entry_price, 2),
                           "sell_date": date.date().isoformat(), "sell": round(price, 2),
                           "return_pct": round((price * (1 - config.FEE) ** 2 / entry_price - 1) * 100, 2)})
            btc = 0.0
        equity.append(cash + btc * row.Close)

    eq = pd.Series(equity, index=df.index)
    if btc > 0:  # otevřená pozice na konci -> započítat jako obchod (ohodnocený zavírací cenou)
        trades.append({"buy_date": entry_date.date().isoformat(), "buy": round(entry_price, 2),
                       "sell_date": "otevřeno", "sell": round(df["Close"].iloc[-1], 2),
                       "return_pct": round((df["Close"].iloc[-1] / entry_price - 1) * 100, 2)})
    return {"equity": eq, "trades": trades, "metrics": metrics(eq, trades, target)}


def metrics(eq: pd.Series, trades: list, position: pd.Series) -> dict:
    daily = eq.pct_change().dropna()
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    total = eq.iloc[-1] / eq.iloc[0] - 1
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (1 / years) - 1 if years > 0 else 0
    dd = (eq / eq.cummax() - 1).min()
    sharpe = (daily.mean() / daily.std() * np.sqrt(365)) if daily.std() > 0 else 0.0
    closed = [t for t in trades if t["sell_date"] != "otevřeno"]
    wins = [t for t in closed if t["return_pct"] > 0]
    return {
        "final_value": round(float(eq.iloc[-1]), 2),
        "total_return_pct": round(total * 100, 1),
        "cagr_pct": round(cagr * 100, 1),
        "max_drawdown_pct": round(dd * 100, 1),
        "sharpe": round(float(sharpe), 2),
        "trades": len(closed),
        "win_rate_pct": round(len(wins) / len(closed) * 100, 1) if closed else None,
        "time_in_market_pct": round(position.mean() * 100, 1),
    }
