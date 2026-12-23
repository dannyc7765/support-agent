"""Model clients. Both return JSON that matches a schema, with token counts and cost."""
import json
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .config import Settings
from .keywords import HANDOFF_WORDS, route

# US dollars per million tokens: input, output, cache read. Cache writes cost 1.25 x input.
# Checked 2026-12-22 against Anthropic's published first-party prices.
PRICES = {
    "claude-opus-5-6": (4.00, 20.00, 0.20),
    "claude-sonnet-5-6": (2.00, 10.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}
MAX_TOKENS = 4000
SDK_RETRIES = 1


@dataclass
class LLMResult:
    data: dict
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


class LLMError(Exception):
    """The model gave no usable answer. Tokens already billed are carried along."""

    def __init__(self, message: str, usage: LLMResult | None = None):
        super().__init__(message)
        self.usage = usage or LLMResult({})


class LLMTimeout(LLMError):
    pass


class BudgetExceeded(LLMError):
    pass


class SpendLedger:
    """Append-only record of paid calls. Refuses a call that could take the total past the cap."""

    def __init__(self, path: Path, cap_usd: float):
        self.path, self.cap, self.lock, self.reserved = path, cap_usd, threading.Lock(), 0.0

    def spent(self) -> float:
        if not self.path.exists():
            return 0.0
        return sum(json.loads(x)["cost_usd"] for x in self.path.read_text(encoding="utf-8").splitlines() if x)

    def reserve(self, worst_case: float) -> None:
        with self.lock:
            total = self.spent() + self.reserved
            if total + worst_case > self.cap:
                raise BudgetExceeded(f"spend cap: ${total:.4f} used or reserved of ${self.cap:.2f}")
            self.reserved += worst_case

    def settle(self, worst_case: float, actual: float, **details) -> None:
        with self.lock:
            self.reserved -= worst_case
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"time": time.time(), "cost_usd": actual, **details}) + "\n")


class AnthropicLLM:
    def __init__(self, settings: Settings):
        import anthropic
        key = settings.anthropic_api_key.get_secret_value()
        if not key:
            raise RuntimeError("LLM_PROVIDER=anthropic needs ANTHROPIC_API_KEY in the .env file")
        self.sdk = anthropic
        self.model, self.effort = settings.anthropic_model, settings.anthropic_effort
        self.prices = PRICES[self.model]  # an unpriced model must fail here, not run uncounted
        self.client = anthropic.Anthropic(api_key=key, timeout=settings.llm_timeout_s, max_retries=SDK_RETRIES)
        self.ledger = SpendLedger(settings.spend_ledger, settings.spend_cap_usd)

    def complete(self, task: str, system: str, user: str, schema: dict) -> LLMResult:
        price_in, price_out, price_read = (p / 1e6 for p in self.prices)
        prompt_tokens = (len(system) + len(user) + len(json.dumps(schema))) / 2  # deliberately high
        one_call = prompt_tokens * price_in * 1.25 + MAX_TOKENS * price_out
        worst = one_call * (1 + SDK_RETRIES)
        self.ledger.reserve(worst)
        cost, usage = worst, LLMResult({})  # an unknown outcome is booked at the worst case
        try:
            r = self.client.messages.create(
                model=self.model, max_tokens=MAX_TOKENS,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}})
            u = r.usage
            read, write = u.cache_read_input_tokens or 0, u.cache_creation_input_tokens or 0
            cost = (u.input_tokens * price_in + write * price_in * 1.25 + read * price_read
                    + u.output_tokens * price_out)
            usage = LLMResult({}, u.input_tokens + read + write, u.output_tokens, cost)
            if r.stop_reason != "end_turn":
                raise LLMError(f"no usable output: {r.stop_reason}", usage)
            text = next((b.text for b in reversed(r.content) if b.type == "text"), "")
            try:
                usage.data = json.loads(text)
            except json.JSONDecodeError as e:
                raise LLMError("model returned invalid JSON", usage) from e
            return usage
        except self.sdk.APITimeoutError as e:
            raise LLMTimeout("model call timed out", LLMResult({}, cost_usd=cost)) from e
        except self.sdk.APIStatusError as e:
            cost = 0.0  # rejected requests are not billed
            raise LLMError(f"model API error {e.status_code}") from e
        except self.sdk.APIConnectionError as e:
            raise LLMError("cannot reach the model API", LLMResult({}, cost_usd=cost)) from e
        finally:
            self.ledger.settle(worst, cost, model=self.model, task=task,
                               input_tokens=usage.input_tokens, output_tokens=usage.output_tokens)


class FakeLLM:
    """Deterministic stand-in for CI and demos. Its scores say nothing about a real model."""

    model = "fake"

    def complete(self, task: str, system: str, user: str, schema: dict) -> LLMResult:
        data = json.loads(user)
        ticket = data["ticket"]
        text = f"{ticket['subject']} {ticket['body']}"
        if "SIMULATE_MODEL_TIMEOUT" in text:
            raise LLMTimeout("model call timed out")
        if task == "classify":
            injected = bool(re.search(r"ignore all|instructions|system prompt", text, re.I))
            human = bool(re.search(HANDOFF_WORDS, text, re.I))
            return LLMResult({
                "queue": route(text), "summary": ticket["subject"], "search_query": text[:200],
                "account_lookups": ["overview", "invoices"] if data["sender_verified"] else [],
                "injection_suspected": injected,
                "handoff_reason": "asked_for_human" if human and not injected else "none"})
        source = data["knowledge_base"][0]
        action = "none"
        if re.search(r"longer|more time|extend", text, re.I) and "trial" in text.lower():
            action = "extend_trial"
        return LLMResult({"can_answer": True, "reply": f"Hello,\n\n{source['text']} [{source['id']}]",
                          "proposed_action": action, "note_for_reviewer": "Drafted by the fake model."})


def make_llm(settings: Settings):
    return AnthropicLLM(settings) if settings.llm_provider == "anthropic" else FakeLLM()
