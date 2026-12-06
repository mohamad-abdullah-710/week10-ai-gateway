"""Measure latency and cost per route (Week 10, part 3).

Runs 10 inputs per task through the gateway's routing (`gateway_app.route`), and, as a
baseline, the same 10 easy inputs through the strong model ("always use the strong
model"). Each answer gets a simple automatic quality check:
- easy: does the one-word label match the expected sentiment?
- hard: does the explanation mention the key idea of the bug (keyword check)?

Writes results/runs.csv (every request) and results/summary.md (tables).
Usage:  python measure.py            # routed runs + baseline
        python measure.py baseline   # redo only the baseline, paced (see below)

Baseline notes (learned from the first run, kept in results/runs_first_attempt.csv):
- The free Gemini tier rate-limits the preview model after ~7 quick requests, so the
  baseline is paced (one request every BASELINE_PAUSE_S seconds) and calls the strong
  model directly, WITHOUT fallback, so every baseline row really is the strong model.
- Gemini 3 "thinks" before answering and that counts against max_tokens: with the easy
  task's 5-token cap it returned an empty answer. The baseline therefore runs uncapped,
  which is what "always use the strong model" would really cost.
"""

import csv
import shutil
import statistics
import sys
import time
from pathlib import Path

import gateway_app as g

REVIEWS = [  # (review, expected label)
    ("This product totally changed my morning routine!", "positive"),
    ("Broke after two days and support never answered.", "negative"),
    ("It arrived on Tuesday in a brown box.", "neutral"),
    ("Absolutely love it, worth every penny.", "positive"),
    ("The battery life is awful and it overheats.", "negative"),
    ("It does what the description says, nothing more.", "neutral"),
    ("Best purchase I've made this year, highly recommend.", "positive"),
    ("Waste of money. The screen cracked on day one.", "negative"),
    ("The manual is twelve pages long.", "neutral"),
    ("Not bad at all, my kids enjoy it every evening.", "positive"),
]

SNIPPETS = [  # (buggy code, keywords; the explanation must mention at least one)
    ("def avg(xs): return sum(xs) / len(xs)  # crashes on []", ["zero", "empty"]),
    (
        "def last(xs): return xs[len(xs)]",
        ["index", "out of range", "len(xs) - 1", "-1"],
    ),
    (
        "def add_item(item, items=[]):\n    items.append(item)\n    return items",
        ["mutable", "default"],
    ),
    (
        "for i in range(10):\n    if i = 5:\n        print(i)",
        ["==", "assignment", "comparison"],
    ),
    (
        "def is_even(n): return n % 2 == 1",
        ["odd", "== 0", "inverted", "wrong"],
    ),
    (
        "with open('data.txt') as f:\n    pass\nprint(f.read())",
        ["closed", "outside"],
    ),
    (
        "count = 0\ndef inc():\n    count += 1",
        ["global", "local", "unboundlocalerror"],
    ),
    (
        (
            "def find(xs, x):\n    for i in range(len(xs)):\n        if xs[i] == x:\n"
            "            return i\n        else:\n            return -1"
        ),
        ["first", "only checks", "loop", "else"],
    ),
    (
        "nums = [1, 2, 3]\nfor n in nums:\n    if n == 2:\n        nums.remove(n)",
        ["modif", "skip", "while iterating", "remove"],
    ),
    (
        "age = input('Age: ')\nif age > 18:\n    print('adult')",
        ["str", "int", "string", "type"],
    ),
]


def easy_prompt(review: str) -> str:
    return f"Reply with one word (positive/negative/neutral): {review}"


def hard_prompt(code: str) -> str:
    return f"Explain the bug in this code and suggest a fix:\n{code}"


def label(text: str) -> str:
    return text.strip().strip(".!\"'").lower()


def run_one(group: str, task: str, model: str | None, prompt: str, check) -> dict:
    """model=None -> normal routing; otherwise force that model (baseline)."""
    try:
        if model is None:
            r = g.route(task, prompt)
        else:
            r = g.call_model(model, prompt, g.MAX_TOKENS[task])
            print(f"[{group}] model={r.model} latency={r.latency_s:.2f}s")
        return {
            "group": group,
            "task": task,
            "model": r.model,
            "fell_back": r.fell_back,
            "latency_s": round(r.latency_s, 3),
            "cost_usd": r.cost_usd,
            "ok": check(r.text),
            "answer": r.text.replace("\n", " ")[:120],
            "error": "",
        }
    except Exception as exc:  # noqa: BLE001 - record failures instead of stopping
        print(f"[{group}] FAILED: {type(exc).__name__}")
        return {
            "group": group,
            "task": task,
            "model": model or g.ROUTES[task],
            "fell_back": False,
            "latency_s": None,
            "cost_usd": 0.0,
            "ok": False,
            "answer": "",
            "error": f"{type(exc).__name__}: {str(exc).splitlines()[0][:120]}",
        }


def summarize(rows: list[dict]) -> str:
    header = (
        "| Route | Model(s) that answered | Runs | Failed | Fell back | "
        "Latency median (min–max) | Cost / request (mean) | Cost for 10 | Quality check |"
    )
    out = [header, "|---|---|---|---|---|---|---|---|---|"]
    for group in ["easy (routed)", "hard (routed)", "easy on strong model (baseline)"]:
        rs = [r for r in rows if r["group"] == group]
        if not rs:
            continue
        lat = [r["latency_s"] for r in rs if r["latency_s"] is not None]
        costs = [r["cost_usd"] for r in rs]
        models = sorted({r["model"] for r in rs})
        med = statistics.median(lat) if lat else 0
        out.append(
            f"| {group} | {', '.join(models)} | {len(rs)} | "
            f"{sum(1 for r in rs if r['error'])} | {sum(r['fell_back'] for r in rs)} | "
            f"{med:.1f} s ({min(lat, default=0):.1f}–{max(lat, default=0):.1f}) | "
            f"${statistics.mean(costs):.6f} | ${sum(costs):.5f} | "
            f"{sum(r['ok'] for r in rs)}/{len(rs)} |"
        )
    return "\n".join(out)


BASELINE_GROUP = "easy on strong model (baseline)"
BASELINE_PAUSE_S = 13  # stays under the free tier's per-minute limit


def run_baseline() -> list[dict]:
    """Easy inputs on the strong model: direct, uncapped, no fallback, paced."""
    rows = []
    for i, (review, expected) in enumerate(REVIEWS):
        if i:
            time.sleep(BASELINE_PAUSE_S)
        started = time.perf_counter()
        try:
            text, cost = g._complete(g.HARD_MODEL, easy_prompt(review), None)
            latency, error = time.perf_counter() - started, ""
        except Exception as exc:  # noqa: BLE001 - record failures instead of stopping
            text, cost, latency = "", 0.0, None
            error = f"{type(exc).__name__}: {str(exc).splitlines()[0][:120]}"
        print(f"[baseline] model={g.HARD_MODEL} latency={latency} cost=${cost:.6f}")
        rows.append(
            {
                "group": BASELINE_GROUP,
                "task": "easy",
                "model": g.HARD_MODEL,
                "fell_back": False,
                "latency_s": None if latency is None else round(latency, 3),
                "cost_usd": cost,
                "ok": label(text) == expected,
                "answer": text.replace("\n", " ")[:120],
                "error": error,
            }
        )
    return rows


def load_rows(path: Path) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            r["fell_back"] = r["fell_back"] == "True"
            r["ok"] = r["ok"] == "True"
            r["latency_s"] = float(r["latency_s"]) if r["latency_s"] else None
            r["cost_usd"] = float(r["cost_usd"])
            rows.append(r)
    return rows


def save(rows: list[dict]) -> None:
    out_dir = Path(__file__).parent / "results"
    out_dir.mkdir(exist_ok=True)
    with open(out_dir / "runs.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    table = summarize(rows)
    (out_dir / "summary.md").write_text(
        "# Measurement summary\n\n"
        f"Models: easy={g.EASY_MODEL}, hard={g.HARD_MODEL}, "
        f"fallbacks={g.FALLBACKS}\n\n{table}\n",
        encoding="utf-8",
    )
    print("\n" + table)


def main_baseline_only() -> None:
    results = Path(__file__).parent / "results"
    first = results / "runs_first_attempt.csv"
    if not first.exists():  # keep the original run as evidence
        shutil.copy(results / "runs.csv", first)
    routed = [r for r in load_rows(first) if r["group"] != BASELINE_GROUP]
    save(routed + run_baseline())


def main() -> None:
    rows = []
    for review, expected in REVIEWS:
        rows.append(
            run_one(
                "easy (routed)",
                "easy",
                None,
                easy_prompt(review),
                lambda t, e=expected: label(t) == e,
            )
        )
    for code, keywords in SNIPPETS:
        rows.append(
            run_one(
                "hard (routed)",
                "hard",
                None,
                hard_prompt(code),
                lambda t, k=keywords: any(w.lower() in t.lower() for w in k),
            )
        )
    rows += run_baseline()  # baseline: "always use the strong model"
    save(rows)


if __name__ == "__main__":
    if sys.argv[1:] == ["baseline"]:
        main_baseline_only()
    else:
        main()
