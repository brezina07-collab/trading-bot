"""Stáhne historii BTCUSDT perpetual futures z data.binance.vision (veřejná data Binance):
svíčky 1h a 15m + funding rate (poplatek za držení long/short pozice). Ukládá do data/futures/."""
import io
import os
import zipfile
import urllib.request
import pandas as pd

BASE = "https://data.binance.vision/data/futures/um"
OUT = "data/futures"
os.makedirs(OUT, exist_ok=True)


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            z = zipfile.ZipFile(io.BytesIO(r.read()))
            return pd.read_csv(z.open(z.namelist()[0]), header=None)
    except Exception:
        return None


def clean(df):
    if str(df.iloc[0, 0]).isalpha() or not str(df.iloc[0, 0]).lstrip("-").isdigit():
        df = df.iloc[1:]
    return df


def months(start="2020-01"):
    m, end = pd.Period(start, "M"), pd.Timestamp.now("UTC").to_period("M")
    while m <= end:
        yield m
        m += 1


def klines(tf):
    parts = []
    for m in months():
        df = get(f"{BASE}/monthly/klines/BTCUSDT/{tf}/BTCUSDT-{tf}-{m}.zip")
        if df is None:  # měsíc ještě není zveřejněný -> denní soubory
            for d in pd.date_range(m.start_time, min(m.end_time, pd.Timestamp.now() - pd.Timedelta(days=1)), freq="D"):
                x = get(f"{BASE}/daily/klines/BTCUSDT/{tf}/BTCUSDT-{tf}-{d:%Y-%m-%d}.zip")
                if x is not None:
                    parts.append(clean(x))
        else:
            parts.append(clean(df))
        print(tf, m, sum(len(p) for p in parts))
    d = pd.concat(parts).iloc[:, :6]
    d.columns = ["t", "Open", "High", "Low", "Close", "Volume"]
    d["Date"] = pd.to_datetime(d["t"].astype("int64"), unit="ms")
    d = d.drop_duplicates("Date").sort_values("Date")
    d[["Date", "Open", "High", "Low", "Close", "Volume"]].to_csv(f"{OUT}/BTCUSDT-perp-{tf}.csv", index=False)


def funding():
    parts = []
    for m in months():
        df = get(f"{BASE}/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-{m}.zip")
        if df is not None:
            parts.append(clean(df))
    d = pd.concat(parts).iloc[:, :3]
    d.columns = ["t", "interval_h", "rate"]
    d["Date"] = pd.to_datetime(d["t"].astype("int64"), unit="ms")
    d.drop_duplicates("Date").sort_values("Date")[["Date", "rate"]].to_csv(f"{OUT}/BTCUSDT-funding.csv", index=False)
    print("funding", len(d))


if __name__ == "__main__":
    funding()
    klines("1h")
    klines("15m")
