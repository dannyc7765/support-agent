"""Cost accounting and the spend cap, with the network call replaced."""
import json
from types import SimpleNamespace as NS

import anthropic
import httpx2
import pytest
from app.config import Settings
from app.llm import PRICES, AnthropicLLM, BudgetExceeded, LLMError, LLMTimeout, SpendLedger


@pytest.fixture
def llm(tmp_path):
    return AnthropicLLM(Settings(_env_file=None, llm_provider="anthropic", anthropic_api_key="test-not-a-key",
                                 anthropic_model="claude-opus-5-6", spend_ledger=tmp_path / "ledger.jsonl"))


def respond(llm, monkeypatch, stop="end_turn", text='{"a": 1}', error=None):
    def create(**kw):
        if error:
            raise error
        return NS(stop_reason=stop, content=[NS(type="thinking"), NS(type="text", text=text)],
                  usage=NS(input_tokens=1000, output_tokens=200, cache_read_input_tokens=500,
                           cache_creation_input_tokens=0))
    monkeypatch.setattr(llm.client.messages, "create", create)


def test_cost_is_computed_and_recorded(llm, monkeypatch):
    respond(llm, monkeypatch)
    r = llm.complete("draft", "s", "u", {})
    p_in, p_out, p_read = PRICES["claude-opus-5-6"]
    assert r.data == {"a": 1}
    assert r.cost_usd == pytest.approx((1000 * p_in + 200 * p_out + 500 * p_read) / 1e6)
    assert llm.ledger.spent() == pytest.approx(r.cost_usd) and llm.ledger.reserved == pytest.approx(0)


@pytest.mark.parametrize("stop,text", [("refusal", ""), ("max_tokens", '{"a'), ("schema_enforcement_failed", "{}"),
                                       ("end_turn", "not json")])
def test_unusable_answer_is_an_error_but_still_paid(llm, monkeypatch, stop, text):
    respond(llm, monkeypatch, stop, text)
    with pytest.raises(LLMError) as e:
        llm.complete("draft", "s", "u", {})
    assert e.value.usage.cost_usd > 0 and llm.ledger.spent() == pytest.approx(e.value.usage.cost_usd)


def test_timeout_is_booked_at_the_worst_case(llm, monkeypatch):
    respond(llm, monkeypatch, error=anthropic.APITimeoutError(httpx2.Request("POST", "http://x")))
    with pytest.raises(LLMTimeout):
        llm.complete("draft", "s", "u", {})
    assert llm.ledger.spent() > 0.1


def test_spend_cap_stops_the_call_before_it_is_made(llm, monkeypatch):
    llm.ledger.path.write_text(json.dumps({"cost_usd": 2.45}) + "\n")
    respond(llm, monkeypatch, error=AssertionError("must not be called"))
    with pytest.raises(BudgetExceeded):
        llm.complete("draft", "s", "u", {})
    assert llm.ledger.spent() == 2.45


def test_reservations_count_toward_the_cap(tmp_path):
    ledger = SpendLedger(tmp_path / "x.jsonl", 1.0)
    ledger.reserve(0.6)
    with pytest.raises(BudgetExceeded):
        ledger.reserve(0.6)


def test_missing_key_and_unpriced_model_are_refused(tmp_path):
    with pytest.raises(RuntimeError, match=".env"):
        AnthropicLLM(Settings(_env_file=None, anthropic_api_key=""))
    with pytest.raises(KeyError):
        AnthropicLLM(Settings(_env_file=None, anthropic_api_key="x", anthropic_model="unknown"))


def test_settings_cannot_raise_the_hard_stop():
    assert Settings(_env_file=None).spend_cap_usd == 2.50
    with pytest.raises(ValueError):
        Settings(_env_file=None, spend_cap_usd=2.51)
