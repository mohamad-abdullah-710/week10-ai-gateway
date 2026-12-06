# Week 10 — AI-Native Teams: Gateway, Routing & Cost

**Student:** Mohamad Abdullah (2409115735)
**Repo:** https://github.com/mohamad-abdullah-710/week10-ai-gateway
**Gateway:** LiteLLM 1.112.2 (pinned) · **Code:** [`gateway_app.py`](gateway_app.py),
[`measure.py`](measure.py) · **Raw data:** [`results/`](results/) · **AI help:** Claude Code (Claude Opus 5.5)

---

## 1. Routing + fallback config

| Task | Primary model | Fallback (tried once) | Answer cap | Timeout |
|---|---|---|---|---|
| **easy** — sentiment | `ollama/llama3.1:8b` (local, $0) | `gemini/gemini-3.5-flash-lite` | 5 tokens | 180 s (local) |
| **hard** — bug explanation | `gemini/gemini-3-flash-preview` | `gemini/gemini-3.5-flash-lite` | 600 tokens | 60 s |

Rules (all in one place, `call_model` in `gateway_app.py`):
- `route(task)` picks the model from `ROUTES = {"easy": EASY_MODEL, "hard": HARD_MODEL}`;
  an unknown task raises an error.
- Any error or timeout from the primary → **one** try on its fallback. A failing fallback
  is raised (no second fallback) and a model never falls back to itself, so it **cannot loop**.
- Every call returns the model that answered, latency, cost and whether it fell back.
- Cost = list price from LiteLLM's price table (`litellm.completion_cost`); local = $0.
- **Keys:** only from the `GEMINI_API_KEY` environment variable (set with `setx`). No key is
  in any file or commit — I checked every commit for the key value before pushing.
- Every model id and timeout can be overridden with an environment variable (used for tests).

**Fallback tests (forced):**

| Test | Result |
|---|---|
| Hard model with a wrong id (`gemini/no-such-model`) | fell back → correct answer in 2.5 s |
| Hard model timeout (`TIMEOUT_HARD_S=0.5`) | fell back → correct answer in 2.3 s |
| Local easy model missing (`ollama/no-such-model`) | fell back to hosted → "Negative" (correct) |
| Primary **and** fallback broken | one clear `NotFoundError`, no loop |

Plus **real** fallbacks during measurement: the free Gemini tier answered `RateLimitError` and
the gateway switched to the fallback automatically (3 times on the hard route).

**How the config changed while building it (and why):**
- The starter's 60 s timeout failed on the very first local call (cold start). Local
  timeout is now 180 s.
- `gemini-2.5-flash` (first choice) returned **404 "no longer available to new users"**;
  `gemini-3.5-flash` timed out in testing → `gemini-3-flash-preview` for the hard task.
- The local model was the first hard-task fallback, but this laptop runs it **on CPU only at
  ~0.85 tokens/s** (200 tokens took 236 s), so a bug explanation never finished. The hard
  fallback is now the small hosted model. Tradeoff: primary and fallback are both Google, so a
  full Google outage would take out the hard route; the easy route does fall back across
  providers (local → Google).

---

## 2. Results — 10 inputs per task (20 routed runs)

From [`results/summary.md`](results/summary.md):

| Route | Model(s) that answered | Runs | Failed | Fell back | Latency median (min–max) | Cost / request (mean) | Cost for 10 | Quality check |
|---|---|---|---|---|---|---|---|---|
| easy (routed) | ollama/llama3.1:8b | 10 | 0 | 0 | 14.8 s (12.1–27.2) | $0.000000 | $0.00000 | 9/10 |
| hard (routed) | gemini-3-flash-preview (7), gemini-3.5-flash-lite (3, fallback) | 10 | 0 | 3 | 2.8 s (1.4–3.6) | $0.001482 | $0.01482 | 10/10 |

Baseline — the same 10 easy inputs on the strong model ("always use the strong model"),
paced at 1 request / 13 s, uncapped, no fallback:

| Route | Model | Runs | Failed (rate limit) | Latency median | Cost / request (mean, successful) | Quality |
|---|---|---|---|---|---|---|
| easy on strong model | gemini-3-flash-preview | 10 | 3 | 1.1 s (0.9–2.0) | $0.000361 | 7/7 |

Per model (successful runs only, from [`results/analysis.md`](results/analysis.md)):

| Model on task | Latency median | Cost / request | Quality |
|---|---|---|---|
| easy on local llama3.1:8b | 14.8 s | $0 | 9/10 |
| easy on gemini-3.5-flash-lite | 0.5 s | $0.000009 | 9/9 |
| easy on gemini-3-flash-preview (strong) | 1.1 s | $0.000361 | 7/7 |
| hard on gemini-3-flash-preview (strong) | 2.9 s | $0.001761 | 7/7 |
| hard on gemini-3.5-flash-lite | 1.4 s | $0.000832 | 3/3 |

Quality checks are automatic: easy = exact label match; hard = the explanation must mention
the bug's key idea (keyword check — rough, not a human grade). The local model once answered
"Disappointing." instead of one of the three labels.

**Honesty notes:** costs are LiteLLM list prices; on the free tier I actually paid $0. Latency
includes network time from my laptop. 10 runs per route is a small sample. The first baseline
run was spoiled by rate limits (9 of 10 answered by the fallback, one empty answer because the
strong model's "thinking" used up the 5-token cap) — it is kept in
[`results/runs_first_attempt.csv`](results/runs_first_attempt.csv) and was re-run paced.

---

## 3. Recommended routing policy and projected savings

**Policy:**
1. **Easy (classification, short labels) → `gemini-3.5-flash-lite`**, fallback local Ollama.
   It was as accurate as the strong model (9/9), **40× cheaper** ($0.000009 vs $0.000361) and
   **30× faster than local** on this laptop (0.5 s vs 14.8 s). Use local Ollama as the primary
   only when data must not leave the machine, or on a server with a GPU.
2. **Hard (explanations, reasoning) → strong `gemini-3-flash-preview`**, fallback
   `gemini-3.5-flash-lite` (it answered all 3 rate-limited hard requests correctly).
3. Keep tight output caps for cheap tasks, but not on "thinking" models (a 5-token cap gave an
   empty answer).
4. For production: a paid tier (the free tier rate-limited even at 1 request / 13 s), and a
   fallback on a second provider for the hard route.

**Projected cost per 1000 requests vs. "always use the strong model":**

| Traffic mix | Always strong | Measured routing (easy→local) | Recommended (easy→flash-lite) |
|---|---|---|---|
| 50% easy / 50% hard | $1.061 | $0.880 (**−17%**) | $0.885 (**−17%**) |
| 90% easy / 10% hard | $0.501 | $0.176 (**−65%**) | $0.184 (**−63%**) |

The saving grows with the share of easy traffic, because routed easy requests become almost
free while hard requests cost the same either way. The recommended policy gives up ~$0.005 per
1000 requests compared with local, in exchange for ~30× lower latency on the easy task.

---

## 4. What I learned

Sending all AI calls through one gateway makes the app easier to maintain and control: if a
model stops working, the team can change it in one place instead of updating the whole app,
and it is easier to track costs, add fallbacks and manage all AI requests consistently. This
project also taught me that AI providers are not always reliable, because they can limit
requests or retire models without warning (both happened to me here). A team should prepare
by having fallback models, testing them regularly, and avoiding dependence on only one
provider. When choosing a model, a team should consider cost, speed and answer quality
together instead of choosing only the cheapest one: use the cheapest model that gives good
enough results for simple tasks, and stronger models for tasks that need more accuracy, which
gives a good balance between performance and cost.
