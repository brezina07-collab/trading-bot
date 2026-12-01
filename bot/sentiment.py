"""Nálada trhu a zprávy.

1) Fear & Greed index (0 = extrémní strach, 100 = extrémní chamtivost)
   - historie: data/fear_greed.csv (2018–2026)
   - aktuální hodnota: veřejné API alternative.me (bez klíče)
2) Titulky zpráv z RSS (krypto, ekonomika, politika) – čte je pak AI rada v bot/agents.py.
"""
import json
import urllib.request
import pandas as pd

FNG_FILE = "data/fear_greed.csv"
FNG_API = "https://api.alternative.me/fng/?limit=30&format=json"

# Zdroje zpráv: zdarma, bez registrace. Můžeš přidat vlastní.
NEWS_FEEDS = {
    "krypto": [
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "https://cointelegraph.com/rss",
    ],
    "ekonomika_a_politika": [
        "https://news.google.com/rss/search?q=Federal+Reserve+OR+inflation+OR+tariffs+OR+SEC+crypto&hl=en-US&gl=US&ceid=US:en",
        "https://feeds.bbci.co.uk/news/business/rss.xml",
    ],
}


def load_fng_history(path: str = FNG_FILE) -> pd.Series:
    df = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
    return df["value"].astype(float)


def fetch_fng_live() -> pd.Series:
    """Posledních 30 dní indexu z alternative.me."""
    with urllib.request.urlopen(FNG_API, timeout=20) as r:
        data = json.load(r)["data"]
    s = pd.Series({pd.to_datetime(int(d["timestamp"]), unit="s").normalize(): float(d["value"]) for d in data})
    return s.sort_index()


def fetch_headlines(max_per_feed: int = 8) -> dict:
    """Vrátí {kategorie: [titulky]}. Když feed nejde načíst, přeskočí ho."""
    try:
        import feedparser
    except ImportError:
        return {}
    out = {}
    for cat, urls in NEWS_FEEDS.items():
        titles = []
        for u in urls:
            try:
                feed = feedparser.parse(u)
                titles += [e.title.strip() for e in feed.entries[:max_per_feed] if getattr(e, "title", "")]
            except Exception:
                continue
        out[cat] = titles
    return out
