import io
import json
import math
import sqlite3
import tempfile
import time
import tkinter
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import URLError

import api
import db
from main import CurrencyConverterApp, loan_payment

SAMPLE = {
    "Date": "2026-11-17",
    "Valute": {
        "USD": {"NumCode": "840", "CharCode": "USD", "Value": 100, "Nominal": 1},
        "JPY": {"NumCode": "392", "CharCode": "JPY", "Value": 60, "Nominal": 100},
    },
}


class DatabaseFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        patcher = patch.object(db, "DB_NAME", str(Path(self.temp.name) / "rates.db"))
        patcher.start()
        self.addCleanup(patcher.stop)
        db.init_db()


class DatabaseTests(DatabaseFixture):
    def test_save_read_update_without_duplicates(self):
        db.save_rate(840, "USD", 100)
        self.assertEqual(db.get_saved_rate("USD"), 100)
        db.save_rate(840, "USD", 95)
        self.assertEqual(db.get_saved_rate("USD"), 95)
        with sqlite3.connect(db.DB_NAME) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM rates").fetchone()[0], 1
            )
            self.assertTrue(
                connection.execute("SELECT fetched_at FROM rates").fetchone()[0]
            )

    def test_missing_rate_and_parameterized_query(self):
        db.save_rate(840, "USD", 100)
        with self.assertRaises(ValueError):
            db.get_saved_rate("' OR 1=1 --")
        self.assertEqual(db.get_saved_currencies(), ["USD"])

    def test_reject_bad_rates(self):
        for value in (0, -1, math.nan, math.inf):
            with self.subTest(value=value), self.assertRaises(ValueError):
                db.save_rate(840, "USD", value)


class ApiTests(unittest.TestCase):
    def test_valid_json(self):
        with patch.object(
            api, "urlopen", return_value=io.BytesIO(json.dumps(SAMPLE).encode())
        ) as request:
            self.assertEqual(api.fetch_rates(), SAMPLE)
            request.assert_called_once_with(api.API_URL, timeout=15)

    def test_network_error(self):
        with patch.object(api, "urlopen", side_effect=URLError("offline")):
            with self.assertRaises(RuntimeError):
                api.fetch_rates()

    def test_bad_json_and_structure(self):
        for raw in (
            b"<html>Error</html>",
            b"{}",
            b'{"Valute": {}}',
            b'{"Valute":{"JPY":{"Value":60,"Nominal":0,"CharCode":"JPY","NumCode":"392"}}}',
        ):
            with self.subTest(raw=raw), patch.object(
                api, "urlopen", return_value=io.BytesIO(raw)
            ):
                with self.assertRaises(RuntimeError):
                    api.fetch_rates()


class LoanTests(unittest.TestCase):
    def test_reference_payment_and_amortization(self):
        payment = loan_payment(100000, 12, 17)
        self.assertAlmostEqual(payment, 9120.48, places=2)
        balance = 100000
        for _ in range(12):
            balance = balance * (1 + 17 / 1200) - payment
        self.assertAlmostEqual(balance, 0, places=6)

    def test_one_month(self):
        self.assertAlmostEqual(loan_payment(10000, 1, 12), 10100)

    def test_small_rate(self):
        self.assertAlmostEqual(loan_payment(12000, 12, 1e-10), 1000, places=7)

    def test_bad_inputs(self):
        for values in (
            (0, 12, 17),
            (100, 0, 17),
            (100, 1.5, 17),
            (100, 12, 0),
            (-100, 12, 17),
            (math.nan, 12, 17),
            (100, math.inf, 17),
            (100, 12, math.nan),
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                loan_payment(*values)


class InterfaceTests(DatabaseFixture):
    def setUp(self):
        super().setUp()
        try:
            self.app = CurrencyConverterApp()
        except tkinter.TclError as error:
            self.skipTest(f"Нет графической среды: {error}")
        self.app.withdraw()
        self.addCleanup(self.app.destroy)

    def test_calculate_convert_and_invalidate(self):
        db.save_rate(392, "JPY", 0.6)
        self.app.load_currencies()
        self.app.calculate_loan()
        self.app.target_var.set("JPY")
        self.app.convert()
        self.assertIn("15,200.79 JPY", self.app.result_label.cget("text"))
        self.app.loan_var.set("200000")
        self.assertIsNone(self.app.monthly_payment)
        self.assertEqual(self.app.result_label.cget("text"), "")

    def test_invalid_input_and_no_payment(self):
        self.app.convert()
        self.assertIn("Сначала рассчитайте", self.app.log_text.get("1.0", "end"))
        for text in ("abc", "nan", "inf", "-1", "0"):
            self.app.loan_var.set(text)
            self.app.calculate_loan()
            self.assertIsNone(self.app.monthly_payment)
        self.app.loan_var.set("100000,50")
        self.app.loan_time_var.set("1.5")
        self.app.calculate_loan()
        self.assertIsNone(self.app.monthly_payment)
        self.app.loan_time_var.set("12")
        self.app.calculate_loan()
        self.assertIsNotNone(self.app.monthly_payment)

    def wait_for_update(self):
        deadline = time.monotonic() + 5
        while self.app.updating and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.01)
        self.assertFalse(self.app.updating)

    def test_update_nominal_and_offline_fallback(self):
        with patch("main.fetch_rates", return_value=SAMPLE):
            self.app.update_db()
            self.wait_for_update()
        self.assertAlmostEqual(db.get_saved_rate("JPY"), 0.6)
        self.assertEqual(set(self.app.target_entry.cget("values")), {"USD", "JPY"})
        with patch("main.fetch_rates", side_effect=RuntimeError("offline")):
            self.app.update_db()
            self.wait_for_update()
        self.assertEqual(db.get_saved_rate("USD"), 100)
        self.assertIn("offline", self.app.log_text.get("1.0", "end"))
        self.assertEqual(str(self.app.update_button.cget("state")), "normal")


class ControllerTests(DatabaseFixture):
    """Проверяют действия приложения даже на машине без графической среды."""

    def test_calculation_conversion_and_input_errors(self):
        from unittest.mock import Mock

        app = SimpleNamespace(
            loan_var=SimpleNamespace(get=lambda: "100000"),
            loan_time_var=SimpleNamespace(get=lambda: "12"),
            annual_interest_var=SimpleNamespace(get=lambda: "17"),
            target_var=SimpleNamespace(get=lambda: "JPY"),
            monthly_label=Mock(),
            loan_sum_label=Mock(),
            interest_label=Mock(),
            result_label=Mock(),
            log=Mock(),
            monthly_payment=None,
        )
        app.clear_calculation = lambda: CurrencyConverterApp.clear_calculation(app)
        app.is_loan_invalid = lambda v, m: CurrencyConverterApp.is_loan_invalid(
            app, v, m
        )
        CurrencyConverterApp.calculate_loan(app)
        self.assertAlmostEqual(app.monthly_payment, 9120.48, places=2)
        db.save_rate(392, "JPY", 0.6)
        CurrencyConverterApp.convert(app)
        app.result_label.config.assert_called_with(
            text="Ежемесячный платёж: 15,200.79 JPY"
        )
        for value in ("abc", "nan", "inf", "-10", "0"):
            app.loan_var.get = lambda: value
            CurrencyConverterApp.calculate_loan(app)
            self.assertIsNone(app.monthly_payment)
        app.loan_var.get = lambda: "100000,50"
        CurrencyConverterApp.calculate_loan(app)
        self.assertIsNotNone(app.monthly_payment)

    def test_api_to_database_nominal_and_error(self):
        from unittest.mock import Mock
        import queue

        app = SimpleNamespace(
            results=queue.Queue(),
            load_currencies=Mock(),
            result_label=Mock(),
            log=Mock(),
            update_button=Mock(),
            updating=True,
        )
        app.results.put((SAMPLE, None))
        CurrencyConverterApp.finish_update(app)
        self.assertEqual(db.get_saved_rate("JPY"), 0.6)
        self.assertFalse(app.updating)
        app.results.put((None, "offline"))
        CurrencyConverterApp.finish_update(app)
        self.assertEqual(db.get_saved_rate("USD"), 100)
        self.assertIn("offline", app.log.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
