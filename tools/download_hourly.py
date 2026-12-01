"""Stáhne hodinové svíčky BTC/USD z Alpaca (zdarma, bez klíče) do data/BTC-USD-1h.csv."""
import pandas as pd
from alpaca.data.historical import CryptoHistoricalDataClient
from alpaca.data.requests import CryptoBarsRequest
from alpaca.data.timeframe import TimeFrame

c = CryptoHistoricalDataClient()
parts, start = [], pd.Timestamp("2020-01-01", tz="UTC")
end = pd.Timestamp.utcnow()
while start < end:
    stop = min(start + pd.Timedelta(days=180), end)
    df = c.get_crypto_bars(CryptoBarsRequest(symbol_or_symbols="BTC/USD", timeframe=TimeFrame.Hour, start=start, end=stop)).df
    if len(df):
        parts.append(df.reset_index())
    print(start.date(), len(df))
    start = stop
d = pd.concat(parts).drop_duplicates("timestamp").sort_values("timestamp")
d = d.rename(columns={"timestamp": "Date", "open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"})
d["Date"] = d["Date"].dt.tz_convert("UTC").dt.strftime("%Y-%m-%d %H:%M:%S")
d[["Date", "Open", "High", "Low", "Close", "Volume"]].to_csv("data/BTC-USD-1h.csv", index=False)
print("hotovo", len(d), d["Date"].iloc[0], d["Date"].iloc[-1])
