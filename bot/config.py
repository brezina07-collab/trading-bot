"""Nastavení bota. Všechno, co chceš měnit, je tady na jednom místě."""

DATA_FILE = "data/BTC-USD.csv"      # historická denní data (Date, Open, High, Low, Close, Volume)
START_CAPITAL = 10_000.0            # virtuální peníze v USD (žádné skutečné!)
FEE = 0.0025                        # poplatek 0,25 % za obchod (skutečný poplatek Alpaca u krypta, ověřeno na demu)
SLIPPAGE = 0.0005                   # skluz ceny 0,05 % (koupíš o kousek dráž, prodáš levněji)

# Rozdělení dat: na "trénovacích" letech hledáme nejlepší nastavení,
# na "testovacích" letech ověříme, jestli funguje i na datech, která bot nikdy neviděl.
TRAIN_END = "2021-12-31"
TEST_START = "2022-01-01"

RISK_FREE = 0.0                     # bezriziková sazba pro Sharpe ratio
