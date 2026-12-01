"""La descarga reintenta cuando la API responde con un JSON cortado (pasó con Open-Meteo)."""
import pytest
import requests

import ingest


def _response(body, status=200):
    r = requests.Response()
    r.status_code = status
    r._content = body.encode()
    return r


def _fake_get(monkeypatch, bodies):
    calls = []

    def get(url, params=None, timeout=None):
        calls.append(url)
        return _response(bodies[min(len(calls), len(bodies)) - 1])

    monkeypatch.setattr(ingest.requests, "get", get)
    monkeypatch.setattr(ingest.time, "sleep", lambda s: None)
    return calls


def test_json_cortado_se_reintenta(monkeypatch):
    calls = _fake_get(monkeypatch, ['{"daily": {"time": [1, 2', '{"daily": {}}'])
    assert ingest._get("http://x", as_json=True) == {"daily": {}}
    assert len(calls) == 2


def test_json_siempre_danado_falla_tras_los_reintentos(monkeypatch):
    calls = _fake_get(monkeypatch, ['{"daily": '])
    with pytest.raises(requests.RequestException):
        ingest._get("http://x", retries=3, as_json=True)
    assert len(calls) == 3
