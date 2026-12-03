# Chytrý demo trading bot (BTC) – verze 2

⚠️ **Jen virtuální peníze.** Bot umí obchodovat na lokálním virtuálním účtu, nebo na **DEMO účtu Alpaca** (paper trading). Kód záměrně neumí skutečné peníze. Není to investiční rada a minulé výsledky nezaručují budoucí.

## Jak bot rozhoduje (každý den)
```
ceny BTC ──► TREND (SMA 10/100)   ← jediná část, která v testu porazila „koupit a držet“
nálada trhu (Fear & Greed) ─┐
titulky: krypto, Fed, cla, SEC ─┤──► AI RADA 4 agentů ──► skóre −1 … +1
                                │    (trend, makro, skeptik, zprávy/politika)
                                ▼
                       RISK MANAGER (poslední slovo)
                       • max 50 % účtu v BTC
                       • stop-loss 3× ATR
                       • kill-switch: účet −20 % od maxima = konec nákupů
                       • AI rada může pozici jen ZMENŠIT, nikdy zvětšit
                                ▼
                       objednávka na DEMO účtu + zápis do results/journal.csv
```


## Verze 3: nepřetržitý běh (od 1. 12. 2026)
- **Každou hodinu** GitHub spustí `run_live.py`. Bot stáhne hodinová data a rozhodne **BUY / HOLD / SELL / WAIT**.
- Pravidla vstupu a výstupu jsou v `bot/engine.py`. Stejný kód běží v testu (`run_hourly_backtest.py`) i naostro.
- **Stav bota** najdeš kdykoli v souboru **STATUS.md** (otevřeš ho na GitHubu i z mobilu).
- **AI rada** se aktualizuje jednou denně ve 0:45 (naplánovaná úloha v Claude) a platí 26 hodin. Může zablokovat nový nákup, nikdy nenutí koupit.
- **Kill-switch:** když účet klesne o 20 % pod maximum, bot prodá a dál nenakupuje. Odblokování: v `results/live_state.json` přepiš `"halted": true` na `false`.
- **Zastavení bota:** Actions → Trading bot (DEMO) → ⋯ → Disable workflow, a u běžícího běhu Cancel workflow.
- **Nepřetržitý běh:** jeden běh trvá ~6 h (kontrola každou hodinu v :07) a na konci se sám spustí znovu; záloha přes plán každých 6 h.

### Proč se nekupuje a neprodává častěji
Hodinový test 2024–2026 (poplatek 0,25 %): „jen denní trend“ +32,5 %, varianta s hodinovým načasováním vstupů a stop-lossy +19,7 %, koupit a držet +43,9 % (ale propad −55,8 %). Častější obchody přinesly víc poplatků a falešných signálů, proto bot hlídá trh každou hodinu, ale obchoduje jen při skutečné změně trendu.

## Co jsem zjistil při testování (verze 2, denní data)
| Strategie (test 2022–2026, ladění 2018–2021) | Zisk | Max. propad |
|---|---|---|
| Koupit a držet | +39,7 % | −66,9 % |
| **SMA crossover 10/100** | **+103,6 %** | −38,9 % |
| SMA + filtr nálady (Fear & Greed) | +90,4 % | −38,9 % |
| „Kupuj strach, prodávej chamtivost“ | −28,6 % | −50,3 % |

Sledování nálady trhu v testu **nepomohlo**. Proto má AI rada jen právo veta a nemůže nakupovat proti trendu. Studie u AI agentů (LLM) zatím ukazují, že na delších obdobích obvykle nepřekonají prosté „koupit a držet“.

## Instalace (Windows)
1. Nainstaluj Python z python.org a zaškrtni **Add Python to PATH**.
2. Ve složce bota napiš do adresního řádku `cmd` a stiskni Enter.
3. `pip install -r requirements.txt`
4. Kontrola, že vše funguje: `python -m unittest discover tests -v` (má být 15× ok).

## Spuštění
| Příkaz | Co dělá |
|---|---|
| `python run_backtest.py` | test strategií na historii |
| `python run_sentiment_backtest.py` | test, jestli pomáhá nálada trhu |
| `python run_live.py` | jeden den bota na lokálním virtuálním účtu |
| `python run_live.py --broker alpaca` | jeden den bota na **DEMO účtu Alpaca** |
| `python run_live.py --offline` | zkouška bez internetu |

## Napojení na DEMO účet Alpaca (zdarma, funguje i z ČR)
1. Zaregistruj se na **alpaca.markets** jen e-mailem (paper účet nevyžaduje vklad ani ověření).
2. V dashboardu vlevo nahoře přepni na **Paper** účet a klikni **API Keys → Generate New Keys**.
3. Ve složce bota zkopíruj `.env.example` jako `.env` a vlož oba klíče. Soubor `.env` nikomu neposílej.
4. `python run_live.py --broker alpaca`. Objednávky uvidíš v dashboardu Alpaca.
5. Automatický běh: **Plánovač úloh** ve Windows → Vytvořit základní úlohu → denně → Spustit program `python` s argumenty `run_live.py --broker alpaca` a složkou bota v poli „Spustit v“.

## AI rada (volitelné)
Bez klíče běží agenti jako jednoduchá pravidla a nic to nestojí. S klíčem z **console.anthropic.com** (`ANTHROPIC_API_KEY` v `.env`) čtou agenti i titulky zpráv a politiky a hlasují přes Claude. Jeden běh jsou 4 krátké dotazy, tedy zhruba haléře.

Styly agentů jsou **inspirované** veřejně známými přístupy investorů (Tudor Jones, Druckenmiller, Buffett/Munger). Nejsou to ti lidé.

## Co dál (doporučený postup)
1. Nech bota **aspoň 3 měsíce** běžet na demo účtu a sleduj `results/journal.csv`.
2. Porovnávej s „koupit a držet“. Když ho bot neporazí, nemá smysl ho dál ladit.
3. Na skutečné peníze přecházet jen s penězi, které si můžeš dovolit ztratit, a až po vlastním rozhodnutí. Tento kód to záměrně neumí.

## Pokročilé open-source projekty k prozkoumání
- `virattt/ai-hedge-fund`: agenti ve stylu Buffetta, Mungera, Wood atd. Je hlavně pro akcie (analyzuje firmy), na BTC se moc nehodí.
- `TauricResearch/TradingAgents`: „AI obchodní firma“ (analytici, debata býk/medvěd, risk tým). Umí i krypto.
- `tradermonty/claude-trading-skills`: skilly pro Claude Code (backtest, analýza trhu). Před instalací si projdi kód.

Data: BTC-USD 2014–2026 (Yahoo Finance, z repozitáře Delta-F/deltafstation), Fear & Greed 2018–2026 (alternative.me, z repozitáře olaxbt/ai-market-maker, ověřeno proti druhému zdroji).
