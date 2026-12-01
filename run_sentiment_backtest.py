"""Pomáhá sledování nálady trhu? Poctivý test na datech, kde máme Fear & Greed index (od 2/2018).

Ladění: 2018-02 až 2021-12 | Test: 2022-01 až konec dat
Spuštění:  python run_sentiment_backtest.py   ->  results/sentiment_results.json
"""
import json
from bot import config
from bot.backtest import load_data, run
from bot.sentiment import load_fng_history
from bot.strategies import STRATEGIES, SENTIMENT_STRATEGIES, buy_and_hold


def main():
    fng = load_fng_history()
    df = load_data().loc[fng.index[0]:]
    train, test = df.loc[:config.TRAIN_END], df.loc[config.TEST_START:]
    print(f"Období {df.index[0].date()} – {df.index[-1].date()} | test od {config.TEST_START}\n")

    rows = []

    def record(name, params, sig, n):
        rt, rs = run(train, sig.loc[train.index]), run(test, sig.loc[test.index])
        m = rs["metrics"]
        rows.append({"strategie": name, "nastaveni": ", ".join(f"{k}={v}" for k, v in params.items()) or "—",
                     "zkouseno_kombinaci": n, "trenink_sharpe": rt["metrics"]["sharpe"],
                     "test_zisk_pct": m["total_return_pct"], "test_max_propad_pct": m["max_drawdown_pct"],
                     "test_sharpe": m["sharpe"], "test_obchodu": m["trades"]})
        print(f"{name:22} {rows[-1]['nastaveni']:34} TEST zisk {m['total_return_pct']:>7}% | propad {m['max_drawdown_pct']:>6}% | Sharpe {m['sharpe']}")

    record("Buy & Hold", {}, buy_and_hold(df), 1)
    fn, grid = STRATEGIES["SMA crossover"]
    best = max(grid, key=lambda p: run(train, fn(df, **p).loc[train.index])["metrics"]["sharpe"])
    record("SMA crossover", best, fn(df, **best), len(grid))
    for name, (fn, grid) in SENTIMENT_STRATEGIES.items():
        best = max(grid, key=lambda p: run(train, fn(df, fng, **p).loc[train.index])["metrics"]["sharpe"])
        record(name, best, fn(df, fng, **best), len(grid))

    json.dump({"rows": rows, "period": [str(df.index[0].date()), str(df.index[-1].date())]},
              open("results/sentiment_results.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
