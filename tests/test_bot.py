"""Testy bez internetu a bez API klíčů.  Spuštění:  python -m unittest discover tests -v"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot import agents, config, risk  # noqa: E402
from bot.broker import LocalPaperBroker, AlpacaPaperBroker  # noqa: E402

MARKET = {"cena": 100.0, "sma10": 105.0, "sma100": 95.0, "sma200": 90.0, "rsi14": 55.0, "fear_greed": 50}


class FakeClient:
    """Napodobí anthropic.Anthropic() – vrací předem daný text."""
    def __init__(self, text):
        self.text = text
        self.messages = self
        self.calls = 0

    def create(self, **kw):
        self.calls += 1
        return mock.Mock(content=[mock.Mock(text=self.text)])


class BrokenClient(FakeClient):
    def create(self, **kw):
        raise TimeoutError("api down")


class TestAgents(unittest.TestCase):
    def test_parse_messy_json(self):
        v = agents._parse('Jasně! {"signal": "buy", "jistota": 1.7, "duvod": "trend"} hotovo')
        self.assertEqual(v["signal"], "BUY")
        self.assertEqual(v["jistota"], 1.0)

    def test_parse_bad_signal_becomes_hold(self):
        self.assertEqual(agents._parse('{"signal": "MOON"}')["signal"], "HOLD")

    def test_ai_votes(self):
        c = FakeClient('{"signal": "SELL", "jistota": 0.8, "duvod": "Fed zvedá sazby"}')
        votes = agents.ask_council(MARKET, {"krypto": ["SEC schválila ETF"]}, client=c)
        self.assertEqual(c.calls, len(agents.AGENTS))
        self.assertTrue(all(v["zdroj"] == "AI" and v["signal"] == "SELL" for v in votes))
        self.assertAlmostEqual(agents.council_score(votes), -1.0)

    def test_fallback_when_ai_fails(self):
        votes = agents.ask_council(MARKET, {}, client=BrokenClient(""))
        self.assertTrue(all("pravidla" in v["zdroj"] for v in votes))
        self.assertEqual(votes[0]["signal"], "BUY")  # trend agent: cena nad SMA200 a SMA10 > SMA100

    def test_headlines_in_prompt(self):
        ctx = agents.build_context(MARKET, {"politika": ["Nová cla na čipy"]})
        self.assertIn("Nová cla na čipy", ctx)


class TestExternalCouncil(unittest.TestCase):
    def _write(self, created):
        p = os.path.join(tempfile.mkdtemp(), "council.json")
        json.dump({"created_utc": created, "summary": "x", "votes": [
            {"agent": "Makro investor", "signal": "sell", "jistota": 0.7, "duvod": "Fed"},
            {"agent": "Analytik zpráv a politiky", "signal": "BUY", "jistota": 0.4, "duvod": "ETF"}]}, open(p, "w"))
        return p

    def test_fresh_file_is_used(self):
        from datetime import datetime, timezone
        p = self._write("2026-12-02T00:00:00Z")
        v = agents.load_external_council(p, now=datetime(2026, 12, 2, 0, 30, tzinfo=timezone.utc))
        self.assertEqual([x["signal"] for x in v], ["SELL", "BUY"])
        self.assertTrue(all(x["zdroj"].startswith("Claude") for x in v))

    def test_old_file_is_ignored(self):
        from datetime import datetime, timezone
        p = self._write("2026-11-30T00:00:00Z")
        self.assertIsNone(agents.load_external_council(p, now=datetime(2026, 12, 2, 0, 30, tzinfo=timezone.utc)))

    def test_missing_or_broken_file(self):
        self.assertIsNone(agents.load_external_council("neexistuje.json"))
        p = os.path.join(tempfile.mkdtemp(), "c.json")
        open(p, "w").write("{rozbité")
        self.assertIsNone(agents.load_external_council(p))


class TestRisk(unittest.TestCase):
    R = risk.RiskRules()

    def t(self, **kw):
        base = dict(trend_on=True, council=0.5, equity=100, peak_equity=100, price=100, peak_since_entry=None, atr=2, rules=self.R)
        base.update(kw)
        return risk.target_exposure(**base)[0]

    def test_full(self):
        self.assertEqual(self.t(), 0.5)

    def test_half_when_unsure(self):
        self.assertEqual(self.t(council=0.0), 0.25)

    def test_veto(self):
        self.assertEqual(self.t(council=-0.6), 0.0)

    def test_council_cannot_buy_against_trend(self):
        self.assertEqual(self.t(trend_on=False, council=1.0), 0.0)

    def test_kill_switch(self):
        self.assertEqual(self.t(equity=79, peak_equity=100), 0.0)

    def test_stop_loss(self):
        self.assertEqual(self.t(price=93, peak_since_entry=100, atr=2), 0.0)


class TestBrokers(unittest.TestCase):
    def test_local_buy_sell(self):
        p = os.path.join(tempfile.mkdtemp(), "acct.json")
        b = LocalPaperBroker(p)
        b.buy_usd(5000, 100)
        self.assertAlmostEqual(b.btc_qty(), 5000 * (1 - config.FEE) / 100.05, places=6)
        b.sell_qty(b.btc_qty(), 110)
        self.assertEqual(b.btc_qty(), 0)
        self.assertGreater(b.equity(110), 10000)
        self.assertTrue(os.path.exists(p))

    def test_alpaca_needs_keys(self):
        with mock.patch.dict(os.environ, {"ALPACA_API_KEY": "", "ALPACA_SECRET_KEY": ""}):
            with self.assertRaises(SystemExit):
                AlpacaPaperBroker()

    def test_alpaca_is_paper_and_sends_notional(self):
        from alpaca.trading.client import TradingClient
        with mock.patch.dict(os.environ, {"ALPACA_API_KEY": "k", "ALPACA_SECRET_KEY": "s"}), \
             mock.patch.object(TradingClient, "get_account", return_value=mock.Mock(account_number="PA123", equity="100000")), \
             mock.patch.object(TradingClient, "submit_order", return_value=mock.Mock(id="ord-1")) as sub:
            b = AlpacaPaperBroker()
            self.assertIn("paper-api", b.c._base_url.value)
            msg = b.buy_usd(1234.567)
            req = sub.call_args[0][0]
            self.assertEqual(req.symbol, "BTC/USD")
            self.assertEqual(float(req.notional), 1234.57)
            self.assertIn("ord-1", msg)


class TestEngine(unittest.TestCase):
    from bot.engine import Params
    P = Params(ema_len=24, rsi_max=80, stop_atr=5, cooldown_h=24)
    ROW = {"close": 100.0, "regime": 1.0, "ema": 95.0, "rsi": 55.0, "atr": 2.0}

    def d(self, row=None, **st):
        from bot.engine import decide
        state = {"in_pos": False, "peak": None, "cooldown_left": 0}
        state.update(st)
        return decide({**self.ROW, **(row or {})}, state, self.P, st.pop("council", 0.0) if "council" in st else 0.0)[0]

    def test_buy_when_all_ok(self):
        self.assertEqual(self.d(), "BUY")

    def test_wait_in_downtrend(self):
        self.assertEqual(self.d({"regime": 0.0}), "WAIT")

    def test_wait_below_ema_or_overheated(self):
        self.assertEqual(self.d({"ema": 101.0}), "WAIT")
        self.assertEqual(self.d({"rsi": 85.0}), "WAIT")

    def test_wait_in_cooldown(self):
        self.assertEqual(self.d(cooldown_left=5), "WAIT")

    def test_council_veto_blocks_entry_only(self):
        from bot.engine import decide
        st = {"in_pos": False, "peak": None, "cooldown_left": 0}
        self.assertEqual(decide(self.ROW, st, self.P, -0.6)[0], "WAIT")
        st_in = {"in_pos": True, "peak": 100.0, "cooldown_left": 0}
        self.assertEqual(decide(self.ROW, st_in, self.P, -0.6)[0], "HOLD")

    def test_exit_on_regime_flip_and_trailing_stop(self):
        self.assertEqual(self.d({"regime": 0.0}, in_pos=True, peak=100.0), "SELL")
        self.assertEqual(self.d({"close": 89.0}, in_pos=True, peak=100.0), "SELL")   # 100 - 5*2 = 90
        self.assertEqual(self.d({"close": 95.0}, in_pos=True, peak=100.0), "HOLD")

    def test_backtest_no_lookahead_and_fees(self):
        import pandas as pd
        from bot.engine import Params, backtest
        h = pd.read_csv("data/BTC-USD-1h.csv", parse_dates=["Date"]).set_index("Date").loc["2023-01-01":"2023-12-31"]
        r0 = backtest(h, Params(fast=5, slow=20), 0.0, 0.0)
        r1 = backtest(h, Params(fast=5, slow=20), 0.0025, 0.0005)
        self.assertGreater(r0["zisk_pct"], r1["zisk_pct"])     # poplatky musí výsledek zhoršit
        self.assertGreater(r1["nakupu"], 0)


class TestProtection(unittest.TestCase):
    def test_alpaca_protect_sends_stop_limit_and_cancels_old(self):
        from alpaca.trading.client import TradingClient
        old = mock.Mock(id="old-1", side="OrderSide.SELL")
        with mock.patch.dict(os.environ, {"ALPACA_API_KEY": "k", "ALPACA_SECRET_KEY": "s"}), \
             mock.patch.object(TradingClient, "get_account", return_value=mock.Mock(account_number="PA1")), \
             mock.patch.object(TradingClient, "get_orders", return_value=[old]), \
             mock.patch.object(TradingClient, "cancel_order_by_id") as cancel, \
             mock.patch.object(TradingClient, "submit_order", return_value=mock.Mock(id="stop-1")) as sub:
            msg = AlpacaPaperBroker().protect(0.01, 50000)
            cancel.assert_called_once_with("old-1")
            req = sub.call_args[0][0]
            self.assertEqual(float(req.stop_price), 50000)
            self.assertLess(float(req.limit_price), 50000)
            self.assertIn("stop-1", msg)

    def test_protection_off_by_default(self):
        self.assertIsNone(risk.RiskRules().broker_stop_pct)


class TestFullCycle(unittest.TestCase):
    def _run(self, h, votes, broker_path, d):
        import run_live
        with mock.patch.object(run_live, "fetch_hourly", return_value=h), \
             mock.patch.object(run_live, "STATE", os.path.join(d, "s.json")), \
             mock.patch.object(run_live, "JOURNAL", os.path.join(d, "j.csv")), \
             mock.patch.object(run_live, "STATUS", os.path.join(d, "STATUS.md")), \
             mock.patch.object(run_live, "LocalPaperBroker", lambda: LocalPaperBroker(broker_path)), \
             mock.patch.object(run_live.agents, "load_external_council", return_value=votes), \
             mock.patch.object(sys, "argv", ["run_live.py", "--offline"]):
            run_live.main()

    def test_buys_in_uptrend_then_sells_in_downtrend(self):
        import pandas as pd
        h = pd.read_csv("data/BTC-USD-1h.csv", parse_dates=["Date"]).set_index("Date")
        d = tempfile.mkdtemp()
        acct = os.path.join(d, "a.json")
        self._run(h.loc[:"2024-03-01 12:00"], None, acct, d)            # silný růst
        a1 = json.load(open(acct))
        self.assertGreater(a1["btc"], 0)
        self.assertAlmostEqual(a1["cash"], 5000, delta=5)              # max 50 % účtu
        status = open(os.path.join(d, "STATUS.md"), encoding="utf-8").read()
        self.assertIn("BUY", status)
        self._run(h.loc[:"2026-11-30 12:00"], None, acct, d)            # sestupný trend
        a2 = json.load(open(acct))
        self.assertEqual(a2["btc"], 0)
        journal = open(os.path.join(d, "j.csv"), encoding="utf-8").read()
        self.assertIn("SELL", journal)

    def test_council_veto_blocks_buy(self):
        import pandas as pd
        h = pd.read_csv("data/BTC-USD-1h.csv", parse_dates=["Date"]).set_index("Date").loc[:"2024-03-01 12:00"]
        d = tempfile.mkdtemp()
        acct = os.path.join(d, "a.json")
        veto = [{"agent": "x", "zdroj": "Claude", "signal": "SELL", "jistota": 0.9, "duvod": "zprávy"}]
        self._run(h, veto, acct, d)
        self.assertFalse(os.path.exists(acct))                          # žádný obchod = účet beze změny
        self.assertIn("AI rada je silně proti", open(os.path.join(d, "j.csv"), encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
