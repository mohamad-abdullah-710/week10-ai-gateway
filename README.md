# LLM Gateway & Routing (Week 10)

Two LLM tasks of different difficulty — **easy:** sentiment (one word), **hard:** explain a
bug — both sent through one gateway function (`call_model`) using **LiteLLM**. The gateway
routes each task to a suitable model, falls back once if that model fails, and logs latency
and cost for every request. Results and the routing policy are in [`writeup.md`](writeup.md).

| Task | Primary model | Fallback (tried once) |
|---|---|---|
| easy | `ollama/llama3.1:8b` (local, $0) | `gemini/gemini-3.5-flash-lite` |
| hard | `gemini/gemini-3-flash-preview` | `gemini/gemini-3.5-flash-lite` |

## Prerequisites
- **Python 3.10+** (tested with 3.12)
- **[Ollama](https://ollama.com)** running locally, with the model pulled:
  ```bash
  ollama pull llama3.1:8b
  ```
- A **Gemini API key** — free, no card: https://aistudio.google.com/apikey

## Install
```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt   # litellm==1.112.2 (pinned)
```

## API key (environment variable only — never in a file)
Windows PowerShell (then open a **new** terminal so it is picked up):
```bash
setx GEMINI_API_KEY "your-key-here"
```
macOS/Linux: `export GEMINI_API_KEY="your-key-here"`.
LiteLLM reads `GEMINI_API_KEY` automatically. `.env` files are git-ignored; nothing in this
repo contains a key.

## Run
```bash
python gateway_app.py   # one easy + one hard request, prints model / latency / cost
python measure.py       # 10 easy + 10 hard routed runs + strong-model baseline -> results/
python measure.py baseline   # redo only the strong-model baseline, paced for the free tier
```
Each request prints a line like
`[hard] model=gemini/gemini-3-flash-preview latency=2.88s cost=$0.001808`;
when a fallback happens you also see `! <model> failed (...) -> falling back to <model>`.

## Settings (environment variables, all optional)
| Variable | Default | Use |
|---|---|---|
| `EASY_MODEL` / `HARD_MODEL` | see table above | change the routed models |
| `FALLBACK_MODEL` / `EASY_FALLBACK_MODEL` | `gemini/gemini-3.5-flash-lite` | change the fallbacks |
| `TIMEOUT_LOCAL_S` / `TIMEOUT_HOSTED_S` | `180` / `60` | per-request timeouts (local models are slow on CPU) |
| `TIMEOUT_HARD_S` | `60` | timeout for the hard primary only (e.g. `0.5` to test the fallback) |

Try the fallback (PowerShell):
```bash
$env:HARD_MODEL="gemini/no-such-model"; python gateway_app.py
```

## Notes
- The free Gemini tier rate-limits `gemini-3-flash-preview` after a few quick requests;
  the gateway then falls back automatically. `measure.py baseline` paces its calls.
- Model ids change: `gemini-2.5-flash` returned "no longer available to new users" in
  December 2026. If a default model disappears, override it with the variables above.
- Cost = provider list price from LiteLLM's price table (local = $0); on the free tier the
  actual spend is $0.

## Files
- `gateway_app.py` — the gateway: routing, fallback, timeouts, cost logging
- `measure.py` — measurement runs and summary tables
- `results/` — every request (`runs.csv`), the first rate-limited run, summary and analysis
- `writeup.md` — config, results, recommended policy, what I learned
