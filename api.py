"""Получение и проверка курсов из API cbr-xml-daily.ru."""

import json
import math
from urllib.error import URLError
from urllib.request import urlopen

API_URL = "https://www.cbr-xml-daily.ru/daily_json.js"


def fetch_rates() -> dict:
    """Возвращает ответ API; Value указан за Nominal единиц валюты."""
    try:
        with urlopen(API_URL, timeout=15) as response:
            data = json.load(response)
    except (URLError, OSError) as error:
        raise RuntimeError(f"Не удалось получить курсы: {error}") from error
    except (ValueError, UnicodeError) as error:
        raise RuntimeError("API вернул некорректный JSON") from error

    try:
        currencies = data["Valute"]
        if not isinstance(currencies, dict) or not currencies:
            raise ValueError("пустой список валют")
        for code, item in currencies.items():
            value, nominal = float(item["Value"]), float(item["Nominal"])
            if (
                item["CharCode"] != code
                or len(code) != 3
                or not math.isfinite(value)
                or not math.isfinite(nominal)
                or value <= 0
                or nominal <= 0
                or not math.isfinite(value / nominal)
                or value / nominal <= 0
            ):
                raise ValueError("некорректный курс или номинал")
            int(item["NumCode"])
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        raise RuntimeError("Некорректная структура курсов в ответе API") from error
    return data
