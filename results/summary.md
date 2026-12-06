# Measurement summary

Models: easy=ollama/llama3.1:8b, hard=gemini/gemini-3-flash-preview, fallbacks={'ollama/llama3.1:8b': 'gemini/gemini-3.5-flash-lite', 'gemini/gemini-3-flash-preview': 'gemini/gemini-3.5-flash-lite'}

| Route | Model(s) that answered | Runs | Failed | Fell back | Latency median (min–max) | Cost / request (mean) | Cost for 10 | Quality check |
|---|---|---|---|---|---|---|---|---|
| easy (routed) | ollama/llama3.1:8b | 10 | 0 | 0 | 14.8 s (12.1–27.2) | $0.000000 | $0.00000 | 9/10 |
| hard (routed) | gemini/gemini-3-flash-preview, gemini/gemini-3.5-flash-lite | 10 | 0 | 3 | 2.8 s (1.4–3.6) | $0.001482 | $0.01482 | 10/10 |
| easy on strong model (baseline) | gemini/gemini-3-flash-preview | 10 | 3 | 0 | 1.1 s (0.9–2.0) | $0.000252 | $0.00252 | 7/10 |
