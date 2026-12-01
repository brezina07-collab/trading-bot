"""Převede výsledky (results/) do JSON souborů pro dashboard. Spouštěj po run_backtest.py a paper_trade.py --replay."""
import json

code = open(__file__, encoding="utf-8").read()
res = json.load(open("results/results.json", encoding="utf-8"))
paper = json.load(open("results/paper_state.json", encoding="utf-8"))

metrics, equity = [], []
for s in res["strategies"]:
    t, tr = s["test"], s["train"]
    metrics.append({
        "strategie": s["name"],
        "nastaveni": ", ".join(f"{k}={v}" for k, v in s["params"].items()) or "—",
        "test_zisk_pct": t["total_return_pct"], "test_konec_usd": t["final_value"],
        "test_max_propad_pct": t["max_drawdown_pct"], "test_sharpe": t["sharpe"],
        "test_obchodu": t["trades"], "test_win_rate_pct": t["win_rate_pct"] if t["win_rate_pct"] is not None else 0,
        "test_v_trhu_pct": t["time_in_market_pct"],
        "trenink_zisk_pct": tr["total_return_pct"], "trenink_sharpe": tr["sharpe"],
        "signal_ted": "DRŽET BTC" if s["signal_now"] == 1 else "MIMO TRH",
    })
    for d, v in zip(s["equity_test"]["dates"], s["equity_test"]["values"]):
        equity.append({"datum": d, "strategie": s["name"], "hodnota_usd": v})

trades = [r for r in paper["log"] if r["action"] != "drží"]
trades.append({**paper["log"][-1], "action": "konec (" + paper["log"][-1]["action"] + ")"})
paper_rows = [{"datum": r["date"], "akce": r["action"], "hodnota_uctu_usd": r["value"]} for r in trades]

meta = [{"label": "export_dashboard.py", "value": code, "type": "code", "lang": "python"},
        {"label": "Vstup", "value": "results/results.json, results/paper_state.json (z run_backtest.py a paper_trade.py --replay 2025-06-01)"},
        {"label": "Data", "value": f"BTC-USD denně {res['period']['start']} – {res['period']['end']}, test od {res['period']['test_start']}, poplatek 0,1 % + skluz 0,05 %"}]
for name, rows in [("metrics", metrics), ("equity", equity), ("paper", paper_rows)]:
    json.dump({"rows": rows, "meta": meta}, open(f"results/dash_{name}.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(name, len(rows))

# Test nálady trhu (run_sentiment_backtest.py)
if __import__("os").path.exists("results/sentiment_results.json"):
    sres = json.load(open("results/sentiment_results.json", encoding="utf-8"))
    smeta = meta[:1] + [{"label": "Vstup", "value": "results/sentiment_results.json z run_sentiment_backtest.py"},
                        {"label": "Data", "value": f"BTC-USD + Fear & Greed {sres['period'][0]} – {sres['period'][1]}, ladění do 2021-12-31, test od 2022-01-01"}]
    json.dump({"rows": sres["rows"], "meta": smeta}, open("results/dash_sentiment.json", "w", encoding="utf-8"), ensure_ascii=False)
    print("sentiment", len(sres["rows"]))
