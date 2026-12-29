"""Check opt-in gateway probes without credentials or network access."""
import sys
from unittest.mock import MagicMock

import pytest

from config import providers_by_name
from probe import measure_inference


def test_gateways_require_explicit_selection():
    gateways = {"cheaper-inference", "freeai"}
    for names in (None, [], ["openrouter"]):
        assert not gateways.intersection(p.name for p in providers_by_name(names))
    selected = providers_by_name(["FREEAI", "openrouter", "cheaper-inference"])
    assert {p.name for p in selected} == gateways | {"openrouter"}


@pytest.mark.parametrize(("name", "host", "prefix", "model", "key_env"), [
    ("cheaper-inference", "api.cheaperinference.com", "/v1",
     "deepseek-v4.1-flash-1214", "CHEAPER_INFERENCE_API_KEY"),
    ("freeai", "www.freeai.com", "/api/v1", "auto/chat:free", "FREEAI_API_KEY"),
])
def test_gateway_probe(monkeypatch, name, host, prefix, model, key_env):
    provider, = providers_by_name([name])
    assert (provider.host, provider.models_path) == (host, prefix + "/models")
    httpx = MagicMock()
    monkeypatch.setitem(sys.modules, "httpx", httpx)
    for var in ("CHEAPER_INFERENCE_API_KEY", "FREEAI_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.setenv(var, "unrelated")
    monkeypatch.delenv(key_env)
    assert measure_inference(provider) is None
    httpx.Client.assert_not_called()

    monkeypatch.setenv(key_env, "fixture")
    stream = httpx.Client.return_value.__enter__.return_value.stream
    response = stream.return_value.__enter__.return_value
    response.status_code = 200
    response.iter_bytes.return_value = [b'data: {"choices":[]}']
    result = measure_inference(provider)
    assert (result.provider, result.model, result.status) == (name, model, "ok")
    stream.assert_called_once()
    assert stream.call_args.args == ("POST", f"https://{host}{prefix}/chat/completions")
    assert stream.call_args.kwargs["headers"]["Authorization"] == "Bearer fixture"
    payload = stream.call_args.kwargs["json"]
    assert payload["model"] == model
    assert payload["stream"] is True
    assert payload["max_tokens"] == 1
