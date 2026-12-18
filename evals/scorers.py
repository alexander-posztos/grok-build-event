"""Scoring rubrics, failure-mode taxonomy, voice hygiene, and footprint metrics."""

import json
import math
import re
from collections import Counter

from backend.tools import TOOLS

TOOL_NAME_RE = re.compile(r"\b(?:" + "|".join(re.escape(name) for name in sorted(TOOLS)) + r")\b")
INTERNAL_ID_RE = re.compile(r"\b(?:n\d+|s\d+|item_\d+)\b")
NARRATION_RE = re.compile(
    r"\b(?:i(?:'m| am)\s+(?:adding|drawing|placing|creating|connecting|deleting|replacing|moving|putting|underlining|circling)"
    r"|i(?:'ll| will)\s+(?:add|draw|place|create|connect|delete|replace|move|put|underline|circle)"
    r"|let me\s+(?:add|draw|place|create|connect|delete|replace|move|put)"
    r"|i(?:'ve| have| just)\s+(?:added|drawn|placed|created|connected|deleted|replaced|moved|removed|updated))\b",
    re.I,
)


def est_tokens(text):
    """Quick character-based token estimate (~4 chars per token) for prompt/schema tracking."""
    return math.ceil(len(text) / 4) if text else 0


def measure_footprint(instructions, tool_schemas_list):
    """Measures system prompt and per-tool schema footprint so prompt edits can be tracked."""
    per_tool = []
    total_tool_chars = 0
    for schema in tool_schemas_list:
        raw = json.dumps(schema, ensure_ascii=False, sort_keys=True)
        chars = len(raw)
        total_tool_chars += chars
        per_tool.append({
            "name": schema.get("name", ""),
            "chars": chars,
            "est_tokens": est_tokens(raw),
            "desc_chars": len(schema.get("description") or ""),
            "params": len((schema.get("parameters") or {}).get("properties", {})),
        })
    per_tool.sort(key=lambda t: t["chars"], reverse=True)
    prompt_chars = len(instructions or "")
    return {
        "system_prompt_chars": prompt_chars,
        "system_prompt_est_tokens": est_tokens(instructions or ""),
        "tool_count": len(per_tool),
        "tool_schema_chars": total_tool_chars,
        "tool_schema_est_tokens": est_tokens("x" * total_tool_chars),
        "total_est_tokens": est_tokens(instructions or "") + est_tokens("x" * total_tool_chars),
        "per_tool": per_tool,
    }


def classify_failure_mode(tool_name, error_text):
    """Maps a tool error summary into a canonical failure-mode bucket."""
    text = (error_text or "").lower()
    if "unknown tool" in text:
        return "unknown_tool"
    if "step limit reached" in text:
        return "step_limit"
    if "already has these shapes" in text or "duplicate" in text:
        return "duplicate_copy"
    if any(tok in text for tok in ("unknown from_id", "unknown to_id", "unknown near_id", "unknown item_id", "unknown stroke", "unknown depends_on", "unknown spans", "unknown between", "unknown remove_ids", "none of [")):
        return "guessed_id"
    if any(tok in text for tok in ("invalid arguments", "must be a json object", "is required", "must be one of", "must fit one line", "only allowed with", "only drawn on", "cannot be placed", "needs spans")):
        return "invalid_arg_or_schema"
    if "no change" in text or "matches the item" in text:
        return "noop_edit"
    if "use strike_item" in text or "cross out" in text:
        return "wrong_tool_choice"
    return "other_tool_error"


def check(check_id, dimension, passed, detail="", failure_mode=None, weight=1.0):
    """Creates one binary rubric check record."""
    return {
        "id": check_id,
        "dimension": dimension,
        "passed": bool(passed),
        "weight": float(weight),
        "detail": detail,
        "failure_mode": None if passed else (failure_mode or f"{dimension}_failed"),
    }


def check_voice_hygiene(replies):
    """Checks spoken agent replies for leaked internal IDs, tool names, or drawing narration."""
    combined = "\n".join(r for r in replies if r)
    id_hits = INTERNAL_ID_RE.findall(combined)
    tool_hits = TOOL_NAME_RE.findall(combined)
    narration_hits = NARRATION_RE.findall(combined)
    return [
        check(
            "voice_no_internal_ids",
            "voice_hygiene",
            not id_hits and not tool_hits,
            detail="clean" if (not id_hits and not tool_hits) else f"leaked ids={id_hits} tools={tool_hits}",
            failure_mode="narration_or_id_leak",
            weight=1.0,
        ),
        check(
            "voice_no_narration",
            "voice_hygiene",
            not narration_hits,
            detail="clean" if not narration_hits else f"narrated drawing: {narration_hits[:3]}",
            failure_mode="narration_or_id_leak",
            weight=0.75,
        ),
    ]


def check_layout_report(report):
    """Scores a real browser Excalidraw LayoutReport across overlap, crossing, clipping, and viewport."""
    if report is None:
        return [
            check(
                "layout_report_captured",
                "layout_quality",
                False,
                detail="No browser layout report captured",
                failure_mode="missing_browser_render",
                weight=1.0,
            )
        ]
    overlaps = report.get("overlaps") or []
    crossings = report.get("crossings") or []
    clipped = report.get("clipped") or []
    off_screen = report.get("off_screen") or []
    failed = report.get("failed") or []
    return [
        check(
            "layout_no_overlaps",
            "layout_quality",
            len(overlaps) == 0,
            detail="0 overlaps" if not overlaps else f"overlaps={overlaps}",
            failure_mode="layout_overlap",
            weight=1.5,
        ),
        check(
            "layout_no_arrow_crossings",
            "layout_quality",
            len(crossings) == 0,
            detail="0 arrow crossings" if not crossings else f"crossings={crossings}",
            failure_mode="layout_crossing",
            weight=1.5,
        ),
        check(
            "layout_no_clipped_text",
            "layout_quality",
            len(clipped) == 0,
            detail="0 clipped labels" if not clipped else f"clipped={clipped}",
            failure_mode="layout_clipped",
            weight=1.0,
        ),
        check(
            "layout_on_screen",
            "layout_quality",
            len(off_screen) == 0,
            detail="all touched items visible" if not off_screen else f"off_screen={off_screen}",
            failure_mode="layout_off_screen",
            weight=0.75,
        ),
        check(
            "layout_no_failed_diagrams",
            "layout_quality",
            len(failed) == 0,
            detail="0 diagram render errors" if not failed else f"failed={failed}",
            failure_mode="diagram_render_failed",
            weight=1.5,
        ),
    ]


def percentile(values, p):
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * (p / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(ordered[lo], 2)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo), 2)


def score_case_checks(checks):
    """Computes weighted 0-100 score and pass flag for a single case."""
    total_w = sum(c["weight"] for c in checks) or 1.0
    earned_w = sum(c["weight"] for c in checks if c["passed"])
    score = round(100.0 * earned_w / total_w, 1)
    return {
        "score": score,
        "passed": all(c["passed"] for c in checks),
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "checks_total": len(checks),
    }


def summarize_run(cases, footprint):
    """Aggregates case scores, dimension averages, latencies, error rates, and failure funnel."""
    total_cases = len(cases)
    passed_cases = sum(1 for c in cases if c["passed"])
    avg_score = round(sum(c["score"] for c in cases) / total_cases, 1) if total_cases else 0.0

    dim_earned = Counter()
    dim_total = Counter()
    failure_modes = Counter()
    tool_calls = 0
    tool_errors = 0
    guardrail_calls = 0
    guardrail_errors = 0
    retries = 0
    llm_latencies = []
    tool_latencies = []
    render_latencies = []
    case_latencies = []
    tokens_in = 0
    tokens_out = 0
    total_cost = 0.0
    layout_checked = 0
    layout_clean = 0

    for case in cases:
        case_latencies.append(case.get("duration_ms", 0.0))
        metrics = case.get("metrics") or {}
        if case.get("kind") == "guardrail":
            guardrail_calls += metrics.get("tool_calls", 0)
            guardrail_errors += metrics.get("tool_errors", 0)
        else:
            tool_calls += metrics.get("tool_calls", 0)
            tool_errors += metrics.get("tool_errors", 0)
            retries += metrics.get("retries", 0)
        tokens_in += metrics.get("tokens_in", 0)
        tokens_out += metrics.get("tokens_out", 0)
        total_cost += metrics.get("cost_usd", 0.0)

        for span in case.get("spans") or []:
            dur = span.get("duration_ms", 0.0)
            kind = span.get("kind")
            if kind == "llm_turn":
                llm_latencies.append(dur)
            elif kind == "tool_exec":
                tool_latencies.append(dur)
            elif kind == "browser_render":
                render_latencies.append(dur)

        # Count layout cleanliness for cases that produced a browser layout report.
        if case.get("layout_report") is not None:
            layout_checked += 1
            rep = case["layout_report"]
            if not (rep.get("overlaps") or rep.get("crossings") or rep.get("clipped") or rep.get("off_screen") or rep.get("failed")):
                layout_clean += 1

        for chk in case.get("checks") or []:
            dim = chk["dimension"]
            dim_total[dim] += chk["weight"]
            if chk["passed"]:
                dim_earned[dim] += chk["weight"]
            elif chk.get("failure_mode"):
                failure_modes[chk["failure_mode"]] += 1

        # Also track raw tool-call failure modes seen inside traces (even if the agent recovered).
        for step in case.get("trajectory") or []:
            if step.get("kind") == "tool" and step.get("is_error") and case.get("kind") == "agent":
                fm = step.get("failure_mode") or classify_failure_mode(step.get("tool_name"), step.get("error"))
                failure_modes[f"trace:{fm}"] += 1

    dimensions = {
        dim: round(100.0 * dim_earned[dim] / dim_total[dim], 1)
        for dim in sorted(dim_total)
    }
    return {
        "score": avg_score,
        "cases_passed": passed_cases,
        "cases_total": total_cases,
        "pass_rate": round(100.0 * passed_cases / total_cases, 1) if total_cases else 0.0,
        "dimensions": dimensions,
        "tool_calls": tool_calls,
        "tool_errors": tool_errors,
        "tool_error_rate": round(100.0 * tool_errors / tool_calls, 1) if tool_calls else 0.0,
        "guardrail_calls": guardrail_calls,
        "guardrail_errors": guardrail_errors,
        "retries": retries,
        "layout_checked": layout_checked,
        "layout_clean": layout_clean,
        "layout_clean_rate": round(100.0 * layout_clean / layout_checked, 1) if layout_checked else 0.0,
        "latency_ms": {
            "case_p50": percentile(case_latencies, 50),
            "case_p95": percentile(case_latencies, 95),
            "llm_p50": percentile(llm_latencies, 50),
            "llm_p95": percentile(llm_latencies, 95),
            "tool_p50": percentile(tool_latencies, 50),
            "tool_p95": percentile(tool_latencies, 95),
            "render_p50": percentile(render_latencies, 50),
            "render_p95": percentile(render_latencies, 95),
        },
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_usd": round(total_cost, 6),
        "failure_modes": dict(failure_modes.most_common()),
        "footprint": footprint,
    }
