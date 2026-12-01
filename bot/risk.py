"""Risk manager: rozhoduje, KOLIK peněz může být v BTC. Má vždy poslední slovo."""
from dataclasses import dataclass


@dataclass
class RiskRules:
    max_position_pct: float = 0.50   # nejvýš 50 % účtu v BTC
    kill_switch_dd: float = 0.20     # účet spadne o 20 % od maxima -> bot přestane nakupovat
    atr_stop_mult: float = 3.0       # stop-loss: cena spadne o 3× ATR pod nejvyšší cenu od nákupu
    min_rebalance_pct: float = 0.05  # změny menší než 5 % účtu neřeší (šetří poplatky)
    veto_below: float = -0.4         # rada je silně proti -> 0 % v BTC
    half_below: float = 0.2          # rada je nejistá -> jen polovina pozice
    # Pojistka na burze: prodej, když cena během hodiny spadne o X % pod cenu z poslední kontroly.
    # None = vypnuto. V testu 2021–2026 pojistka výsledek ZHORŠILA (prodávala na dně krátkých propadů,
    # které se hned vrátily), proto je ve výchozím stavu vypnutá. Zapnutí: např. 0.08 (= 8 %).
    broker_stop_pct: float | None = None


def target_exposure(trend_on: bool, council: float, equity: float, peak_equity: float,
                    price: float, peak_since_entry: float | None, atr: float, rules: RiskRules) -> tuple[float, str]:
    """Vrátí (podíl účtu v BTC 0–max, vysvětlení).

    Pořadí: pojistky -> trend (otestovaný v backtestu) -> AI rada může pozici jen ZMENŠIT, nikdy zvětšit.
    """
    if peak_equity > 0 and equity < peak_equity * (1 - rules.kill_switch_dd):
        return 0.0, f"KILL-SWITCH: účet je {(1 - equity / peak_equity) * 100:.1f} % pod maximem"
    if peak_since_entry and price < peak_since_entry - rules.atr_stop_mult * atr:
        return 0.0, "STOP-LOSS: cena spadla pod ochranný stop"
    if not trend_on:
        return 0.0, "Trend (SMA 10/100) je dolů -> mimo trh"
    if council <= rules.veto_below:
        return 0.0, f"Trend nahoru, ale rada je silně proti (skóre {council:+.2f}) -> mimo trh"
    if council < rules.half_below:
        return rules.max_position_pct / 2, f"Trend nahoru, rada nejistá (skóre {council:+.2f}) -> poloviční pozice"
    return rules.max_position_pct, f"Trend nahoru a rada souhlasí (skóre {council:+.2f}) -> plná pozice"
