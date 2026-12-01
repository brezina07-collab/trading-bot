"""Hlavní skript: najde nejlepší nastavení na starších datech a poctivě ho otestuje na novějších.

Spuštění:  python run_backtest.py
Výstup:    results/results.json  (pro dashboard)
           results/trades_<strategie>.csv
"""
import json
import pandas as pd
from bot import config
from bot.backtest import load_data, run
from bot.strategies import STRATEGIES, buy_and_hold


def main():
    df = load_data()
    train = df.loc[:config.TRAIN_END]
    test = df.loc[config.TEST_START:]
    print(f"Data: {df.index[0].date()} – {df.index[-1].date()}  ({len(df)} dní)")
    print(f"Trénink: do {config.TRAIN_END} | Test: od {config.TEST_START}\n")

    out = {"period": {"start": str(df.index[0].date()), "end": str(df.index[-1].date()),
                      "train_end": config.TRAIN_END, "test_start": config.TEST_START},
           "settings": {"capital": config.START_CAPITAL, "fee": config.FEE, "slippage": config.SLIPPAGE},
           "strategies": []}

    def record(name, params, sig_full, grid_size):
        r_train = run(train, sig_full.loc[train.index])
        r_test = run(test, sig_full.loc[test.index])
        weekly = r_test["equity"].resample("W").last()
        out["strategies"].append({
            "name": name, "params": params, "tested_combinations": grid_size,
            "train": r_train["metrics"], "test": r_test["metrics"],
            "equity_test": {"dates": [d.date().isoformat() for d in weekly.index],
                            "values": [round(v, 2) for v in weekly.values]},
            "last_trades": r_test["trades"][-10:],
        })
        pd.DataFrame(r_test["trades"]).to_csv(f"results/trades_{name.replace(' ', '_').replace('+', '')}.csv", index=False)
        m = r_test["metrics"]
        print(f"{name:18} {str(params):38} TEST: zisk {m['total_return_pct']:>7}% | max propad {m['max_drawdown_pct']:>6}% "
              f"| Sharpe {m['sharpe']:>5} | obchodů {m['trades']}")

    record("Buy & Hold", {}, buy_and_hold(df), 1)

    for name, (fn, grid) in STRATEGIES.items():
        # Optimalizace: vyber nastavení s nejlepším Sharpe ratio NA TRÉNINKOVÝCH datech
        best = max(grid, key=lambda p: run(train, fn(df, **p).loc[train.index])["metrics"]["sharpe"])
        record(name, best, fn(df, **best), len(grid))

    # Aktuální signál (co by bot udělal zítra)
    for s in out["strategies"]:
        fn = {"Buy & Hold": buy_and_hold, **{k: v[0] for k, v in STRATEGIES.items()}}[s["name"]]
        s["signal_now"] = int(fn(df, **s["params"]).iloc[-1])

    with open("results/results.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("\nUloženo do results/results.json")


if __name__ == "__main__":
    main()
