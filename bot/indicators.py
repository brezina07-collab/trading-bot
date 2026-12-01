"""Technické indikátory = matematické 'ukazatele' počítané z ceny."""
import pandas as pd


def sma(series: pd.Series, n: int) -> pd.Series:
    """Klouzavý průměr za posledních n dní (vyhlazuje šum v ceně)."""
    return series.rolling(n).mean()


def rsi(series: pd.Series, n: int = 14) -> pd.Series:
    """RSI 0–100: pod 30 = 'přeprodáno' (hodně padalo), nad 70 = 'překoupeno'."""
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = gain / loss
    return 100 - 100 / (1 + rs)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Průměrné denní rozpětí ceny = jak moc je trh 'divoký'."""
    prev = df["Close"].shift()
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - prev).abs(), (df["Low"] - prev).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()
