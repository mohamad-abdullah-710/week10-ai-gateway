# Analysis (from results/runs.csv and results/runs_first_attempt.csv)

Cost = provider list price per request from LiteLLM 1.112.2's built-in price table
(local Ollama = $0). Requests were actually free on the Gemini free tier.
Only successful runs on each model are used below.

| Model on task | Successful runs | Latency median | Cost / request (mean) | Quality |
|---|---|---|---|---|
| easy on local llama3.1:8b (routed) | 10 | 14.8 s | $0.0000000 | 9/10 |
| easy on strong 3-flash (baseline, paced) | 7 | 1.1 s | $0.0003606 | 7/7 |
| easy on 3.5-flash-lite (served as fallback in 1st run) | 9 | 0.5 s | $0.0000090 | 9/9 |
| hard on strong 3-flash (routed, primary) | 7 | 2.9 s | $0.0017606 | 7/7 |
| hard on 3.5-flash-lite (routed, fallback) | 3 | 1.4 s | $0.0008323 | 3/3 |

Projected cost per 1000 requests vs. "always use the strong model":

| Traffic mix | Always strong | easy→local, hard→strong | easy→3.5-flash-lite, hard→strong |
|---|---|---|---|
| 50% easy | $1.061 | $0.880 (−17%) | $0.885 (−17%) |
| 90% easy | $0.501 | $0.176 (−65%) | $0.184 (−63%) |

Rate limits seen on the free tier (evidence of real fallbacks):
- 1st run, back-to-back requests: the strong model returned `RateLimitError` 3 times on the
  hard route (gateway fell back to 3.5-flash-lite each time) and 9 times on the baseline.
- Paced baseline (1 request / 13 s): still 3 `RateLimitError`s out of 10.

Quality notes:
- Easy checks = exact label match. Local llama once answered "Disappointing." instead of
  one of the three labels (format failure, counted wrong).
- Hard checks = keyword check (the explanation must mention the bug's key idea); it is a
  rough check, not a human grade.
- With the easy task's 5-token cap, the strong (thinking) model once returned an empty
  answer in the first run; the paced baseline ran uncapped.
