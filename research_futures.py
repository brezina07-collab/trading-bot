"""Laboratoř: long i short strategie na BTCUSDT futures (Binance), poctivě s poplatky a fundingem.

Ladění 2020–2023, test 2024-01 až 2026-11. Páka 1× (žádné půjčování navíc).
Poplatek 0,05 % (taker na Binance Futures) + skluz 0,02 % za každou změnu pozice.
Funding: každých 8 h platí long shortům (nebo naopak) podle skutečné historické sazby.

Spuštění:  python research_futures.py   ->  results/futures_research.json
"""
import itertools
import json
import numpy as np
import pandas as pd

FEE = 0.0005 + 0.0002
TRAIN = ("2020-03-01", "2023-12-31")
TEST = ("2024-01-01", "2026-11-30")


def load(tf):
    d = pd.read_csv(f"data/futures/BTCUSDT-perp-{tf}.csv", parse_dates=["Date"]).set_index("Date").astype(float)
    return d[~d.index.duplicated()]


FUND = pd.read_csv("data/futures/BTCUSDT-funding.csv", parse_dates=["Date"]).set_index("Date")["rate"]


def evaluate(px: pd.DataFrame, pos: pd.Series, start, end):
    """pos = cílová pozice (+1 long, −1 short, 0 nic) spočítaná na zavření svíčky; provede se na další svíčce."""
    px, pos = px.loc[start:end], pos.loc[start:end]
    held = pos.shift(1).fillna(0)
    ret = px["Close"].pct_change().fillna(0)
    cost = held.diff().abs().fillna(held.abs()) * FEE
    f = FUND.reindex(px.index).fillna(0)                 # funding připsaný ve svíčce, kde nastal
    r = held * ret - cost - held * f
    eq = (1 + r).cumprod()
    daily = eq.resample("1D").last().pct_change().dropna()
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    return {
        "zisk_pct": round((eq.iloc[-1] - 1) * 100, 1),
        "rocne_pct": round((eq.iloc[-1] ** (1 / yrs) - 1) * 100, 1),
        "max_propad_pct": round((eq / eq.cummax() - 1).min() * 100, 1),
        "sharpe": round(float(daily.mean() / daily.std() * 365 ** 0.5), 2) if daily.std() > 0 else 0.0,
        "obchodu": int((held.diff().abs() > 0).sum()),
        "short_podil_pct": round(float((held < 0).mean() * 100), 1),
    }


def daily_regime(px, fast, slow):
    d = px["Close"].resample("1D").last()
    up = (d.rolling(fast).mean() > d.rolling(slow).mean()).astype(float)
    up.index = up.index + pd.Timedelta(days=1)
    return up.reindex(px.index, method="ffill").fillna(0)


# ---------- strategie (každá vrací pozici −1/0/+1) ----------
def s_trend(px, fast, slow, short):
    up = daily_regime(px, fast, slow)
    return up - (1 - up) * short


def s_trend_strict_short(px, fast, slow, ma_long):
    """Long v býčím trendu; short JEN když je i cena pod dlouhým denním průměrem (hluboký medvědí trh)."""
    up = daily_regime(px, fast, slow)
    d = px["Close"].resample("1D").last()
    below = (d < d.rolling(ma_long).mean()).astype(float)
    below.index = below.index + pd.Timedelta(days=1)
    below = below.reindex(px.index, method="ffill").fillna(0)
    return up - (1 - up) * below


def s_donchian(px, n, short):
    hi = px["High"].rolling(n).max().shift(1)
    lo = px["Low"].rolling(n).min().shift(1)
    sig = pd.Series(np.nan, index=px.index)
    sig[px["Close"] > hi] = 1
    sig[px["Close"] < lo] = -1 if short else 0
    return sig.ffill().fillna(0)


def s_ema(px, fast, slow, short):
    f, s = px["Close"].ewm(span=fast).mean(), px["Close"].ewm(span=slow).mean()
    up = (f > s).astype(float)
    return up - (1 - up) * short


def s_rsi_revert(px, n, lo, hi, short):
    delta = px["Close"].diff()
    g = delta.clip(lower=0).ewm(alpha=1 / n).mean()
    l = (-delta.clip(upper=0)).ewm(alpha=1 / n).mean()
    r = 100 - 100 / (1 + g / l)
    sig = pd.Series(np.nan, index=px.index)
    sig[r < lo] = 1
    sig[r > hi] = -1 if short else 0
    sig[(r > 45) & (r < 55)] = 0
    return sig.ffill().fillna(0)


def main():
    h1, m15 = load("1h"), load("15m")
    h4 = h1.resample("4h").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna()
    families = {
        "Denní trend (SMA)": (h1, s_trend, [dict(fast=f, slow=s, short=sh) for f in (10, 20, 50) for s in (100, 150, 200) for sh in (0, 1) if f < s]),
        "Trend + přísný short": (h1, s_trend_strict_short, [dict(fast=f, slow=s, ma_long=m) for f in (10, 20) for s in (100, 150) for m in (200, 300)]),
        "Průraz kanálu 4h (Donchian)": (h4, s_donchian, [dict(n=n, short=sh) for n in (20, 55, 120) for sh in (0, 1)]),
        "Průraz kanálu 1h (Donchian)": (h1, s_donchian, [dict(n=n, short=sh) for n in (24, 72, 168) for sh in (0, 1)]),
        "EMA křížení 1h": (h1, s_ema, [dict(fast=f, slow=s, short=sh) for f in (12, 24, 50) for s in (100, 200) for sh in (0, 1)]),
        "EMA křížení 15 min": (m15, s_ema, [dict(fast=f, slow=s, short=sh) for f in (12, 24) for s in (96, 192) for sh in (0, 1)]),
        "Scalping RSI 15 min (návrat k průměru)": (m15, s_rsi_revert, [dict(n=n, lo=lo, hi=hi, short=sh) for n in (7, 14) for lo, hi in ((20, 80), (25, 75)) for sh in (0, 1)]),
    }
    out = []
    bh = pd.Series(1.0, index=h1.index)
    out.append({"rodina": "Koupit a držet", "nastaveni": "—", "trenink": evaluate(h1, bh, *TRAIN), "test": evaluate(h1, bh, *TEST)})
    for fam, (px, fn, grid) in families.items():
        for variant in ("jen long", "long + short"):
            g = [p for p in grid if (p.get("short", 1) == 1) == (variant == "long + short")]
            if fam == "Trend + přísný short":
                g = grid if variant == "long + short" else []
            if not g:
                continue
            scored = []
            for p in g:
                pos = fn(px, **p)
                scored.append((p, pos, evaluate(px, pos, *TRAIN)))
            scored.sort(key=lambda x: x[2]["sharpe"], reverse=True)
            p, pos, tr = scored[0]
            te = evaluate(px, pos, *TEST)
            out.append({"rodina": f"{fam} – {variant}", "nastaveni": p, "zkouseno": len(g), "trenink": tr, "test": te})
            print(f"{fam + ' – ' + variant:52} TRÉNINK Sharpe {tr['sharpe']:>5} zisk {tr['zisk_pct']:>8}% | "
                  f"TEST zisk {te['zisk_pct']:>7}% propad {te['max_propad_pct']:>6}% Sharpe {te['sharpe']:>5} obchodů {te['obchodu']:>5} short {te['short_podil_pct']}%")
    b = out[0]
    print(f"{'Koupit a držet':52} TRÉNINK Sharpe {b['trenink']['sharpe']:>5} zisk {b['trenink']['zisk_pct']:>8}% | TEST zisk {b['test']['zisk_pct']:>7}% propad {b['test']['max_propad_pct']:>6}% Sharpe {b['test']['sharpe']:>5}")
    json.dump(out, open("results/futures_research.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
