"""Хранение курсов: rate — стоимость одной единицы валюты в рублях."""

import math
import sqlite3
from datetime import datetime
from pathlib import Path

DB_NAME = str(Path(__file__).with_name("rates.db"))


def init_db():
    with sqlite3.connect(DB_NAME) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS rates (
                id INTEGER PRIMARY KEY,
                currency TEXT NOT NULL UNIQUE,
                rate REAL NOT NULL CHECK (rate > 0),
                fetched_at TEXT NOT NULL
            )
        """)


def save_rate(id: int, target_currency: str, rate: float):
    if not math.isfinite(rate) or rate <= 0:
        raise ValueError("Курс должен быть положительным конечным числом")
    date_str = datetime.now().astimezone().isoformat(timespec="seconds")
    with sqlite3.connect(DB_NAME) as connection:
        connection.execute(
            """
            INSERT INTO rates (id, currency, rate, fetched_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                currency = excluded.currency,
                rate = excluded.rate,
                fetched_at = excluded.fetched_at
        """,
            (id, target_currency, rate, date_str),
        )


def get_saved_rate(target_currency: str = "USD") -> float:
    with sqlite3.connect(DB_NAME) as connection:
        row = connection.execute(
            "SELECT rate FROM rates WHERE currency = ?", (target_currency,)
        ).fetchone()
    if row is None:
        raise ValueError(f"Курс {target_currency} не найден. Обновите курсы.")
    return float(row[0])


def get_saved_currencies() -> list[str]:
    with sqlite3.connect(DB_NAME) as connection:
        rows = connection.execute(
            "SELECT currency FROM rates ORDER BY currency"
        ).fetchall()
    return [row[0] for row in rows]
