"""Bot v3 – jeden cyklus. GitHub ho pouští KAŽDOU HODINU (nepřetržitě, 24/7).

Cyklus: hodinová data -> režim trhu -> rozhodnutí VSTUP / DRŽ / VÝSTUP / ČEKEJ -> pojistky -> objednávka na DEMO účtu
        -> zápis do results/journal.csv a přehled STATUS.md (ten si můžeš otevřít na GitHubu i z mobilu).

Spuštění ručně:
    python run_live.py                   # lokální virtuální účet
    python run_live.py --broker alpaca   # DEMO účet Alpaca
    python run_live.py --offline         # bez internetu, z data/BTC-USD-1h.csv
"""
import argparse
import csv
import json
import os
from datetime import datetime, timezone

import pandas as pd

from bot import agents
from bot.broker import AlpacaPaperBroker, LocalPaperBroker
from bot.engine import Params, decide, prepare
from bot.risk import RiskRules

STATE = "results/live_state.json"
JOURNAL = "results/journal.csv"
STATUS = "STATUS.md"
PARAMS = Params()          # pravidla, která v hodinovém testu 2024–2026 dopadla nejlépe (viz run_hourly_backtest.py)
RULES = RiskRules()


def load_env():
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass


def fetch_hourly(offline: bool) -> pd.DataFrame:
    """Hodinové svíčky BTC/USD za posledních ~200 dní (Alpaca, zdarma). Poslední neuzavřená hodina se zahodí."""
    if offline:
        h = pd.read_csv("data/BTC-USD-1h.csv", parse_dates=["Date"]).set_index("Date").sort_index()
        return h
    from alpaca.data.historical import CryptoHistoricalDataClient
    from alpaca.data.requests import CryptoBarsRequest
    from alpaca.data.timeframe import TimeFrame
    start = pd.Timestamp.now("UTC") - pd.Timedelta(days=200)
    df = CryptoHistoricalDataClient().get_crypto_bars(
        CryptoBarsRequest(symbol_or_symbols="BTC/USD", timeframe=TimeFrame.Hour, start=start)).df.reset_index()
    df = df.set_index("timestamp")[["open", "high", "low", "close", "volume"]]
    df.columns = ["Open", "High", "Low", "Close", "Volume"]
    df.index = df.index.tz_convert("UTC").tz_localize(None)
    now_hour = pd.Timestamp.now("UTC").tz_localize(None).floor("h")
    return df[df.index < now_hour]


def load_state(equity: float) -> dict:
    if os.path.exists(STATE):
        s = json.load(open(STATE, encoding="utf-8"))
    else:
        s = {}
    s.setdefault("start_equity", equity)
    s.setdefault("start_time", datetime.now(timezone.utc).isoformat(timespec="minutes"))
    s.setdefault("peak_equity", equity)
    s.setdefault("peak", None)
    s.setdefault("cooldown_until", None)
    s.setdefault("halted", False)
    return s


def write_status(s, market, action, why, equity, qty, price, council_votes):
    pl = equity - s["start_equity"]
    rows = []
    if os.path.exists(JOURNAL):
        with open(JOURNAL, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    trades = [r for r in rows if r["akce"] in ("BUY", "SELL")]
    lines = [
        "# Stav trading bota (DEMO účet)",
        "",
        f"_Aktualizováno: {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC · bot běží každou hodinu_",
        "",
        "| | |", "|---|---|",
        f"| Cena BTC | {price:,.0f} $ |",
        f"| Režim trhu (denní trend) | {'📈 NAHORU – může obchodovat' if market['regime'] else '📉 DOLŮ – čeká mimo trh'} |",
        f"| Poslední rozhodnutí | **{action}** – {why} |",
        f"| Pozice | {qty:.6f} BTC ({qty * price:,.0f} $) |",
        f"| Obchody hlavního bota | {len(trades)} |",
        f"| Hodnota celého demo účtu | {equity:,.2f} $ (účet sdílí i minutový bot s Ethereem) |",
        f"| Změna celého účtu od {s['start_time'][:10]} | {pl:+,.2f} $ ({pl / s['start_equity'] * 100:+.2f} %) |",
        f"| Pojistka (kill-switch) | {'🛑 AKTIVNÍ – nenakupuje' if s['halted'] else 'v pořádku'} |",
        "",
        "## Graf ceny a obchodů",
        "![Cena BTC](charts/cena.png)",
        "",
        "## Vývoj účtu",
        "![Účet](charts/ucet.png)",
        "",
        "## AI rada (denní rešerše zpráv)",
    ]
    if council_votes:
        lines += ["| Agent | Hlas | Jistota | Důvod |", "|---|---|---|---|"]
        lines += [f"| {v['agent']} | {v['signal']} | {v['jistota']:.1f} | {v['duvod']} |" for v in council_votes]
    else:
        lines.append("Dnes žádný čerstvý verdikt – bot rozhoduje jen podle trhu.")
    lines += ["", f"## Poslední obchody ({len(trades)} celkem)"]
    if trades:
        lines += ["| Čas (UTC) | Akce | Cena | Důvod |", "|---|---|---|---|"]
        lines += [f"| {r['cas_utc'][:16]} | {r['akce']} | {float(r['cena']):,.0f} $ | {r['duvod']} |" for r in trades[-10:][::-1]]
    else:
        lines.append("Zatím žádný obchod.")
    lines += ["", "## Jak bota zastavit",
              "GitHub → **Actions** → vlevo **Trading bot (DEMO)** → vpravo nahoře **⋯** → **Disable workflow**, "
              "a pak u právě běžícího běhu (žlutý kroužek) klikni **Cancel workflow**. "
              "Zapnutí: **Enable workflow** a **Run workflow**."]
    open(STATUS, "w", encoding="utf-8").write("\n".join(lines) + "\n")


def make_charts(h: pd.DataFrame, start_equity: float):
    """Obrázky do STATUS.md: cena BTC za 90 dní s trendem a obchody + vývoj účtu od spuštění."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    out = os.path.join(os.path.dirname(STATUS) or ".", "charts")     # vedle STATUS.md (v testech do dočasné složky)
    os.makedirs(out, exist_ok=True)
    j = pd.read_csv(JOURNAL, parse_dates=["cas_utc"]) if os.path.exists(JOURNAL) else pd.DataFrame()
    if len(j):
        j["cas_utc"] = j["cas_utc"].dt.tz_localize(None) if j["cas_utc"].dt.tz is not None else j["cas_utc"]

    # 1) cena + denní průměry + nákupy/prodeje
    d = h["Close"].resample("1D").last().dropna()
    last = h.loc[h.index >= h.index[-1] - pd.Timedelta(days=90), "Close"]
    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=110)
    ax.plot(last.index, last.values, color="#1f2937", lw=1.2, label="Cena BTC (hodinově)")
    for n, col in ((PARAMS.fast, "#2563eb"), (PARAMS.slow, "#f59e0b")):
        m = d.rolling(n).mean()
        m = m[m.index >= last.index[0]]
        ax.plot(m.index, m.values, color=col, lw=1.6, label=f"Průměr {n} dní")
    if len(j):
        for act, mk, col in (("BUY", "^", "#16a34a"), ("SELL", "v", "#dc2626")):
            t = j[(j["akce"] == act) & (j["cas_utc"] >= last.index[0])]
            ax.scatter(t["cas_utc"], t["cena"], marker=mk, s=90, color=col, zorder=5, label="Nákup" if act == "BUY" else "Prodej")
    ax.set_title("BTC za posledních 90 dní – bot nakupuje, když modrá čára vede nad oranžovou")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(alpha=0.25)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m."))
    fig.tight_layout()
    fig.savefig(os.path.join(out, "cena.png"))
    plt.close(fig)

    # 2) vývoj účtu
    fig, ax = plt.subplots(figsize=(10, 3.2), dpi=110)
    if len(j):
        ax.plot(j["cas_utc"], j["ucet_usd"], color="#16a34a", lw=1.6, label="Hodnota účtu")
    ax.axhline(start_equity, color="#6b7280", ls="--", lw=1, label="Start")
    ax.set_title("Hodnota demo účtu od spuštění bota ($)")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(alpha=0.25)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m. %H:%M"))
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(os.path.join(out, "ucet.png"))
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--broker", choices=["local", "alpaca"], default="local")
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()
    load_env()

    h = fetch_hourly(a.offline)
    ind = prepare(h, PARAMS).dropna()
    row = ind.iloc[-1]
    price = float(row["close"])

    broker = AlpacaPaperBroker() if a.broker == "alpaca" else LocalPaperBroker()
    equity = broker.equity(price)
    qty = broker.btc_qty()
    s = load_state(equity)
    s["peak_equity"] = max(s["peak_equity"], equity)
    now = pd.Timestamp.now("UTC").tz_localize(None)

    in_pos = qty * price > 0.01 * equity          # drobné zbytky po poplatcích nepočítáme jako pozici
    if in_pos:
        s["peak"] = max(s["peak"] or price, price)
    cooldown_left = 0
    if s["cooldown_until"]:
        cooldown_left = max(0, int((pd.Timestamp(s["cooldown_until"]) - now).total_seconds() // 3600))

    votes = agents.load_external_council(max_age_hours=26)
    council = agents.council_score(votes) if votes else 0.0
    action, why = decide(row, {"in_pos": in_pos, "peak": s["peak"], "cooldown_left": cooldown_left}, PARAMS, council)

    # Pojistka: účet o víc než 20 % pod maximem -> zavřít a nenakupovat, dokud to Jiří neodblokuje.
    if equity < s["peak_equity"] * (1 - RULES.kill_switch_dd):
        s["halted"] = True
    if s["halted"]:
        action, why = ("SELL", "KILL-SWITCH: účet je víc než 20 % pod maximem") if in_pos else ("WAIT", "KILL-SWITCH aktivní – nenakupuji")

    result = "—"
    if action == "BUY":
        usd = RULES.max_position_pct * equity - qty * price
        if usd > RULES.min_rebalance_pct * equity:
            result = broker.buy_usd(usd, price)
            s["peak"] = price
        else:
            action, why = "HOLD", why + " (pozice už je plná)"
    elif action == "SELL" and qty > 0:
        result = broker.sell_qty(qty, price)
        if why.startswith("Trailing"):
            s["cooldown_until"] = (now + pd.Timedelta(hours=PARAMS.cooldown_h)).isoformat()
        s["peak"] = None
    if not in_pos and action != "BUY":
        s["peak"] = None

    protection = ""
    if RULES.broker_stop_pct and broker.btc_qty() > 0 and action != "SELL":
        protection = broker.protect(broker.btc_qty(), price * (1 - RULES.broker_stop_pct))

    equity_after = broker.equity(price)
    qty_after = broker.btc_qty()
    json.dump(s, open(STATE, "w", encoding="utf-8"), indent=1)

    print(f"=== {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC | BTC {price:,.0f} $ | režim {'NAHORU' if row['regime'] else 'DOLŮ'} | RSI {row['rsi']:.0f} ===")
    if votes:
        for v in votes:
            print(f"  {v['agent']:28} {v['signal']:4} ({v['jistota']:.1f}) {v['duvod']}")
    print(f"  Skóre AI rady: {council:+.2f}")
    print(f"  Rozhodnutí: {action} – {why}")
    print(f"  Provedeno: {result}")
    if protection:
        print(f"  Pojistka na burze: {protection}")
    print(f"  Účet: {equity_after:,.2f} $ | pozice {qty_after:.6f} BTC ({a.broker})")

    new = not os.path.exists(JOURNAL)
    with open(JOURNAL, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["cas_utc", "broker", "cena", "rezim", "rsi", "skore_rady", "akce", "duvod", "provedeno", "ucet_usd", "btc"])
        w.writerow([datetime.now(timezone.utc).isoformat(timespec="seconds"), a.broker, round(price, 2), int(row["regime"]),
                    round(float(row["rsi"]), 1), round(council, 3), action, why, result, round(equity_after, 2), round(qty_after, 6)])
    try:
        make_charts(h, s["start_equity"])
    except Exception as e:                      # graf nesmí shodit obchodování
        print(f"  Graf se nepodařilo vykreslit: {e}")
    write_status(s, {"regime": int(row["regime"])}, action, why, equity_after, qty_after, price, votes)


if __name__ == "__main__":
    main()
