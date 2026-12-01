"""Test pro Alpaku (spot, poplatek 0,25 % + skluz 0,05 %): která metoda vstupu a jaká pojistka na burze.

Pojistka = stop příkaz u burzy: prodá hned, jak cena kdykoli během hodiny klesne na hranici
(testuje se na hodinovém minimu, tedy i mezi kontrolami bota). Druhy:
  - pevná: X % pod nákupní cenou
  - posuvná: X % pod nejvyšší cenou od nákupu (bot ji každou hodinu posune nahoru)
Ladění 2021-05 až 2023-12, test 2024-01 až dnes.
"""
import itertools
import json
import numpy as np
import pandas as pd

from bot import config

TRAIN = ("2021-05-01", "2023-12-31")
TEST = ("2024-01-01", None)


def signals(h, method, n):
    if method == "trend":
        d = h["Close"].resample("1D").last()
        up = (d.rolling(10).mean() > d.rolling(100).mean()).astype(float)
        up.index = up.index + pd.Timedelta(days=1)
        s = up.reindex(h.index, method="ffill").fillna(0)
        return s, 1 - s                                  # vstup když trend nahoru, výstup když dolů
    hi = h["High"].rolling(n).max().shift(1)
    lo = h["Low"].rolling(n).min().shift(1)
    return (h["Close"] > hi).astype(float), (h["Close"] < lo).astype(float)


def run(h, method, n, stop, trailing, start, end):
    ent, ext = signals(h, method, n)
    sl = slice(start, end)
    o, hi, lo, c = (h[k].loc[sl].values for k in ("Open", "High", "Low", "Close"))
    ent, ext, idx = ent.loc[sl].values, ext.loc[sl].values, h.loc[sl].index
    fee, slip = config.FEE, config.SLIPPAGE
    cash, btc, peak, stop_px, pending, eq, buys, stops = 1.0, 0.0, 0.0, 0.0, None, [], 0, 0
    for i in range(len(c)):
        if pending == "BUY" and btc == 0:
            px = o[i] * (1 + slip)
            btc, cash, peak, buys = cash * (1 - fee) / px, 0.0, px, buys + 1
            stop_px = px * (1 - stop) if stop else 0
        elif pending == "SELL" and btc > 0:
            cash, btc = btc * o[i] * (1 - slip) * (1 - fee), 0.0
        pending = None
        if btc > 0 and stop and lo[i] <= stop_px:            # pojistka na burze zasáhla během hodiny
            fill = min(stop_px, o[i]) * (1 - slip)
            cash, btc, stops = btc * fill * (1 - fee), 0.0, stops + 1
        if btc > 0:
            peak = max(peak, c[i])
            if trailing and stop:
                stop_px = max(stop_px, peak * (1 - stop))
            if ext[i]:
                pending = "SELL"
        elif ent[i]:
            pending = "BUY"
        eq.append(cash + btc * c[i])
    eq = pd.Series(eq, index=idx)
    r = eq.resample("1D").last().pct_change().dropna()
    return {"zisk_pct": round((eq.iloc[-1] - 1) * 100, 1), "max_propad_pct": round((eq / eq.cummax() - 1).min() * 100, 1),
            "sharpe": round(float(r.mean() / r.std() * 365 ** 0.5), 2), "nakupu": buys, "zasahu_pojistky": stops}


def main():
    h = pd.read_csv("data/BTC-USD-1h.csv", parse_dates=["Date"]).set_index("Date").sort_index()
    rows = []
    for (method, n), stop, trailing in itertools.product([("trend", 0), ("pruraz", 24), ("pruraz", 72), ("pruraz", 168)],
                                                         [0, 0.05, 0.08, 0.10, 0.15], [False, True]):
        if stop == 0 and trailing:
            continue
        tr, te = run(h, method, n, stop, trailing, *TRAIN), run(h, method, n, stop, trailing, *TEST)
        rows.append({"metoda": f"{'denní trend' if method == 'trend' else f'průraz {n}h'}",
                     "pojistka": "žádná" if not stop else f"{'posuvná' if trailing else 'pevná'} {int(stop * 100)} %",
                     "trenink": tr, "test": te})
    rows.sort(key=lambda r: r["trenink"]["sharpe"], reverse=True)
    for r in rows[:12] + [x for x in rows if x["pojistka"] == "žádná"]:
        t, e = r["trenink"], r["test"]
        print(f"{r['metoda']:12} {r['pojistka']:14} | TRÉNINK Sharpe {t['sharpe']:>5} zisk {t['zisk_pct']:>6}% | "
              f"TEST zisk {e['zisk_pct']:>6}% propad {e['max_propad_pct']:>6}% Sharpe {e['sharpe']:>5} nákupů {e['nakupu']:>3} pojistka zasáhla {e['zasahu_pojistky']}")
    json.dump(rows, open("results/stop_research.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
