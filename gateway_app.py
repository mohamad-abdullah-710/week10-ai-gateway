"""AI-Native Teams — LLM gateway with task-aware routing and fallback (Week 10).

Two LLM tasks of different difficulty, both routed through ONE gateway function
(`call_model`) so models can be swapped, logged and costed in one place.

Uses LiteLLM (https://docs.litellm.ai) as an OpenAI-compatible gateway across providers:
- easy task (sentiment)       -> local Ollama llama3.1:8b       ($0)
- hard task (bug explanation) -> Google Gemini 3 Flash (preview) (hosted)
- fallbacks: each primary has ONE fallback on a different provider, tried at most once.

Setup:
    pip install -r requirements.txt
    ollama pull llama3.1:8b                     # and keep Ollama running
    setx GEMINI_API_KEY "..."                   # PowerShell; then open a NEW terminal
Run:
    python gateway_app.py

Keys are read from environment variables only — never put them in this file.
Every model id and timeout can be overridden with an environment variable of the same
name (e.g. HARD_MODEL), which is also how the fallback is tested.
"""

import os
import time
from dataclasses import dataclass

import litellm

litellm.suppress_debug_info = True  # keep the gateway's own output readable


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


# --- Routing configuration ------------------------------------------------------------
# (gemini-2.5-flash was the first choice, but Google answered 404 "no longer available to
#  new users"; gemini-3.5-flash timed out in testing. These ids were checked on 2026-12-07.)
EASY_MODEL = _env("EASY_MODEL", "ollama/llama3.1:8b")  # small, local, $0
HARD_MODEL = _env("HARD_MODEL", "gemini/gemini-3-flash-preview")  # stronger, hosted
# Fallback for the hard task. First choice was the local llama3.1:8b, but on this CPU-only
# laptop it writes ~0.85 tokens/s (measured: 200 tokens took 236 s), so a bug explanation
# never finished within the timeout. A small hosted model is the realistic fallback here.
FALLBACK_MODEL = _env("FALLBACK_MODEL", "gemini/gemini-3.5-flash-lite")
EASY_FALLBACK_MODEL = _env("EASY_FALLBACK_MODEL", "gemini/gemini-3.5-flash-lite")

ROUTES = {"easy": EASY_MODEL, "hard": HARD_MODEL}

# Cap the answer length per task: the easy task needs one word, and long answers are slow
# (local) and cost more (hosted).
MAX_TOKENS = {"easy": 5, "hard": 600}

# One fallback per primary, tried at most once; a model never falls back to itself
# (see call_model). Tradeoff: the hard route's fallback is also Google, so a full Google
# outage would take out both; the easy route falls back across providers (local -> Google).
FALLBACKS = {EASY_MODEL: EASY_FALLBACK_MODEL, HARD_MODEL: FALLBACK_MODEL}

# Local models on this laptop run on CPU only and can take >60 s on a cold start
# (measured: the starter's fixed 60 s timeout failed on the very first call).
TIMEOUT_LOCAL_S = float(_env("TIMEOUT_LOCAL_S", "180"))
TIMEOUT_HOSTED_S = float(_env("TIMEOUT_HOSTED_S", "60"))
# The hard route's primary gets its own limit, so it can time out while its fallback
# still has the normal limit (also used to test the timeout fallback).
TIMEOUT_HARD_S = float(_env("TIMEOUT_HARD_S", str(TIMEOUT_HOSTED_S)))


def timeout_for(model: str) -> float:
    if model == HARD_MODEL:
        return TIMEOUT_HARD_S
    return TIMEOUT_LOCAL_S if model.startswith("ollama/") else TIMEOUT_HOSTED_S


@dataclass
class CallResult:
    text: str
    model: str  # the model that actually answered
    latency_s: float  # total wall time, including a failed first attempt
    cost_usd: float  # provider list price for this request (local = $0)
    fell_back: bool = False
    primary_error: str | None = None  # why the primary failed, if it did


def _complete(model: str, prompt: str, max_tokens: int | None) -> tuple[str, float]:
    """One raw call through LiteLLM. Returns (text, cost in USD)."""
    resp = litellm.completion(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        timeout=timeout_for(model),
        max_tokens=max_tokens,
    )
    text = (resp["choices"][0]["message"]["content"] or "").strip()
    if model.startswith("ollama/"):
        cost = 0.0  # runs on our own machine
    else:
        try:
            cost = float(litellm.completion_cost(completion_response=resp))
        except Exception:  # noqa: BLE001
            # LiteLLM raises a plain Exception when it has no price for a model:
            # report $0 rather than crash the request.
            cost = 0.0
    return text, cost


def call_model(model: str, prompt: str, max_tokens: int | None = None) -> CallResult:
    """Single choke point for all model calls — route, log, and fall back here.

    If the primary model errors or times out, try its fallback ONCE. The fallback's own
    failure is raised (no second fallback), and a model never falls back to itself,
    so there is no way to loop.
    """
    started = time.perf_counter()
    try:
        text, cost = _complete(model, prompt, max_tokens)
        return CallResult(text, model, time.perf_counter() - started, cost)
    except Exception as exc:
        # Any provider error or timeout triggers the fallback.
        fallback = FALLBACKS.get(model)
        if fallback is None or fallback == model:
            raise
        reason = f"{type(exc).__name__}: {str(exc).splitlines()[0][:160]}"
        print(f"  ! {model} failed ({reason}) -> falling back to {fallback}")
        # no try here: a failing fallback is raised, so there is never a second fallback
        text, cost = _complete(fallback, prompt, max_tokens)
        return CallResult(
            text,
            fallback,
            time.perf_counter() - started,
            cost,
            fell_back=True,
            primary_error=reason,
        )


def route(task: str, prompt: str) -> CallResult:
    """Pick the model for the task: EASY_MODEL for 'easy', HARD_MODEL for 'hard'."""
    if task not in ROUTES:
        raise ValueError(f"unknown task {task!r}; expected one of {sorted(ROUTES)}")
    result = call_model(ROUTES[task], prompt, MAX_TOKENS[task])
    note = " (fallback)" if result.fell_back else ""
    print(
        f"[{task}] model={result.model}{note} latency={result.latency_s:.2f}s "
        f"cost=${result.cost_usd:.6f}"
    )
    return result


# --- The two tasks -----------------------------------------------------------------
def classify_sentiment(review: str) -> str:  # EASY
    return route(
        "easy", f"Reply with one word (positive/negative/neutral): {review}"
    ).text


def explain_bug(code: str) -> str:  # HARD
    return route(
        "hard", f"Explain the bug in this code and suggest a fix:\n{code}"
    ).text


if __name__ == "__main__":
    print(classify_sentiment("This product totally changed my morning routine!"))
    print(explain_bug("def avg(xs): return sum(xs) / len(xs)  # crashes on []"))
