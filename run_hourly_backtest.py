"""Test bota v3 (rozhodování každou hodinu) na hodinových datech Alpaca 2021–2026.

Ladění: 2021-05 až 2023-12 | Test: 2024-01 až dnes. Poplatek 0,25 % + skluz 0,05 % za obchod.
Spuštění:  python run_hourly_backtest.py   ->  results/hourly_results.json
"""
import itertools
import json
import pandas as pd

from bot import config
from bot.engine import Params, backtest

TRAIN = ("2021-05-01", "2023-12-31")
TEST = ("2024-01-01", None)


def bh(h, start, end):
    c = h["Close"].loc[start:end] if end else h["Close"].loc[start:]
    eq = c / c.iloc[0]
    r = eq.resample("1D").last().pct_change().dropna()
    return {"zisk_pct": round((eq.iloc[-1] * (1 - config.FEE) - 1) * 100, 1),
            "max_propad_pct": round((eq / eq.cummax() - 1).min() * 100, 1),
            "sharpe": round(float(r.mean() / r.std() * 365 ** 0.5), 2), "nakupu": 1}


def main():
    h = pd.read_csv("data/BTC-USD-1h.csv", parse_dates=["Date"]).set_index("Date").sort_index()
    grid = [Params(ema_len=e, rsi_max=r, stop_atr=s, cooldown_h=c)
            for e, r, s, c in itertools.product((0, 24, 72), (101.0, 80.0), (0.0, 6.0, 10.0, 15.0), (0, 24, 72))
            if not (s == 0 and c > 0)]
    run = lambda p, a, b: backtest(h, p, config.FEE, config.SLIPPAGE, start=a, end=b)

    train = [(p, run(p, *TRAIN)) for p in grid]
    train.sort(key=lambda x: x[1]["sharpe"], reverse=True)
    best = train[0][0]

    rows = []
    for name, p in [("v2: jen denní trend", Params()), ("v3: nejlepší z ladění", best)]:
        tr, te = run(p, *TRAIN), run(p, *TEST)
        rows.append({"strategie": name, "nastaveni": p.label(),
                     **{f"trenink_{k}": v for k, v in tr.items() if k not in ("equity", "params")},
                     **{f"test_{k}": v for k, v in te.items() if k not in ("equity", "params")}})
    rows.append({"strategie": "Koupit a držet", "nastaveni": "—",
                 **{f"trenink_{k}": v for k, v in bh(h, *TRAIN).items()},
                 **{f"test_{k}": v for k, v in bh(h, *TEST).items()}})

    # robustnost: jak dopadlo 10 nejlepších nastavení z ladění v testu (ne jen to jedno vybrané)
    top10 = [{"nastaveni": p.label(), "trenink_sharpe": r["sharpe"],
              "test": {k: v for k, v in run(p, *TEST).items() if k not in ("equity", "params")}} for p, r in train[:10]]

    for r in rows:
        print(f"{r['strategie']:24} TRÉNINK zisk {r['trenink_zisk_pct']:>7}% Sharpe {r['trenink_sharpe']:>5} | "
              f"TEST zisk {r['test_zisk_pct']:>6}% propad {r['test_max_propad_pct']:>6}% Sharpe {r['test_sharpe']:>5} nákupů {r['test_nakupu']}")
    print("\nTop 10 z ladění -> výsledek v testu:")
    for t in top10:
        print(f"  {t['nastaveni']:80} test zisk {t['test']['zisk_pct']:>6}% propad {t['test']['max_propad_pct']:>6}% Sharpe {t['test']['sharpe']}")
    json.dump({"rows": rows, "top10": top10, "best": best.__dict__, "train": TRAIN, "test": TEST},
              open("results/hourly_results.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    main()
