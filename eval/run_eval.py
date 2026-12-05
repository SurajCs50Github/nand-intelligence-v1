"""Run the NAND eval: the same tasks on every model, measured the same way.

    python -m eval.run_eval --dry-run                 # show what would run; runs nothing
    python -m eval.run_eval                           # models and repeats from eval/config.json
    python -m eval.run_eval --repeats 1 --tasks basic
    python -m eval.run_eval --interactive             # also grade the tasks that need a human
    python -m eval.run_eval report eval/results/<run> # rebuild the report (e.g. after filling prices.json)

For every task run it records: seconds per command, pass/fail from automatic
checks, model calls and tokens, cost, GPU power/memory/energy, CPU and RAM, and
every byte sent off the computer by kind (commands, screen contents, screenshots...).
Settings changed by a task are restored afterwards. WhatsApp tasks only draft.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import statistics
import sys
import time

EVAL_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(EVAL_DIR)
sys.path.insert(0, PROJECT_DIR)

from eval import checks, state  # noqa: E402
from eval.meter import HardwareSampler, RequestMeter, cost_usd, summarize_requests  # noqa: E402


def _load(name: str) -> dict:
    with open(os.path.join(EVAL_DIR, name), encoding="utf-8") as f:
        return json.load(f)


def _select(tasks: list[dict], available: set[str], config: dict, wanted: list[str] | None) -> tuple[list, list]:
    run, skipped = [], []
    for t in tasks:
        if wanted and not any(t["id"].lower().startswith(w.lower()) or t["category"] == w.lower() for w in wanted):
            continue
        missing = [r for r in t.get("requires", []) if r not in available]
        if missing:
            skipped.append((t["id"], f"this build has no {', '.join(missing)}"))
        elif t.get("requires_any") and not any(r in available for r in t["requires_any"]):
            skipped.append((t["id"], f"this build has none of {', '.join(t['requires_any'])}"))
        elif t.get("needs_contact") and not config.get("test_contact"):
            skipped.append((t["id"], "set test_contact in eval/config.json"))
        else:
            run.append(t)
    return run, skipped


def _tools_called(messages: list[dict]) -> list[str]:
    names = []
    for m in messages:
        for call in m.get("tool_calls") or [] if isinstance(m, dict) else []:
            names.append(call["function"]["name"])
    return names


def run_task(agent_module, task: dict, model: str, repeat: int, config: dict, meter: RequestMeter,
             interactive: bool) -> dict:
    run_ui = lambda fn: agent_module._ui_thread().submit(fn).result()  # noqa: E731
    contact = config.get("test_contact", "")
    snapshot = run_ui(state.capture)
    windows_before = run_ui(state.windows)
    saved_draft = None
    if task.get("needs_contact"):
        from nand import whatsapp_tools as wa

        saved_draft = run_ui(lambda: (wa.open_chat(contact), wa._text(wa._composer(wa._window(), refresh=True)))[1])
    run_ui(lambda: state.apply_setup(task.get("setup", {})))
    time.sleep(0.3)
    meter.take()

    agent = agent_module.Agent(on_status=lambda _s: None)
    replies, seconds = [], []
    sampler = HardwareSampler(config.get("gpu_sample_interval_s", 0.5))
    started = time.perf_counter()
    with sampler:
        for command in task["commands"]:
            t0 = time.perf_counter()
            try:
                replies.append(agent.run(command.format(test_contact=contact)))
            except Exception as exc:  # a crash is a failed task, not a failed eval
                replies.append(f"CRASH {type(exc).__name__}: {exc}")
            seconds.append(round(time.perf_counter() - t0, 3))
    total_seconds = round(time.perf_counter() - started, 3)
    time.sleep(0.5)  # let the machine settle before checking

    ctx = {"reply": replies[-1] if replies else "", "replies": replies, "run_ui": run_ui,
           "tools_called": _tools_called(agent.messages), "interactive": interactive, "config": config}
    passed, check_details = checks.run_checks(task.get("checks", []), ctx)
    requests = meter.take()

    cleanup = task.get("cleanup", {})
    try:
        if cleanup.get("close_new_windows"):
            run_ui(lambda: state.close_new_windows(windows_before, cleanup["close_new_windows"]))
        if cleanup.get("delete_routine"):
            from nand import abilities

            run_ui(lambda: abilities.delete_routine(cleanup["delete_routine"]))
        if cleanup.get("cancel_timers"):
            from nand import abilities

            for timer_id in list(abilities._timers):
                abilities.cancel_scheduled(timer_id)
        if saved_draft is not None:
            from nand import whatsapp_tools as wa

            run_ui(lambda: (wa.open_chat(contact), wa.message("", saved_draft, send=False)))
    except Exception as exc:
        check_details.append(f"cleanup problem: {type(exc).__name__}: {exc}")
    restored = run_ui(lambda: state.restore(snapshot))

    return {
        "task": task["id"], "category": task["category"], "level": task["level"], "model": model, "repeat": repeat,
        "when": dt.datetime.now().isoformat(timespec="seconds"),
        "commands": task["commands"], "replies": replies,
        "seconds_per_command": seconds, "seconds_total": total_seconds,
        "passed": passed, "check_details": check_details, "tools_called": ctx["tools_called"],
        "requests": requests, "request_summary": summarize_requests(requests),
        "hardware": sampler.summary(total_seconds), "restored": restored,
    }


# ------------------------------------------------------------------ reports

def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    return round(values[min(len(values) - 1, int(round(q * (len(values) - 1))))], 2)


def _cache_pct(runs: list[dict]) -> str:
    """Share of prompt tokens re-used from the cache across these runs (old runs may lack the data)."""
    inp = sum(r["request_summary"]["input_tokens"] for r in runs)
    cached = sum(r["request_summary"]["cached_tokens"] for r in runs)
    return f"{100 * cached / inp:.0f}%" if inp else "n/a"


def _avg(values: list) -> float | None:
    values = [v for v in values if v is not None]
    return round(statistics.mean(values), 4) if values else None


def build_report(run_dir: str) -> str:
    prices = _load("prices.json")
    with open(os.path.join(run_dir, "runs.jsonl"), encoding="utf-8") as f:
        runs = [json.loads(line) for line in f if line.strip()]
    if not runs:
        return "No runs recorded."
    for r in runs:
        r["cost_usd"] = cost_usd(r["requests"], prices)
    models = list(dict.fromkeys(r["model"] for r in runs))
    tasks = list(dict.fromkeys(r["task"] for r in runs))

    lines = [f"# NAND eval report: {os.path.basename(run_dir)}", "",
             f"{len(runs)} task runs, {len(tasks)} tasks, models: {', '.join(models)}. "
             "Success counts only automatically checked runs; 'ungraded' runs need a human (--interactive).", "",
             "## Summary by model", "",
             "| Model | Success | Median s / command | p90 s / command | Model calls / task | Tokens in / out per task "
             "| Prompt cache hit % | Cost / task (USD) | GPU avg W | GPU max VRAM MiB | GPU energy Wh / task | Data sent / task (KB) |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for m in models:
        rs = [r for r in runs if r["model"] == m]
        graded = [r for r in rs if r["passed"] is not None]
        ok = sum(1 for r in graded if r["passed"])
        per_cmd = [s for r in rs for s in r["seconds_per_command"]]
        costs = [r["cost_usd"] for r in rs]
        cost = "n/a (fill prices.json)" if any(c is None for c in costs) else f"{statistics.mean(costs):.5f}"
        lines.append(
            f"| {m} | {ok}/{len(graded)} ({100 * ok / len(graded):.0f}%) | {_pct(per_cmd, 0.5)} | {_pct(per_cmd, 0.9)} "
            f"| {_avg([r['request_summary']['model_calls'] for r in rs])} "
            f"| {_avg([r['request_summary']['input_tokens'] for r in rs]):.0f} / {_avg([r['request_summary']['output_tokens'] for r in rs]):.0f} "
            f"| {_cache_pct(rs)} "
            f"| {cost} | {_avg([r['hardware']['gpu_power_avg_w'] for r in rs])} "
            f"| {max([r['hardware']['gpu_mem_max_mib'] or 0 for r in rs])} "
            f"| {_avg([r['hardware']['gpu_energy_wh'] for r in rs])} "
            f"| {_avg([r['request_summary']['bytes_left_computer'] / 1024 for r in rs]):.1f} |"
            if graded else f"| {m} | no graded runs | | | | | | | | | | |")

    lines += ["", "## What left the computer (all models, KB total)", "", "| Kind of data | KB |", "| --- | --- |"]
    kinds: dict[str, int] = {}
    for r in runs:
        for k, n in r["request_summary"]["bytes_left_by_kind"].items():
            kinds[k] = kinds.get(k, 0) + n
    lines += [f"| {k} | {n / 1024:.1f} |" for k, n in sorted(kinds.items(), key=lambda kv: -kv[1])]
    dests = sorted({d for r in runs for d in r["request_summary"]["destinations"]})
    lines += ["", f"Destinations: {', '.join(dests) or 'none'}."]

    lines += ["", "## Per task", "", "| Task | " + " | ".join(models) + " |", "| --- |" + " --- |" * len(models)]
    for t in tasks:
        cells = []
        for m in models:
            rs = [r for r in runs if r["task"] == t and r["model"] == m]
            if not rs:
                cells.append("–")
                continue
            ok = sum(1 for r in rs if r["passed"])
            ungraded = sum(1 for r in rs if r["passed"] is None)
            med = _pct([r["seconds_total"] for r in rs], 0.5)
            cells.append(f"{ok}/{len(rs)} pass{f' ({ungraded} ungraded)' if ungraded else ''}, {med}s")
        lines.append(f"| {t} | " + " | ".join(cells) + " |")

    failures = [r for r in runs if r["passed"] is False]
    if failures:
        lines += ["", "## Failures", ""]
        for r in failures:
            lines.append(f"- **{r['task']}** on {r['model']} (run {r['repeat']}): reply “{r['replies'][-1][:160]}”; "
                         + "; ".join(d for d in r["check_details"] if "FAIL" in d or "problem" in d))

    report = "\n".join(lines) + "\n"
    with open(os.path.join(run_dir, "summary.md"), "w", encoding="utf-8") as f:
        f.write(report)
    with open(os.path.join(run_dir, "summary.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["task", "category", "model", "repeat", "passed", "seconds_total", "seconds_per_command", "model_calls",
                    "input_tokens", "cached_tokens", "output_tokens", "cost_usd", "gpu_power_avg_w", "gpu_mem_max_mib",
                    "gpu_energy_wh", "cpu_avg_pct", "ram_max_pct", "bytes_left_computer", "tools_called"])
        for r in runs:
            s, h = r["request_summary"], r["hardware"]
            w.writerow([r["task"], r["category"], r["model"], r["repeat"], r["passed"], r["seconds_total"],
                        " ".join(map(str, r["seconds_per_command"])), s["model_calls"], s["input_tokens"], s["cached_tokens"],
                        s["output_tokens"], r["cost_usd"], h["gpu_power_avg_w"], h["gpu_mem_max_mib"], h["gpu_energy_wh"],
                        h["cpu_avg_pct"], h["ram_max_pct"], s["bytes_left_computer"], " ".join(r["tools_called"])])
    return report


# ------------------------------------------------------------------ main

def main() -> None:
    for stream in (sys.stdout, sys.stderr):  # arrows and degree signs in replies; Windows consoles default to cp1252
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if len(sys.argv) > 2 and sys.argv[1] == "report":
        print(build_report(sys.argv[2]))
        return
    parser = argparse.ArgumentParser(description="NAND eval harness")
    parser.add_argument("--models", help="comma-separated, overrides config.json")
    parser.add_argument("--repeats", type=int, help="runs per task per model, overrides config.json")
    parser.add_argument("--tasks", help="comma-separated task id prefixes or categories (e.g. B01,basic,settings)")
    parser.add_argument("--interactive", action="store_true", help="ask a human to grade 'manual' checks")
    parser.add_argument("--dry-run", action="store_true", help="show what would run and check the setup; runs nothing")
    parser.add_argument("--label", default="", help="short name added to the results folder")
    parser.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    args = parser.parse_args()

    config, all_tasks = _load("config.json"), _load("tasks.json")["tasks"]
    models = [m.strip() for m in (args.models.split(",") if args.models else config["models"]) if m.strip()]
    repeats = args.repeats or config.get("repeats", 1)

    from nand import agent as agent_module

    available = {t["function"]["name"] if "function" in t else t["name"] for t in agent_module.TOOLS}
    tasks, skipped = _select(all_tasks, available, config, args.tasks.split(",") if args.tasks else None)
    prices = _load("prices.json")

    print(f"Models: {', '.join(models)}   repeats: {repeats}   tasks: {len(tasks)} to run, {len(skipped)} skipped")
    for tid, why in skipped:
        print(f"  skip {tid}: {why}")
    if args.dry_run:
        from openai.resources.chat.completions import Completions  # noqa: F401  (meter patch target exists)
        from openai.resources.images import Images  # noqa: F401

        print("\nSetup check (nothing is run):")
        from nand import local_server

        print("  Local brain:\n    " + local_server.describe().replace("\n", "\n    "))
        print(f"  NVIDIA GPU sensor:     {HardwareSampler.read_gpu() or 'not available'}")
        print(f"  Tools in this build:   {len(available)}")
        print(f"  Test contact set:      {bool(config.get('test_contact'))}")
        unpriced = [m for m in models if not prices.get(m) or prices[m].get("input") is None]
        print(f"  Prices filled in:      {'yes' if not unpriced else 'missing for ' + ', '.join(unpriced) + ' (cost column will be blank)'}")
        print(f"  Machine state now:     {state.capture()}")
        print("\nWould run:")
        for t in tasks:
            print(f"  {t['id']:<24} {t['level']:<32} {' -> '.join(t['commands'])}")
        print(f"\nTotal task runs: {len(tasks) * len(models) * repeats}")
        return

    import atexit

    from nand import local_server

    atexit.register(local_server.stop)  # stop the local brain if this run started it
    total = len(tasks) * len(models) * repeats
    if not args.yes:
        answer = input(f"\nRun {total} task runs? Settings are restored after each task; WhatsApp tasks only draft. [y/N] ")
        if not answer.strip().lower().startswith("y"):
            print("Cancelled.")
            return

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S") + (f"-{args.label}" if args.label else "")
    run_dir = os.path.join(EVAL_DIR, "results", stamp)
    os.makedirs(run_dir, exist_ok=True)
    with open(os.path.join(run_dir, "setup.json"), "w", encoding="utf-8") as f:
        json.dump({"models": models, "repeats": repeats, "tasks": [t["id"] for t in tasks], "skipped": skipped,
                   "gpu": HardwareSampler.read_gpu(), "machine_state_before": state.capture()}, f, indent=2)

    done = 0
    with RequestMeter() as meter, open(os.path.join(run_dir, "runs.jsonl"), "a", encoding="utf-8") as out:
        for model in models:
            agent_module.MODEL = model
            for repeat in range(1, repeats + 1):
                for task in tasks:
                    done += 1
                    record = run_task(agent_module, task, model, repeat, config, meter, args.interactive)
                    out.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
                    out.flush()
                    mark = {True: "PASS", False: "FAIL", None: "----"}[record["passed"]]
                    print(f"[{done}/{total}] {mark} {model:<14} {task['id']:<24} {record['seconds_total']:>6.2f}s "
                          f"{record['request_summary']['model_calls']} calls  → {record['replies'][-1][:70]}")
                    time.sleep(config.get("pause_between_tasks_s", 1.5))

    report = build_report(run_dir)
    print("\n" + report)
    print(f"Saved to {run_dir}")

    from nand.learning_log import add_entry

    summary_lines = [ln for ln in report.splitlines() if ln.startswith("| ") and not ln.startswith("| Model") and "---" not in ln]
    add_entry("measurement", f"Eval run {stamp}: {len(tasks)} tasks × {len(models)} models × {repeats} repeats",
              "Results: " + os.path.relpath(run_dir, PROJECT_DIR).replace("\\", "/") + "/summary.md\n\n"
              + "\n".join(summary_lines[: len(models)]))


if __name__ == "__main__":
    main()
