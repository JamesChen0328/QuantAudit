"""Unit tests for QuantAudit multi-broker CSV/TSV/JSON parsers."""

import json
import tempfile
import unittest
from pathlib import Path

from quantaudit.parsers import Trade, detect_csv_format, load_trades


class TestBrokerParsers(unittest.TestCase):
    def _load_text(self, content: str, suffix: str = ".csv"):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / f"sample{suffix}"
            p.write_text(content, encoding="utf-8")
            return load_trades(p)

    def test_ibkr_flex_realized_csv(self):
        ibkr_csv = (
            "Symbol,DateTime,Quantity,TradePrice,IBCommission,Buy/Sell,FifoPnlRealized,Open/CloseIndicator\n"
            "AAPL,2026-12-01;09:35:00,100,200.00,-1.00,BUY,0,O\n"
            "AAPL,2026-12-01;14:10:00,-100,206.50,-1.00,SELL,648.00,C\n"
            "NVDA,2026-12-02;10:00:00,-50,140.00,-0.80,SELL,0,O\n"
            "NVDA,2026-12-02;15:20:00,50,136.00,-0.80,BUY,198.40,C\n"
        )
        trades, _ = self._load_text(ibkr_csv)
        self.assertEqual(len(trades), 2)
        self.assertEqual(trades[0].symbol, "AAPL")
        self.assertEqual(trades[0].side, "long")
        self.assertAlmostEqual(trades[0].pnl, 648.00)
        self.assertEqual(trades[1].symbol, "NVDA")
        self.assertEqual(trades[1].side, "short")
        self.assertAlmostEqual(trades[1].pnl, 198.40)
        self.assertAlmostEqual(trades[0].commission, 2.00)
        self.assertAlmostEqual(trades[1].commission, 1.60)
        self.assertAlmostEqual(trades[0].return_pct, 648.00 / (206.50 * 100) * 100)
        self.assertAlmostEqual(trades[1].return_pct, 198.40 / (136.00 * 50) * 100)

    def test_ibkr_realized_sample_records_both_legs_commissions(self):
        from quantaudit.practical import compute_practical_metrics

        path = Path(__file__).resolve().parent.parent / "samples" / "sample_ibkr_flex.csv"
        trades, _ = load_trades(path)
        self.assertEqual([t.pnl for t in trades], [468.00, 168.40, -152.00])
        for trade, expected in zip(trades, [2.00, 1.60, 2.00]):
            self.assertAlmostEqual(trade.commission, expected)
        fees = compute_practical_metrics(trades)["fees"]
        self.assertAlmostEqual(fees["net_pnl_usd"], 484.40)
        self.assertAlmostEqual(fees["total_fees_usd"], 5.60)
        self.assertAlmostEqual(fees["gross_pnl_usd"], 490.00)

    def test_ibkr_fifo_fallback_deducts_both_legs_commissions(self):
        import csv
        import io

        path = Path(__file__).resolve().parent.parent / "samples" / "sample_ibkr_flex.csv"
        with path.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        for mode in ("absent", "blank"):
            with self.subTest(mode=mode):
                variant = [dict(row) for row in rows]
                for row in variant:
                    if mode == "absent":
                        del row["FifoPnlRealized"]
                    else:
                        row["FifoPnlRealized"] = ""
                buf = io.StringIO()
                writer = csv.DictWriter(buf, fieldnames=list(variant[0]))
                writer.writeheader()
                writer.writerows(variant)
                trades, _ = self._load_text(buf.getvalue())
                self.assertEqual(len(trades), 3)
                for trade, pnl, fee in zip(trades, [468.00, 168.40, -152.00], [2.00, 1.60, 2.00]):
                    self.assertAlmostEqual(trade.pnl, pnl)
                    self.assertAlmostEqual(trade.commission, fee)

    def test_ibkr_realized_partial_closes_and_unmatched_close_fees(self):
        data = (
            "Symbol,DateTime,Quantity,TradePrice,IBCommission,Buy/Sell,FifoPnlRealized,Open/CloseIndicator\n"
            "AAPL,2026-12-01 10:00,10,100,-2.00,BUY,0,O\n"
            "AAPL,2026-12-01 11:00,-4,103,-0.40,SELL,10.80,C\n"
            "AAPL,2026-12-01 12:00,-6,100,-0.60,SELL,-1.80,C\n"
            "MSFT,2026-12-02 10:00,-5,200,-1.00,SELL,10,C\n"
            "TSLA,2026-12-04 10:00,-2,100,-0.50,SELL,-0.50,C\n"
        )
        trades, _ = self._load_text(data)
        self.assertEqual([t.pnl for t in trades], [10.80, -1.80, 10.00, -0.50])
        for trade, expected in zip(trades, [1.20, 1.80, 1.00, 0.50]):
            self.assertAlmostEqual(trade.commission, expected)

        reversal = (
            "Symbol,DateTime,Quantity,TradePrice,IBCommission,Buy/Sell,FifoPnlRealized,Open/CloseIndicator\n"
            "SPY,2026-12-01 10:00,4,100,-1.00,BUY,0,O\n"
            "SPY,2026-12-01 11:00,-6,102,-1.50,SELL,6.00,C;O\n"
            "SPY,2026-12-01 12:00,2,101,-0.50,BUY,1.00,C\n"
        )
        trades, _ = self._load_text(reversal)
        self.assertEqual([t.pnl for t in trades], [6.00, 1.00])
        self.assertEqual([t.side for t in trades], ["long", "short"])
        self.assertAlmostEqual(trades[0].commission, 2.00)
        self.assertAlmostEqual(trades[1].commission, 1.00)

    def test_alpaca_json_fifo_pairing(self):
        alpaca_fills = [
            {"symbol": "SPY", "side": "buy", "filled_qty": "10", "filled_avg_price": "500.00", "filled_at": "2026-12-01T14:30:00Z", "status": "filled"},
            {"symbol": "SPY", "side": "sell", "filled_qty": "10", "filled_avg_price": "507.50", "filled_at": "2026-12-01T18:00:00Z", "status": "filled"},
            {"symbol": "QQQ", "side": "sell", "filled_qty": "20", "filled_avg_price": "450.00", "filled_at": "2026-12-02T14:35:00Z", "status": "filled"},
            {"symbol": "QQQ", "side": "buy", "filled_qty": "20", "filled_avg_price": "453.00", "filled_at": "2026-12-02T16:15:00Z", "status": "filled"},
        ]
        trades, _ = self._load_text(json.dumps(alpaca_fills), suffix=".json")
        self.assertEqual(len(trades), 2)
        self.assertEqual(trades[0].side, "long")
        self.assertAlmostEqual(trades[0].pnl, 75.0)
        self.assertEqual(trades[1].side, "short")
        self.assertAlmostEqual(trades[1].pnl, -60.0)

    def test_mt5_deals_tsv_parser(self):
        mt5_tsv = (
            "Time\tPosition\tSymbol\tType\tDirection\tVolume\tPrice\tCommission\tSwap\tProfit\tComment\n"
            "2026.12.01 09:00:00\t101\tEURUSD\tbuy\tin\t1.00\t1.0800\t-3.50\t0.00\t0.00\tentry\n"
            "2026.12.01 13:15:00\t101\tEURUSD\tsell\tout\t1.00\t1.0845\t-3.50\t-1.20\t450.00\ttp\n"
            "2026.12.02 08:30:00\t102\tXAUUSD\tsell\tin\t0.50\t2650.00\t-2.00\t0.00\t0.00\tentry\n"
            "2026.12.02 10:00:00\t102\tXAUUSD\tbuy\tout\t0.50\t2660.00\t-2.00\t0.00\t-500.00\tsl\n"
        )
        trades, _ = self._load_text(mt5_tsv, suffix=".tsv")
        self.assertEqual(len(trades), 2)
        self.assertEqual(trades[0].symbol, "EURUSD")
        self.assertEqual(trades[0].side, "long")
        self.assertAlmostEqual(trades[0].pnl, 441.80)
        self.assertEqual(trades[1].side, "short")
        self.assertAlmostEqual(trades[1].pnl, -504.00)

    def test_ninjatrader8_csv_accounting_negatives(self):
        nt_csv = (
            "Trade number,Instrument,Account,Strategy,Market pos.,Qty,Entry price,Exit price,Entry time,Exit time,Entry name,Exit name,Profit,Commission\n"
            "1,NQ 12-26,Sim101,Momentum,Long,2,21000.00,21025.00,12/01/2026 09:35,12/01/2026 10:15,Buy,Target,\"$1,000.00\",$4.20\n"
            "2,NQ 12-26,Sim101,Momentum,Short,1,21050.00,21065.00,12/02/2026 09:40,12/02/2026 09:55,Sell,Stop,($300.00),$2.10\n"
        )
        trades, _ = self._load_text(nt_csv)
        self.assertEqual(len(trades), 2)
        self.assertEqual(trades[0].side, "long")
        self.assertAlmostEqual(trades[0].pnl, 1000.00)
        self.assertEqual(trades[1].side, "short")
        self.assertAlmostEqual(trades[1].pnl, -300.00)
        self.assertAlmostEqual(trades[1].commission, 2.10)

    def test_detect_csv_format(self):
        self.assertEqual(detect_csv_format(["Trade #", "Type", "Profit USD"]), "tradingview")
        self.assertEqual(detect_csv_format(["Instrument", "Market pos.", "Entry price"]), "ninjatrader")
        self.assertEqual(detect_csv_format(["Symbol", "FifoPnlRealized", "IBCommission"]), "ibkr_flex")
        self.assertEqual(detect_csv_format(["Time", "Position", "Symbol", "Volume", "Profit"]), "mt5")
        self.assertEqual(detect_csv_format(["symbol", "filled_at", "filled_avg_price"]), "alpaca")


class TestRiskAtEntry(unittest.TestCase):
    SAMPLES = Path(__file__).resolve().parent.parent / "samples"
    _load_text = TestBrokerParsers._load_text

    def _generic(self, column, values):
        import csv
        import io

        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["timestamp", "symbol", "side", "qty", "entry_price", "exit_price", "pnl", column])
        for value in values:
            w.writerow(["2026-12-01 10:00", "SPY", "long", 10, 100, 103, 30, value])
        return out.getvalue()

    def test_generic_csv_stop_column(self):
        trades, _ = self._load_text(self._generic("StOp", [95, 0, -1, "", 100]))
        self.assertAlmostEqual(trades[0].risk, 50.0)
        self.assertAlmostEqual(trades[0].stop_price, 95.0)
        self.assertIsInstance(trades[0].risk, float)
        for t in trades[1:]:
            self.assertIsNone(t.risk)

    def test_generic_csv_risk_usd_column(self):
        trades, _ = self._load_text(
            self._generic("RISK_USD", ["$125.50", 0, -20, "", "nan", "inf", "abc"])
        )
        self.assertAlmostEqual(trades[0].risk, 125.50)
        self.assertIsNone(trades[0].stop_price)
        for t in trades[1:]:
            self.assertIsNone(t.risk)

    def test_explicit_risk_preferred_over_stop_and_json_aliases(self):
        base = {"symbol": "SPY", "side": "short", "qty": 10, "entry_price": 100, "exit_price": 98, "pnl": 20}
        rows = [
            {**base, "Stop-Loss": 105, "Risk_USD": 80},
            {**base, "SL": 105, "Initial Risk": 70},
            {**base, "stop_loss": 105, "RISK": 60},
            {**base, "stop": 105, "risk_usd": 0},
            {**base, "stop": 105},
        ]
        trades, _ = self._load_text(json.dumps(rows), ".json")
        self.assertEqual([t.risk for t in trades], [80.0, 70.0, 60.0, 50.0, 50.0])
        self.assertEqual([t.stop_price for t in trades], [105.0] * 5)
        round_trip, _ = self._load_text(json.dumps([t.to_dict() for t in trades]), ".json")
        self.assertEqual([(t.risk, t.stop_price) for t in round_trip], [(t.risk, t.stop_price) for t in trades])

    def test_mt5_deals_with_stop_loss(self):
        trades, _ = load_trades(self.SAMPLES / "sample_mt5_deals_sl.csv")
        self.assertEqual(len(trades), 3)
        self.assertAlmostEqual(trades[0].risk, 200.0)
        self.assertAlmostEqual(trades[0].stop_price, 1.0800)  # entry stop, not later trailed stop
        self.assertAlmostEqual(trades[1].risk, 5.0)  # no contract size: distance * volume
        self.assertAlmostEqual(trades[1].stop_price, 2650.0)
        self.assertIsNone(trades[2].risk)
        self.assertIsNone(trades[2].stop_price)

    def test_mt5_closed_positions_with_stop_loss(self):
        data = (
            "Time\tPosition\tSymbol\tType\tVolume\tOpen Price\tClose Price\tS / L\tSwap\tProfit\trisk_usd\n"
            "2026.12.01 12:00\t1\tEURUSD\tbuy\t2\t1.1000\t1.1050\t1.0980\t0\t1000\t\n"
            "2026.12.01 13:00\t2\tEURUSD\tsell\t1\t1.1000\t1.0950\t1.1020\t0\t500\t200\n"
        )
        trades, _ = self._load_text(data, ".tsv")
        self.assertAlmostEqual(trades[0].risk, 0.004)
        self.assertAlmostEqual(trades[0].stop_price, 1.0980)
        self.assertAlmostEqual(trades[1].risk, 200.0)

    def test_no_stop_existing_samples_have_no_risk(self):
        trades, _ = self._load_text(
            "timestamp,symbol,side,qty,entry_price,exit_price,pnl\n"
            "2026-12-01,SPY,long,10,100,103,30\n"
        )
        self.assertIsNone(trades[0].risk)
        self.assertIsNone(trades[0].stop_price)
        for name in (
            "sample_tradingview.csv", "sample_ibkr_flex.csv", "sample_alpaca_orders.csv",
            "sample_mt5_deals.csv", "sample_ninjatrader_grid.csv",
        ):
            with self.subTest(name=name):
                parsed, _ = load_trades(self.SAMPLES / name)
                self.assertTrue(parsed)
                for t in parsed:
                    self.assertIsNone(t.risk)
                    self.assertIsNone(t.stop_price)

    def test_legacy_trade_construction_defaults(self):
        t = Trade("2026-12-01", "SPY", "long", 1, 100, 101, 1, 1, 100, 0, "", "")
        self.assertIsNone(t.risk)
        self.assertIsNone(t.stop_price)
        self.assertIsNone(t.to_dict()["risk"])

    def test_ninjatrader_risk(self):
        data = (
            "Instrument,Market pos.,Qty,Entry price,Exit price,Profit,Stop Loss,Point Value,initial_risk\n"
            "NQ,Long,2,21000,21010,400,20990,20,\n"
            "NQ,Short,1,21000,20990,200,20990,,150\n"
        )
        trades, _ = self._load_text(data)
        self.assertAlmostEqual(trades[0].risk, 400.0)
        self.assertAlmostEqual(trades[1].risk, 150.0)

    def test_replay_json_risk(self):
        base = {"symbol": "SPY", "entry_sgt": "10:00", "entry": 100, "exit": 103, "qty": 10, "pl": 30, "pct": 3}
        data = {
            "starting_cash": 100000,
            "trades": [
                {**base, "stop": 95},
                {**base, "SL": 96, "init_stop": 94},
                {**base, "stop": 95, "risk": 75},
                {**base, "risk": -5},
                base,
            ],
        }
        trades, _ = self._load_text(json.dumps(data), ".json")
        self.assertEqual([t.risk for t in trades], [50.0, 60.0, 75.0, None, None])

    def test_tradingview_optional_risk(self):
        data = (
            "Trade #,Type,Signal,Date/Time,Price USD,Contracts,Profit USD,Stop Loss,risk_usd\n"
            "1,Entry long,Buy,2026-12-01 10:00,100,10,,95,\n"
            "1,Exit long,Target,2026-12-01 11:00,103,10,30,,\n"
            "2,Entry short,Sell,2026-12-02 10:00,100,10,,,80\n"
            "2,Exit short,Target,2026-12-02 11:00,98,5,10,,\n"
        )
        trades, _ = self._load_text(data)
        self.assertEqual([t.risk for t in trades], [50.0, 40.0])
        self.assertEqual(trades[0].stop_price, 95.0)

    def test_ibkr_optional_risk(self):
        realized = (
            "Symbol,DateTime,Quantity,TradePrice,IBCommission,Buy/Sell,FifoPnlRealized,Open/CloseIndicator,stop_loss,risk_usd\n"
            "AAPL,2026-12-01 10:00,10,100,0,BUY,0,O,95,\n"
            "AAPL,2026-12-01 11:00,-4,103,0,SELL,12,C,,\n"
            "AAPL,2026-12-01 12:00,-6,103,0,SELL,18,C,,40\n"
            "MSFT,2026-12-02 10:00,-5,200,0,SELL,10,C,,\n"
        )
        trades, _ = self._load_text(realized)
        self.assertEqual([t.risk for t in trades], [20.0, 40.0, None])
        self.assertEqual(trades[0].stop_price, 95.0)
        fifo = (
            "Symbol,DateTime,Quantity,TradePrice,IBCommission,Buy/Sell,stop\n"
            "AAPL,2026-12-01 10:00,10,100,0,BUY,95\n"
            "AAPL,2026-12-01 11:00,-10,103,0,SELL,\n"
        )
        trades, _ = self._load_text(fifo)
        self.assertAlmostEqual(trades[0].risk, 50.0)

    def test_alpaca_partial_fills_prorate_entry_risk(self):
        def fill(side, qty, price, hour, **extra):
            return {
                "symbol": "SPY", "side": side, "filled_qty": qty,
                "filled_avg_price": price, "filled_at": f"2026-12-01T{hour}:00:00Z",
                "status": "filled", **extra,
            }

        rows = [
            fill("buy", 10, 100, 10, risk_usd=100, stop_loss=95),
            fill("sell", 4, 103, 11),
            fill("sell", 6, 103, 12),
            fill("buy", 5, 100, 13, type="stop", stop_price=99),
            fill("sell", 5, 103, 14),
        ]
        trades, _ = self._load_text(json.dumps(rows), ".json")
        self.assertEqual([t.risk for t in trades], [40.0, 60.0, None])
        self.assertEqual([t.stop_price for t in trades], [95.0, 95.0, None])

        alpaca_pnl = (
            "symbol,side,filled_at,entry_price,qty,pnl,SL\n"
            "SPY,buy,2026-12-01T10:00:00Z,100,10,30,97\n"
        )
        trades, _ = self._load_text(alpaca_pnl)
        self.assertAlmostEqual(trades[0].risk, 30.0)


if __name__ == "__main__":
    unittest.main()


class TestSampleFixtureFiles(unittest.TestCase):
    SAMPLES = Path(__file__).resolve().parent.parent / "samples"

    def test_all_broker_sample_fixtures_load_cleanly(self):
        expected = {
            "sample_tradingview.csv": 4,
            "sample_ibkr_flex.csv": 3,
            "sample_alpaca_orders.csv": 3,
            "sample_mt5_deals.csv": 3,
            "sample_ninjatrader_grid.csv": 3,
        }
        for fname, count in expected.items():
            trades, cash = load_trades(self.SAMPLES / fname)
            self.assertEqual(len(trades), count, msg=f"Unexpected trade count for {fname}")
            self.assertGreater(cash, 0)
            for t in trades:
                self.assertIn(t.side, ("long", "short"))
                self.assertGreater(t.qty, 0)
