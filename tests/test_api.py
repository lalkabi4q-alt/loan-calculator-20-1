import io
import json
import ssl
from urllib.error import HTTPError, URLError
from unittest.mock import patch
import pytest
import api
from test_app import SAMPLE


def fetch(data):
    with patch(
        "api.urlopen", return_value=io.BytesIO(json.dumps(data).encode())
    ) as request:
        result = api.fetch_rates()
        request.assert_called_once_with(api.API_URL, timeout=15)
        return result


def test_fetch_rates_success():
    data = dict(SAMPLE, success=True)
    assert fetch(data) == data


def test_fetch_rates_success_without_success_field():
    assert "success" not in SAMPLE and fetch(SAMPLE) == SAMPLE


def check_error(error):
    with patch("api.urlopen", side_effect=error), pytest.raises(
        RuntimeError, match="Не удалось получить"
    ) as exc:
        api.fetch_rates()
    assert exc.value.__cause__ is error


def test_fetch_rates_http_error():
    check_error(HTTPError(api.API_URL, 503, "unavailable", {}, None))


def test_fetch_rates_connection_error():
    check_error(URLError("offline"))


def test_fetch_rates_timeout_error():
    check_error(TimeoutError())


def test_fetch_rates_empty_valute():
    with pytest.raises(RuntimeError, match="структура"):
        fetch({"Valute": {}})


def test_fetch_rates_malformed_json():
    with patch("api.urlopen", return_value=io.BytesIO(b"{")), pytest.raises(
        RuntimeError, match="JSON"
    ):
        api.fetch_rates()


def test_fetch_rates_ssl_error():
    check_error(ssl.SSLError("TLS"))
