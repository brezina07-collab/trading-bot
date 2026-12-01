"""Rozhodovací mozek v3: bot kontroluje trh KAŽDOU HODINU a rozhoduje VSTOUPIT / DRŽET / VYSTOUPIT / ČEKAT.

Stejná funkce `decide` se používá v backtestu i naostro, takže test opravdu testuje to, co pak běží.

Logika (každé pravidlo je vysvětlené v README):
1. REŽIM TRHU (denně): obchoduje se jen když je trend nahoru (SMA 10 > SMA 100 denních svíček).
2. VSTUP (hodinově): v režimu nahoru koupí, až je i krátkodobý trend nahoru (cena nad hodinovým EMA)
   a trh není přehřátý (hodinové RSI pod limitem). Jinak ČEKÁ.
3. VÝSTUP (hodinově): prodá, když se režim otočí dolů, nebo když cena spadne pod ochranný
   "trailing stop" (nejvyšší cena od nákupu minus k × hodinové ATR).
4. PAUZA: po stop-lossu chvíli nevstupuje, aby ho neroztahal rozkolísaný trh.
"""
from dataclasses import dataclass, asdict
import pandas as pd

from .indicators import sma, rsi


@dataclass
class Params:
    fast: int = 10            # denní SMA rychlá
    slow: int = 100           # denní SMA pomalá
    ema_len: int = 0          # hodinové EMA pro načasování vstupu (0 = vypnuto)
    rsi_max: float = 101.0    # nevstupovat, když je hodinové RSI nad touto hodnotou (101 = vypnuto)
    stop_atr: float = 0.0     # trailing stop v násobcích hodinového ATR (0 = vypnuto)
    cooldown_h: int = 0       # pauza po stop-lossu v hodinách

    def label(self):
        return ", ".join(f"{k}={v}" for k, v in asdict(self).items())


def hourly_atr(h: pd.DataFrame, n: int = 24) -> pd.Series:
    prev = h["Close"].shift()
    tr = pd.concat([h["High"] - h["Low"], (h["High"] - prev).abs(), (h["Low"] - prev).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def prepare(h: pd.DataFrame, p: Params) -> pd.DataFrame:
    """Spočítá všechny ukazatele pro hodinová data. Denní režim bere jen UZAVŘENÉ dny (žádný pohled do budoucna)."""
    d = h["Close"].resample("1D").last().dropna()
    regime = (sma(d, p.fast) > sma(d, p.slow)).astype(float)
    regime.index = regime.index + pd.Timedelta(days=1)          # platí až od dalšího dne
    out = pd.DataFrame(index=h.index)
    out["close"] = h["Close"]
    out["regime"] = regime.reindex(h.index, method="ffill").fillna(0)
    out["ema"] = h["Close"].ewm(span=p.ema_len, adjust=False).mean() if p.ema_len else 0.0
    out["rsi"] = rsi(h["Close"], 14)
    out["atr"] = hourly_atr(h)
    return out


def decide(row, state: dict, p: Params, council: float = 0.0) -> tuple[str, str]:
    """Vrátí (akce, důvod). akce: 'BUY', 'SELL', 'HOLD' (držím), 'WAIT' (čekám mimo trh).

    state: {"in_pos": bool, "peak": float|None, "cooldown_left": int}
    council: skóre AI rady −1…+1; při ≤ −0,4 nedovolí nový vstup (nikdy nenutí nakoupit).
    """
    price = row["close"]
    if state["in_pos"]:
        if row["regime"] < 1:
            return "SELL", "Denní trend se otočil dolů"
        if p.stop_atr and state["peak"] and price < state["peak"] - p.stop_atr * row["atr"]:
            return "SELL", f"Trailing stop: cena spadla o víc než {p.stop_atr}× ATR pod maximum od nákupu"
        return "HOLD", "Trend trvá, držím"
    if row["regime"] < 1:
        return "WAIT", "Denní trend je dolů, čekám mimo trh"
    if state.get("cooldown_left", 0) > 0:
        return "WAIT", f"Pauza po stop-lossu (ještě {state['cooldown_left']} h)"
    if council <= -0.4:
        return "WAIT", f"AI rada je silně proti vstupu (skóre {council:+.2f})"
    if p.ema_len and price <= row["ema"]:
        return "WAIT", f"Krátkodobý trend ještě nepotvrdil (cena pod {p.ema_len}h EMA)"
    if row["rsi"] > p.rsi_max:
        return "WAIT", f"Trh je přehřátý (RSI {row['rsi']:.0f}), čekám na zchlazení"
    return "BUY", "Trend nahoru a vstup potvrzen"


def update_state(state: dict, action: str, price: float, p: Params, stopped: bool) -> dict:
    s = dict(state)
    if action == "BUY":
        s.update(in_pos=True, peak=price)
    elif action == "SELL":
        s.update(in_pos=False, peak=None, cooldown_left=p.cooldown_h if stopped else 0)
    elif s["in_pos"]:
        s["peak"] = max(s["peak"] or price, price)
    elif s.get("cooldown_left", 0) > 0:
        s["cooldown_left"] -= 1
    return s


def backtest(h: pd.DataFrame, p: Params, fee: float, slippage: float, start=None, end=None, capital=10_000.0) -> dict:
    """Hodinový backtest: rozhodnutí z hodiny H se provede za otevírací cenu hodiny H+1."""
    ind = prepare(h, p)
    if start:
        ind, h = ind.loc[start:], h.loc[start:]
    if end:
        ind, h = ind.loc[:end], h.loc[:end]
    cash, btc, state = capital, 0.0, {"in_pos": False, "peak": None, "cooldown_left": 0}
    equity, trades, pending = [], 0, None
    opens = h["Open"].values
    for i, (ts, row) in enumerate(ind.iterrows()):
        if pending == "BUY" and cash > 0:
            btc, cash = cash * (1 - fee) / (opens[i] * (1 + slippage)), 0.0
            trades += 1
        elif pending == "SELL" and btc > 0:
            cash, btc = btc * opens[i] * (1 - slippage) * (1 - fee), 0.0
        pending = None
        equity.append(cash + btc * row["close"])
        if pd.isna(row["atr"]) or pd.isna(row["rsi"]):
            continue
        action, why = decide(row, state, p)
        state = update_state(state, action, row["close"], p, stopped=why.startswith("Trailing"))
        if action in ("BUY", "SELL"):
            pending = action
    eq = pd.Series(equity, index=ind.index)
    daily = eq.resample("1D").last().dropna()
    r = daily.pct_change().dropna()
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    return {
        "params": p.label(),
        "zisk_pct": round((eq.iloc[-1] / capital - 1) * 100, 1),
        "rocne_pct": round(((eq.iloc[-1] / capital) ** (1 / years) - 1) * 100, 1) if years > 0 else 0.0,
        "max_propad_pct": round((eq / eq.cummax() - 1).min() * 100, 1),
        "sharpe": round(float(r.mean() / r.std() * (365 ** 0.5)), 2) if r.std() > 0 else 0.0,
        "nakupu": trades,
        "equity": eq,
    }
