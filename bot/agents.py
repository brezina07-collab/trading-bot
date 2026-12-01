"""AI investorská rada: několik agentů s různým stylem posoudí situaci a hlasují.

Styly jsou INSPIROVANÉ veřejně známými přístupy slavných investorů (podobně jako projekt
github.com/virattt/ai-hedge-fund). Agenti nejsou ti lidé a nevědí, co by udělali dnes.

Bez API klíče (ANTHROPIC_API_KEY) běží zjednodušená pravidlová verze každého agenta,
takže bot funguje i zdarma.
"""
import json
import os
import re

MODEL = os.getenv("BOT_LLM_MODEL", "claude-sonnet-5-5")

AGENTS = {
    "trend": {
        "jmeno": "Trendový obchodník",
        "styl": "Inspirováno přístupem Paula Tudora Jonese: obchoduj ve směru trendu, chraň kapitál, "
                "nedrž aktivum pod 200denním průměrem, ztráty usekávej rychle.",
    },
    "makro": {
        "jmeno": "Makro investor",
        "styl": "Inspirováno přístupem Stanleyho Druckenmillera: rozhoduje likvidita, centrální banky (Fed), "
                "úrokové sazby, dolar a politika. Sázky dělej jen při výrazné asymetrii.",
    },
    "skeptik": {
        "jmeno": "Hodnotový skeptik",
        "styl": "Inspirováno opatrností Warrena Buffetta a Charlieho Mungera: aktivum bez peněžních toků je spekulace, "
                "nejdůležitější je nepřijít o peníze, buď chamtivý, když se ostatní bojí, a bojácný, když jsou chamtiví.",
    },
    "zpravy": {
        "jmeno": "Analytik zpráv a politiky",
        "styl": "Sleduje titulky: regulace (SEC), politika, cla, války, hacky burz, ETF toky. Hledá události, "
                "které mohou v příštích dnech pohnout cenou. Ignoruje šum a clickbait.",
    },
}

PROMPT = """Jsi člen investiční rady bota, který obchoduje BTC/USD na DEMO účtu (virtuální peníze).
Tvůj styl: {styl}

Aktuální data:
{kontext}

Odpověz POUZE JSONem v tomto tvaru:
{{"signal": "BUY" | "SELL" | "HOLD", "jistota": číslo 0 až 1, "duvod": "max 2 věty česky"}}
BUY = mít BTC v portfoliu, SELL = nemít BTC, HOLD = nevím / nechat jak je.
Nepředstírej jistotu, kterou nemáš. Pokud data nestačí, dej HOLD s nízkou jistotou."""


def build_context(market: dict, headlines: dict) -> str:
    lines = [f"- {k}: {v}" for k, v in market.items()]
    for cat, titles in (headlines or {}).items():
        if titles:
            lines.append(f"- Titulky ({cat}):")
            lines += [f"    • {t}" for t in titles[:10]]
    return "\n".join(lines)


def _parse(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    d = json.loads(m.group(0)) if m else {}
    sig = str(d.get("signal", "HOLD")).upper()
    if sig not in ("BUY", "SELL", "HOLD"):
        sig = "HOLD"
    conf = min(max(float(d.get("jistota", 0.3)), 0.0), 1.0)
    return {"signal": sig, "jistota": conf, "duvod": str(d.get("duvod", ""))[:300]}


def _rule_based(key: str, market: dict) -> dict:
    """Záloha bez AI: jednoduchá pravidla ve stylu daného agenta."""
    p, s200, s100, s10 = market["cena"], market["sma200"], market["sma100"], market["sma10"]
    fng, rsi = market["fear_greed"], market["rsi14"]
    if key == "trend":
        if p > s200 and s10 > s100:
            return {"signal": "BUY", "jistota": 0.7, "duvod": "Cena nad 200denním průměrem a krátký trend roste."}
        if p < s200:
            return {"signal": "SELL", "jistota": 0.7, "duvod": "Cena pod 200denním průměrem."}
        return {"signal": "HOLD", "jistota": 0.4, "duvod": "Trend není jednoznačný."}
    if key == "makro":
        return {"signal": "HOLD", "jistota": 0.2, "duvod": "Bez AI nemám makro data, nehlasuji."}
    if key == "skeptik":
        if fng is not None and fng >= 80:
            return {"signal": "SELL", "jistota": 0.6, "duvod": f"Extrémní chamtivost na trhu (index {fng})."}
        if fng is not None and fng <= 15 and p > s200:
            return {"signal": "BUY", "jistota": 0.5, "duvod": f"Extrémní strach (index {fng}) při zdravém trendu."}
        return {"signal": "HOLD", "jistota": 0.3, "duvod": "Žádný extrém v náladě."}
    if key == "zpravy":
        if rsi > 80:
            return {"signal": "SELL", "jistota": 0.4, "duvod": "Bez AI nečtu zprávy; RSI ukazuje přehřátí."}
        return {"signal": "HOLD", "jistota": 0.2, "duvod": "Bez AI nečtu zprávy, nehlasuji."}
    return {"signal": "HOLD", "jistota": 0.0, "duvod": ""}


COUNCIL_FILE = "results/council.json"


def load_external_council(path: str = COUNCIL_FILE, max_age_hours: float = 20, now=None) -> list | None:
    """Verdikt, který každou noc zapíše naplánovaná úloha v Claude (rešerše zpráv a politiky).

    Vrací hlasy jen tehdy, když je soubor čerstvý; jinak None a bot použije API nebo pravidla.
    """
    from datetime import datetime, timezone
    if not os.path.exists(path):
        return None
    try:
        d = json.load(open(path, encoding="utf-8"))
        created = datetime.fromisoformat(d["created_utc"].replace("Z", "+00:00"))
        now = now or datetime.now(timezone.utc)
        if (now - created).total_seconds() > max_age_hours * 3600:
            return None
        votes = []
        for v in d["votes"]:
            p = _parse(json.dumps(v))
            votes.append({"agent": str(v.get("agent", "?"))[:40], "zdroj": "Claude (denní rešerše)", **p})
        return votes or None
    except Exception:
        return None


def ask_council(market: dict, headlines: dict, client=None) -> list:
    """Zeptá se všech agentů. client = anthropic.Anthropic() nebo None (pak pravidla)."""
    if client is None and os.getenv("ANTHROPIC_API_KEY"):
        try:
            import anthropic
            client = anthropic.Anthropic()
        except Exception:
            client = None
    kontext = build_context(market, headlines)
    votes = []
    for key, a in AGENTS.items():
        vote, zdroj = None, "pravidla"
        if client is not None:
            try:
                msg = client.messages.create(model=MODEL, max_tokens=300,
                                             messages=[{"role": "user", "content": PROMPT.format(styl=a["styl"], kontext=kontext)}])
                vote, zdroj = _parse(msg.content[0].text), "AI"
            except Exception as e:
                vote = None
                zdroj = f"pravidla (AI chyba: {type(e).__name__})"
        if vote is None:
            vote = _rule_based(key, market)
        votes.append({"agent": a["jmeno"], "zdroj": zdroj, **vote})
    return votes


def council_score(votes: list) -> float:
    """Vážený hlas -1 (všichni SELL) až +1 (všichni BUY). HOLD = 0."""
    w = sum(v["jistota"] for v in votes) or 1.0
    return sum({"BUY": 1, "SELL": -1, "HOLD": 0}[v["signal"]] * v["jistota"] for v in votes) / w
