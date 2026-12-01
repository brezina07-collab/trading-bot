"""Strategie = pravidla, kdy být v pozici (1 = držím BTC) a kdy ne (0 = držím dolary).

Každá funkce vrací Series 0/1 pro každý den. Signál z dne D se provede až
na otevírací ceně dne D+1 (to řeší backtest), takže bot 'nevidí do budoucnosti'.
"""
import pandas as pd
from .indicators import sma, rsi, atr


def buy_and_hold(df: pd.DataFrame) -> pd.Series:
    """Srovnávací měřítko: koupím první den a nic nedělám."""
    return pd.Series(1, index=df.index)


def sma_cross(df: pd.DataFrame, fast: int = 50, slow: int = 200) -> pd.Series:
    """Trend: držím, když je rychlý průměr nad pomalým ('golden cross')."""
    return (sma(df["Close"], fast) > sma(df["Close"], slow)).astype(int)


def rsi_reversion(df: pd.DataFrame, buy_below: int = 30, sell_above: int = 70, n: int = 14) -> pd.Series:
    """Návrat k průměru: koupím po velkém propadu (RSI nízko), prodám po růstu (RSI vysoko)."""
    r = rsi(df["Close"], n)
    pos, out = 0, []
    for v in r:
        if pos == 0 and v < buy_below:
            pos = 1
        elif pos == 1 and v > sell_above:
            pos = 0
        out.append(pos)
    return pd.Series(out, index=df.index)


def trend_atr_stop(df: pd.DataFrame, trend: int = 100, atr_mult: float = 3.0) -> pd.Series:
    """Trend + ochranný stop-loss.

    Vstup: cena nad průměrem `trend` dní.
    Výstup: cena spadne pod 'trailing stop' = nejvyšší cena od nákupu − atr_mult × ATR,
            nebo spadne pod průměr. Stop chrání před velkými propady.
    """
    close, ma, a = df["Close"], sma(df["Close"], trend), atr(df)
    pos, peak, out = 0, 0.0, []
    for c, m, at in zip(close, ma, a):
        if pd.isna(m) or pd.isna(at):
            out.append(0)
            continue
        if pos == 0 and c > m:
            pos, peak = 1, c
        elif pos == 1:
            peak = max(peak, c)
            if c < peak - atr_mult * at or c < m:
                pos = 0
        out.append(pos)
    return pd.Series(out, index=df.index)


def sma_fng(df: pd.DataFrame, fng: pd.Series, fast: int = 10, slow: int = 100, greed_cap: int = 80) -> pd.Series:
    """SMA trend + filtr nálady: nedržím, když je trh v euforii (Fear & Greed nad greed_cap)."""
    f = fng.reindex(df.index).ffill()
    trend = sma(df["Close"], fast) > sma(df["Close"], slow)
    return (trend & (f < greed_cap)).astype(int)


def fng_contrarian(df: pd.DataFrame, fng: pd.Series, buy_below: int = 20, sell_above: int = 75) -> pd.Series:
    """'Buď chamtivý, když se ostatní bojí': koupím při extrémním strachu, prodám při chamtivosti."""
    f = fng.reindex(df.index).ffill()
    pos, out = 0, []
    for v in f:
        if pos == 0 and v < buy_below:
            pos = 1
        elif pos == 1 and v > sell_above:
            pos = 0
        out.append(pos)
    return pd.Series(out, index=df.index)


SENTIMENT_STRATEGIES = {
    "SMA + nálada": (sma_fng, [{"fast": f, "slow": s, "greed_cap": g} for f in (10, 20, 50) for s in (100, 150, 200) for g in (70, 80, 90) if f < s]),
    "Kontrarián (nálada)": (fng_contrarian, [{"buy_below": b, "sell_above": s} for b in (10, 15, 20, 25) for s in (60, 70, 75, 85)]),
}

# Mřížka parametrů, které optimalizace vyzkouší (jen na trénovacích datech).
STRATEGIES = {
    "SMA crossover": (sma_cross, [{"fast": f, "slow": s} for f in (10, 20, 50) for s in (100, 150, 200) if f < s]),
    "RSI reversion": (rsi_reversion, [{"buy_below": b, "sell_above": s} for b in (25, 30, 35) for s in (60, 70, 80)]),
    "Trend + ATR stop": (trend_atr_stop, [{"trend": t, "atr_mult": m} for t in (50, 100, 150) for m in (2.0, 3.0, 4.0)]),
}
