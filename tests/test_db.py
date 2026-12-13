import sqlite3
from contextlib import closing
from datetime import datetime
from unittest.mock import patch
import pytest
import db


def rows():
    with closing(sqlite3.connect(db.DB_NAME)) as conn:
        return conn.execute(
            "SELECT id,currency,rate,fetched_at FROM rates ORDER BY id"
        ).fetchall()


def test_init_db_creates_table(temp_db):
    assert temp_db.exists()
    assert rows() == []


def test_save_rate_new_record():
    db.save_rate(840, "USD", 90)
    assert [r[:3] for r in rows()] == [(840, "USD", 90)]


def test_save_rate_update_existing():
    db.save_rate(840, "USD", 90)
    db.save_rate(840, "USD", 95)
    assert [r[:3] for r in rows()] == [(840, "USD", 95)]


def test_save_rate_date_format():
    db.save_rate(840, "USD", 90)
    stamp = rows()[0][3]
    parsed = datetime.fromisoformat(stamp)
    assert parsed.tzinfo and parsed.isoformat(timespec="seconds") == stamp


def test_save_rate_multiple_currencies():
    db.save_rate(840, "USD", 90)
    db.save_rate(978, "EUR", 100)
    assert [r[:3] for r in rows()] == [(840, "USD", 90), (978, "EUR", 100)]


@pytest.mark.parametrize("rate", [0.000001, 1e10, 0, -1, float("inf"), float("nan")])
def test_save_rate_edge_cases(rate):
    if 0 < rate < float("inf"):
        db.save_rate(392, "JPY", rate)
        assert rows()[0][2] == rate
    else:
        with pytest.raises(ValueError):
            db.save_rate(392, "JPY", rate)
        assert not rows()


def test_save_rate_database_connection_error():
    with patch(
        "db.sqlite3.connect", side_effect=sqlite3.OperationalError
    ), pytest.raises(sqlite3.OperationalError):
        db.save_rate(840, "USD", 90)


def test_save_rate_commit_error():
    conn = sqlite3.connect(db.DB_NAME)

    def authorize(action, operation, *args):
        if action == sqlite3.SQLITE_TRANSACTION and operation == "COMMIT":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    conn.set_authorizer(authorize)
    with closing(conn), patch("db.sqlite3.connect", return_value=conn), pytest.raises(
        sqlite3.DatabaseError, match="not authorized"
    ):
        db.save_rate(840, "USD", 90)
    assert rows() == []


@pytest.mark.parametrize("value", ["90", None, []])
def test_save_rate_parameter_types(value):
    with pytest.raises(TypeError):
        db.save_rate(840, "USD", value)
    assert not rows()


def test_save_rate_sql_injection_protection():
    code = "O'Reilly; --"
    db.save_rate(840, code, 90)
    assert rows()[0][:3] == (840, code, 90)


def test_get_saved_rate_success():
    db.save_rate(826, "GBP", 110.5)
    assert db.get_saved_rate("GBP") == 110.5


def test_get_saved_rate_default_currency():
    db.save_rate(840, "USD", 90)
    assert db.get_saved_rate() == 90


def test_get_saved_rate_nonexistent_currency():
    db.save_rate(840, "USD", 90)
    with pytest.raises(ValueError, match="ZZZ"):
        db.get_saved_rate("ZZZ")


def test_get_saved_rate_empty_database():
    with pytest.raises(ValueError, match="не найден"):
        db.get_saved_rate()


def test_get_saved_rate_multiple_currencies():
    rates = {"USD": 90, "EUR": 100, "GBP": 110}
    for i, (code, value) in enumerate(rates.items()):
        db.save_rate(i, code, value)
    assert {code: db.get_saved_rate(code) for code in rates} == rates


def test_get_saved_rate_case_sensitivity():
    db.save_rate(840, "USD", 90)
    with pytest.raises(ValueError, match="usd"):
        db.get_saved_rate("usd")


def test_get_saved_rate_sql_injection_protection():
    db.save_rate(840, "USD", 90)
    with pytest.raises(ValueError):
        db.get_saved_rate("USD' --")
    assert db.get_saved_rate() == 90


def test_get_saved_rate_database_connection_error():
    with patch(
        "db.sqlite3.connect", side_effect=sqlite3.OperationalError
    ), pytest.raises(sqlite3.OperationalError):
        db.get_saved_rate()
