import queue
import sqlite3
from unittest.mock import Mock, patch
import pytest
import db
from main import CurrencyConverterApp
from test_app import SAMPLE


@pytest.fixture
def app():
    obj = object.__new__(CurrencyConverterApp)
    for name in (
        "loan_var",
        "loan_time_var",
        "annual_interest_var",
        "target_var",
        "monthly_label",
        "loan_sum_label",
        "interest_label",
        "result_label",
        "log",
        "update_button",
        "load_currencies",
        "after",
    ):
        setattr(obj, name, Mock())
    obj.loan_var.get.return_value = "100000"
    obj.loan_time_var.get.return_value = "12"
    obj.annual_interest_var.get.return_value = "17"
    obj.target_var.get.return_value = "USD"
    obj.monthly_payment = 9000
    obj.results = queue.Queue()
    obj.updating = False
    return obj


def test_calculate_loan_success(app):
    app.calculate_loan()
    assert app.monthly_payment == pytest.approx(9120.48, abs=0.005)
    app.monthly_label.config.assert_called_with(text="Ежемесячный платёж: 9,120.48 RUB")


@pytest.mark.parametrize("value", ["-1", "0", "abc", "nan"])
def test_calculate_loan_invalid_loan_amount(app, value):
    app.loan_var.get.return_value = value
    app.calculate_loan()
    assert app.monthly_payment is None
    app.log.assert_called_once()


def test_convert_success(app):
    db.save_rate(840, "USD", 90)
    app.convert()
    app.result_label.config.assert_called_with(text="Ежемесячный платёж: 100.00 USD")


def test_convert_none_rate(app):
    with patch("main.get_saved_rate", return_value=None):
        app.convert()
    assert "Некорректный" in app.log.call_args.args[0]
    app.result_label.config.assert_called_with(text="")


def test_convert_exception(app):
    with patch("main.get_saved_rate", side_effect=sqlite3.OperationalError("locked")):
        app.convert()
    assert "Ошибка конвертации: locked" in app.log.call_args.args[0]


def update(app, data):
    with patch("main.fetch_rates", return_value=data), patch(
        "main.threading.Thread"
    ) as thread:
        thread.return_value.start.side_effect = lambda: thread.call_args.kwargs[
            "target"
        ]()
        app.update_db()
        app.after.assert_called_once_with(100, app.finish_update)
        app.finish_update()
    assert not app.updating
    app.update_button.config.assert_called_with(state="normal")


def test_update_db_success(app):
    update(app, SAMPLE)
    assert db.get_saved_rate("JPY") == 0.6
    assert db.get_saved_rate("USD") == 100
    app.load_currencies.assert_called_once()


def test_update_db_empty_rates(app):
    db.save_rate(840, "USD", 90)
    update(app, {"Valute": {}})
    assert db.get_saved_rate("USD") == 90
    assert "Нет курсов" in app.log.call_args.args[0]


def test_update_db_already_running(app):
    app.updating = True
    with patch("main.threading.Thread") as thread:
        app.update_db()
        thread.assert_not_called()
