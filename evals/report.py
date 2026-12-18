"""Self-contained HTML visualizers for single eval runs, trace flame graphs, and before/after hill-climbing diffs."""

import base64
import html
import json
from pathlib import Path


def _esc(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def _img_data_uri(screenshot_ref, run_dir):
    if not screenshot_ref:
        return None
    p = Path(screenshot_ref)
    if not p.is_absolute() and run_dir is not None:
        p = Path(run_dir) / p
    if not p.exists():
        return None
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _delta_badge(delta, unit="", higher_is_better=True):
    if abs(delta) < 0.01:
        return f'<span class="delta neutral">0{unit}</span>'
    good = (delta > 0) if higher_is_better else (delta < 0)
    cls = "good" if good else "bad"
    sign = "+" if delta > 0 else ""
    return f'<span class="delta {cls}">{sign}{delta:.1f}{unit}</span>'


BASE_CSS = """
:root {
  --bg: #0c0e14;
  --surface: #141822;
  --surface-2: #1b2130;
  --border: #262f42;
  --text: #e6ebf5;
  --muted: #8c98b0;
  --green: #34d399;
  --green-bg: rgba(52, 211, 153, 0.13);
  --red: #f87171;
  --red-bg: rgba(248, 113, 113, 0.14);
  --amber: #fbbf24;
  --amber-bg: rgba(251, 191, 36, 0.14);
  --blue: #60a5fa;
  --blue-bg: rgba(96, 165, 250, 0.14);
  --teal: #2dd4bf;
  --purple: #a78bfa;
  --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  --sans: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--sans);
  font-size: 14px;
  line-height: 1.5;
}
.wrap { max-width: 1380px; margin: 0 auto; padding: 28px 24px 64px; }
header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 16px;
  border-bottom: 1px solid var(--border);
  padding-bottom: 18px;
  margin-bottom: 24px;
}
h1 { margin: 0; font-size: 22px; font-weight: 650; letter-spacing: -0.02em; }
h2 { margin: 28px 0 12px; font-size: 15px; font-weight: 600; color: var(--text); letter-spacing: -0.01em; }
h3 { margin: 0 0 8px; font-size: 14px; font-weight: 600; }
.meta { display: flex; flex-wrap: wrap; gap: 10px; color: var(--muted); font-size: 12px; font-family: var(--mono); }
.pill {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 2px 9px; border-radius: 999px; font-size: 11px; font-weight: 600; font-family: var(--mono);
  background: var(--surface-2); border: 1px solid var(--border); color: var(--text);
}
.pill.pass { background: var(--green-bg); border-color: rgba(52,211,153,0.35); color: var(--green); }
.pill.fail { background: var(--red-bg); border-color: rgba(248,113,113,0.35); color: var(--red); }
.pill.warn { background: var(--amber-bg); border-color: rgba(251,191,36,0.35); color: var(--amber); }
.pill.info { background: var(--blue-bg); border-color: rgba(96,165,250,0.35); color: var(--blue); }

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
  gap: 12px;
  margin-bottom: 24px;
}
.kpi {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
}
.kpi .label { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; }
.kpi .val { font-size: 26px; font-weight: 700; margin-top: 4px; font-variant-numeric: tabular-nums; }
.kpi .sub { color: var(--muted); font-size: 12px; margin-top: 2px; font-family: var(--mono); }

.two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
@media (max-width: 900px) { .two-col { grid-template-columns: 1fr; } }

.panel {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px 18px;
  margin-bottom: 16px;
}

.bar-row { display: grid; grid-template-columns: 165px 1fr 56px; align-items: center; gap: 10px; margin: 7px 0; font-size: 12px; }
.bar-row .name { font-family: var(--mono); color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.bar-track { height: 9px; background: var(--surface-2); border-radius: 99px; overflow: hidden; }
.bar-fill { height: 100%; border-radius: 99px; }
.bar-val { text-align: right; font-family: var(--mono); color: var(--muted); }

/* Flame graph / waterfall */
.legend { display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: var(--muted); margin-bottom: 12px; }
.legend-item { display: inline-flex; align-items: center; gap: 6px; }
.swatch { width: 11px; height: 11px; border-radius: 3px; display: inline-block; }
.fg-row {
  display: grid;
  grid-template-columns: 220px 1fr 76px;
  align-items: center;
  gap: 10px;
  padding: 6px 0;
  border-top: 1px solid rgba(38,47,66,0.55);
}
.fg-row:first-of-type { border-top: none; }
.fg-label { font-size: 12px; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fg-label small { display: block; color: var(--muted); font-family: var(--mono); font-size: 10px; }
.fg-lane {
  position: relative;
  height: 28px;
  background: var(--surface-2);
  border-radius: 6px;
  overflow: hidden;
}
.fg-span {
  position: absolute;
  top: 4px;
  height: 20px;
  min-width: 3px;
  border-radius: 4px;
  font-size: 10px;
  font-family: var(--mono);
  color: #0b0e14;
  font-weight: 600;
  padding: 0 4px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  line-height: 20px;
  cursor: default;
}
.fg-span.llm_turn { background: var(--blue); }
.fg-span.tool_exec { background: var(--green); }
.fg-span.tool_exec.error { background: var(--red); color: #fff; }
.fg-span.browser_render { background: var(--amber); }
.fg-span.browser_render.warn { background: #fb923c; }
.fg-span.gesture_eval { background: var(--teal); }
.fg-span.error { background: var(--red); color: #fff; }
.fg-dur { text-align: right; font-family: var(--mono); font-size: 12px; color: var(--muted); }

/* Case cards & trajectory viewer */
.case-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  margin-bottom: 14px;
  overflow: hidden;
}
.case-card > summary {
  list-style: none;
  cursor: pointer;
  padding: 14px 18px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  background: var(--surface);
}
.case-card > summary::-webkit-details-marker { display: none; }
.case-card > summary:hover { background: var(--surface-2); }
.case-body { padding: 16px 18px 20px; border-top: 1px solid var(--border); }

.checks-grid { display: flex; flex-wrap: wrap; gap: 7px; margin-bottom: 14px; }
.chk {
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 11px;
  font-family: var(--mono);
  border: 1px solid var(--border);
}
.chk.ok { background: var(--green-bg); border-color: rgba(52,211,153,0.3); color: var(--green); }
.chk.bad { background: var(--red-bg); border-color: rgba(248,113,113,0.35); color: var(--red); }

.traj-layout { display: grid; grid-template-columns: 1.25fr 1fr; gap: 16px; align-items: start; }
@media (max-width: 1000px) { .traj-layout { grid-template-columns: 1fr; } }

.step {
  border-left: 3px solid var(--border);
  padding: 8px 12px;
  margin-bottom: 8px;
  background: var(--surface-2);
  border-radius: 0 8px 8px 0;
  font-size: 12px;
}
.step.user { border-left-color: var(--purple); }
.step.assistant { border-left-color: var(--blue); }
.step.tool { border-left-color: var(--green); }
.step.tool.err { border-left-color: var(--red); background: rgba(248,113,113,0.08); }
.step-head { display: flex; justify-content: space-between; gap: 8px; font-family: var(--mono); font-size: 11px; color: var(--muted); margin-bottom: 4px; }
.step pre {
  margin: 5px 0 0;
  padding: 7px 9px;
  background: rgba(12,14,20,0.75);
  border-radius: 6px;
  overflow-x: auto;
  font-family: var(--mono);
  font-size: 11px;
  color: #cdd6f4;
  white-space: pre-wrap;
  word-break: break-word;
}
.shot-box {
  background: #fff;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--border);
}
.shot-box img { display: block; width: 100%; height: auto; }
.shot-caption {
  padding: 7px 10px;
  background: var(--surface-2);
  color: var(--muted);
  font-family: var(--mono);
  font-size: 11px;
}

table { width: 100%; border-collapse: collapse; font-size: 12px; }
th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); }
th { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; font-weight: 600; }
td.num, th.num { text-align: right; font-family: var(--mono); }

.delta { font-family: var(--mono); font-size: 11px; font-weight: 600; padding: 2px 6px; border-radius: 5px; }
.delta.good { background: var(--green-bg); color: var(--green); }
.delta.bad { background: var(--red-bg); color: var(--red); }
.delta.neutral { background: var(--surface-2); color: var(--muted); }

.verdict {
  padding: 14px 18px;
  border-radius: 10px;
  margin-bottom: 18px;
  font-weight: 600;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.verdict.keep { background: var(--green-bg); border: 1px solid rgba(52,211,153,0.4); color: var(--green); }
.verdict.revert { background: var(--red-bg); border: 1px solid rgba(248,113,113,0.4); color: var(--red); }
.verdict.mixed { background: var(--amber-bg); border: 1px solid rgba(251,191,36,0.4); color: var(--amber); }

.filter-bar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.filter-btn {
  background: var(--surface-2); color: var(--text); border: 1px solid var(--border);
  border-radius: 7px; padding: 5px 11px; font-size: 12px; cursor: pointer;
}
.filter-btn.active { border-color: var(--blue); color: var(--blue); background: var(--blue-bg); }
"""


def _render_trend_svg(history_runs):
    if not history_runs or len(history_runs) < 2:
        return ""
    w, h = 620, 150
    pad_l, pad_r, pad_t, pad_b = 40, 20, 18, 30
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b
    n = len(history_runs)
    pts_score = []
    pts_pass = []
    labels = []
    for idx, run in enumerate(history_runs):
        x = pad_l + (plot_w * idx / max(1, n - 1))
        sc = run["summary"]["score"]
        pr = run["summary"]["pass_rate"]
        y_sc = pad_t + plot_h * (1.0 - sc / 100.0)
        y_pr = pad_t + plot_h * (1.0 - pr / 100.0)
        pts_score.append((x, y_sc, sc, run["label"]))
        pts_pass.append((x, y_pr, pr, run["label"]))
        labels.append((x, run["label"][:14]))

    poly_sc = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in pts_score)
    poly_pr = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in pts_pass)
    grid = "".join(
        f'<line x1="{pad_l}" y1="{pad_t + plot_h * (1 - v/100):.1f}" x2="{w - pad_r}" y2="{pad_t + plot_h * (1 - v/100):.1f}" stroke="#262f42" stroke-dasharray="3,3"/>'
        f'<text x="{pad_l - 6}" y="{pad_t + plot_h * (1 - v/100) + 4:.1f}" text-anchor="end" fill="#8c98b0" font-size="10" font-family="monospace">{v}</text>'
        for v in (0, 50, 100)
    )
    dots = "".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#34d399"><title>{_esc(lbl)}: score {sc}</title></circle>'
        f'<text x="{x:.1f}" y="{y - 8:.1f}" text-anchor="middle" fill="#e6ebf5" font-size="10" font-family="monospace">{sc}</text>'
        for x, y, sc, lbl in pts_score
    )
    x_labels = "".join(
        f'<text x="{x:.1f}" y="{h - 8}" text-anchor="middle" fill="#8c98b0" font-size="10" font-family="monospace">{_esc(lbl)}</text>'
        for x, lbl in labels
    )
    return f"""
    <div class="panel">
      <h3>Hill-Climbing Trend Across Runs ({n} runs)</h3>
      <svg viewBox="0 0 {w} {h}" style="width:100%;max-height:170px;display:block">
        {grid}
        <polyline fill="none" stroke="#60a5fa" stroke-width="1.8" stroke-dasharray="4,3" points="{poly_pr}"/>
        <polyline fill="none" stroke="#34d399" stroke-width="2.4" points="{poly_sc}"/>
        {dots}
        {x_labels}
      </svg>
      <div class="legend" style="margin:6px 0 0">
        <span class="legend-item"><span class="swatch" style="background:#34d399"></span>Weighted Score (0-100)</span>
        <span class="legend-item"><span class="swatch" style="background:#60a5fa"></span>Case Pass Rate (%)</span>
      </div>
    </div>
    """


def _render_flame_graph(cases):
    max_dur = max((c.get("duration_ms") or 1.0 for c in cases), default=1.0)
    rows = []
    for c in cases:
        dur = max(c.get("duration_ms") or 1.0, 1.0)
        # Scale each case relative to the slowest case so visual lengths compare directly across cases.
        span_els = []
        for sp in c.get("spans") or []:
            left = min(99.5, (sp["start_ms"] / max_dur) * 100.0)
            width = max(0.6, (sp["duration_ms"] / max_dur) * 100.0)
            if left + width > 100.0:
                width = max(0.6, 100.0 - left)
            cls = f"fg-span {sp['kind']} {sp.get('status', 'ok')}"
            tip = f"{sp['name']} ({sp['kind']}) | {sp['start_ms']}ms -> {sp['end_ms']}ms ({sp['duration_ms']}ms) | {sp.get('status')}"
            lbl = f"{sp['name']} {sp['duration_ms']:.0f}ms" if width > 7 else ""
            span_els.append(
                f'<div class="{_esc(cls)}" style="left:{left:.2f}%;width:{width:.2f}%" title="{_esc(tip)}">{_esc(lbl)}</div>'
            )
        rows.append(f"""
        <div class="fg-row">
          <div class="fg-label">
            {_esc(c['name'])}
            <small>{_esc(c['id'])} · {'PASS' if c['passed'] else 'FAIL'} ({c['score']})</small>
          </div>
          <div class="fg-lane">{''.join(span_els)}</div>
          <div class="fg-dur">{dur:.0f} ms</div>
        </div>
        """)
    return f"""
    <div class="panel">
      <h3>Latency Flame Graph &amp; Phase Waterfall (shared axis: 0 to {max_dur:.0f} ms)</h3>
      <div class="legend">
        <span class="legend-item"><span class="swatch" style="background:var(--blue)"></span>LLM Turn</span>
        <span class="legend-item"><span class="swatch" style="background:var(--green)"></span>Tool Exec (OK)</span>
        <span class="legend-item"><span class="swatch" style="background:var(--red)"></span>Tool Error / Retry</span>
        <span class="legend-item"><span class="swatch" style="background:var(--amber)"></span>Browser Excalidraw Render + Layout Check</span>
        <span class="legend-item"><span class="swatch" style="background:var(--teal)"></span>Gesture Classifier</span>
      </div>
      {''.join(rows)}
    </div>
    """


def _render_trajectory_steps(case):
    parts = []
    for step in case.get("trajectory") or []:
        kind = step.get("kind")
        ms = step.get("ms", 0)
        if kind == "user":
            parts.append(f"""
            <div class="step user">
              <div class="step-head"><strong>USER / GESTURE (Turn {step.get('turn', 1)})</strong><span>+{ms:.0f} ms</span></div>
              <div>{_esc(step.get('text', ''))}</div>
            </div>
            """)
        elif kind == "assistant":
            parts.append(f"""
            <div class="step assistant">
              <div class="step-head"><strong>ASSISTANT SPOKEN REPLY</strong><span>+{ms:.0f} ms</span></div>
              <div>{_esc(step.get('text', ''))}</div>
            </div>
            """)
        elif kind == "tool":
            err = step.get("is_error")
            cls = "step tool err" if err else "step tool"
            timing = f"exec {step.get('exec_ms', 0):.1f}ms"
            if step.get("render_ms"):
                timing += f" + render {step['render_ms']:.0f}ms"
            fm_tag = f' <span class="pill fail">{_esc(step.get("failure_mode"))}</span>' if err and step.get("failure_mode") else ""
            args_str = json.dumps(step.get("args") or {}, ensure_ascii=False)
            out_val = step.get("output")
            if isinstance(out_val, (dict, list)):
                out_str = json.dumps(out_val, ensure_ascii=False)
            else:
                out_str = str(out_val or "")
            if len(out_str) > 520:
                out_str = out_str[:520] + "…"
            screen_line = ""
            scr = step.get("screen")
            if isinstance(scr, dict):
                defects = [f"{k}={scr[k]}" for k in ("overlaps", "crossings", "clipped", "off_screen", "failed") if scr.get(k)]
                s_cls = "warn" if defects else "pass"
                s_txt = ", ".join(defects) if defects else "screen clean"
                screen_line = f'<div style="margin-top:5px"><span class="pill {s_cls}">{_esc(s_txt)}</span> <span style="color:var(--muted);font-size:11px;font-family:var(--mono)">steps_left={scr.get("steps_left")}</span></div>'
            parts.append(f"""
            <div class="{cls}">
              <div class="step-head">
                <span><strong>{_esc(step.get('tool_name'))}</strong>{fm_tag}</span>
                <span>+{ms:.0f} ms · {timing}</span>
              </div>
              <pre>args: {_esc(args_str)}</pre>
              <pre>out:  {_esc(out_str)}</pre>
              {screen_line}
            </div>
            """)
        elif kind == "gesture_batch":
            rows = "".join(
                f"<tr><td>{_esc(s['id'])}</td><td>{_esc(json.dumps(s['expected']))}</td><td>{_esc(json.dumps(s['actual']))}</td>"
                f"<td class='num'>{s['latency_ms']:.3f}ms</td><td><span class='pill {'pass' if s['passed'] else 'fail'}'>{'OK' if s['passed'] else 'MISS'}</span></td></tr>"
                for s in step.get("samples", [])
            )
            parts.append(f"""
            <div class="step tool">
              <div class="step-head"><strong>GESTURE PROBE</strong><span>{ms:.1f} ms</span></div>
              <div>{_esc(step.get('summary'))}</div>
              <table style="margin-top:8px">
                <thead><tr><th>Sample</th><th>Expected</th><th>Actual</th><th class="num">Latency</th><th>Result</th></tr></thead>
                <tbody>{rows}</tbody>
              </table>
            </div>
            """)
    return "".join(parts) or '<div style="color:var(--muted)">No trajectory steps recorded.</div>'


def _render_case_card(case, run_dir):
    pill_cls = "pass" if case["passed"] else "fail"
    pill_txt = f"{'PASS' if case['passed'] else 'FAIL'} {case['score']}/100"
    m = case.get("metrics") or {}
    checks_html = "".join(
        f'<span class="chk {"ok" if c["passed"] else "bad"}" title="{_esc(c.get("detail", ""))}">'
        f'{"✓" if c["passed"] else "✗"} {_esc(c["id"])}'
        + (f' ({_esc(c["detail"][:50])})' if (not c["passed"] and c.get("detail")) else "")
        + "</span>"
        for c in case.get("checks") or []
    )
    img_uri = _img_data_uri(case.get("screenshot"), run_dir)
    rep = case.get("layout_report")
    layout_summary = ""
    if rep is not None:
        defects = [f"{k}: {len(rep.get(k) or [])}" for k in ("overlaps", "crossings", "clipped", "off_screen", "failed")]
        layout_summary = " · ".join(defects)
    right_col = ""
    if img_uri:
        right_col += f"""
        <div class="shot-box">
          <img src="{img_uri}" alt="Rendered Excalidraw canvas for {_esc(case['id'])}"/>
          <div class="shot-caption">Excalidraw render · {_esc(layout_summary or 'captured')}</div>
        </div>
        """
    bs = case.get("board_summary")
    if bs:
        items_txt = "\n".join(
            f"{it['id']} [{it['kind']}/{it['status']}" + (f" icon={it['icon']}" if it.get("icon") else "") + f"] {it['title']}"
            + (f" spans={it['spans']}" if it.get("spans") else "")
            for it in bs.get("items") or []
        ) or "(empty)"
        edges_txt = "\n".join(
            f"{e['from']} -> {e['to']}" + (f" ({e['label']})" if e.get("label") else "")
            for e in bs.get("edges") or []
        ) or "(none)"
        right_col += f"""
        <div class="panel" style="margin-top:12px;padding:12px">
          <h3>Final Board State</h3>
          <pre style="margin:0;font-family:var(--mono);font-size:11px;white-space:pre-wrap;color:#cdd6f4">Items:\n{_esc(items_txt)}\n\nEdges:\n{_esc(edges_txt)}</pre>
        </div>
        """

    # Mini per-case timeline inside the card too.
    traj_html = _render_trajectory_steps(case)
    body_grid = (
        f'<div class="traj-layout"><div>{traj_html}</div><div>{right_col}</div></div>'
        if right_col
        else traj_html
    )
    open_attr = " open" if not case["passed"] else ""
    return f"""
    <details class="case-card" data-status="{'pass' if case['passed'] else 'fail'}" data-kind="{_esc(case['kind'])}"{open_attr}>
      <summary>
        <div>
          <strong>{_esc(case['name'])}</strong>
          <span class="pill" style="margin-left:8px">{_esc(case['category'])}</span>
          <span class="pill info" style="margin-left:4px">{_esc(case['kind'])}</span>
          <div style="color:var(--muted);font-size:12px;margin-top:2px">{_esc(case.get('description', ''))}</div>
        </div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
          <span class="meta">{case.get('duration_ms', 0):.0f}ms · {m.get('tool_calls', 0)} tools · {m.get('tool_errors', 0)} err</span>
          <span class="pill {pill_cls}">{pill_txt}</span>
        </div>
      </summary>
      <div class="case-body">
        <div class="checks-grid">{checks_html}</div>
        {body_grid}
      </div>
    </details>
    """


def render_run_report(run_data, run_dir=None, history_runs=None):
    """Generates a self-contained single-run benchmark & trace dashboard HTML string."""
    s = run_data["summary"]
    lat = s["latency_ms"]
    fp = s.get("footprint") or {}
    rev = run_data.get("revision") or {}
    rev_txt = f"{rev.get('commit', '')[:7]}{' (dirty)' if rev.get('dirty') else ''}" if rev.get("commit") else "n/a"

    dim_bars = "".join(
        f'<div class="bar-row"><div class="name">{_esc(dim)}</div>'
        f'<div class="bar-track"><div class="bar-fill" style="width:{val}%;background:{"var(--green)" if val >= 90 else ("var(--amber)" if val >= 70 else "var(--red)")}"></div></div>'
        f'<div class="bar-val">{val:.1f}%</div></div>'
        for dim, val in (s.get("dimensions") or {}).items()
    )

    fms = s.get("failure_modes") or {}
    max_fm = max(fms.values(), default=1)
    fm_bars = "".join(
        f'<div class="bar-row"><div class="name">{_esc(mode)}</div>'
        f'<div class="bar-track"><div class="bar-fill" style="width:{(cnt/max_fm)*100:.1f}%;background:var(--red)"></div></div>'
        f'<div class="bar-val">{cnt}</div></div>'
        for mode, cnt in fms.items()
    ) or '<div style="color:var(--green);font-family:var(--mono);font-size:12px">No failure modes triggered in this run.</div>'

    per_tool_rows = "".join(
        f"<tr><td style='font-family:var(--mono)'>{_esc(t['name'])}</td>"
        f"<td class='num'>{t['params']}</td><td class='num'>{t['desc_chars']}</td>"
        f"<td class='num'>{t['chars']}</td><td class='num'>~{t['est_tokens']}</td></tr>"
        for t in (fp.get("per_tool") or [])
    )
    footprint_section = ""
    if per_tool_rows:
        footprint_section = f"""
        <div class="panel">
          <h3>Prompt &amp; Tool Schema Footprint (~{fp.get('total_est_tokens', 0)} est. tokens total)</h3>
          <div class="meta" style="margin-bottom:10px">
            <span>SYSTEM_INSTRUCTIONS: {fp.get('system_prompt_chars', 0)} chars (~{fp.get('system_prompt_est_tokens', 0)} tok)</span>
            <span>·</span>
            <span>{fp.get('tool_count', 0)} tools: {fp.get('tool_schema_chars', 0)} chars (~{fp.get('tool_schema_est_tokens', 0)} tok)</span>
          </div>
          <table>
            <thead><tr><th>Tool</th><th class="num">Params</th><th class="num">Desc Chars</th><th class="num">Schema Chars</th><th class="num">Est. Tokens</th></tr></thead>
            <tbody>{per_tool_rows}</tbody>
          </table>
        </div>
        """

    cases_html = "".join(_render_case_card(c, run_dir) for c in run_data.get("cases") or [])
    trend_html = _render_trend_svg(history_runs)
    flame_html = _render_flame_graph(run_data.get("cases") or [])

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>Eval Report · {_esc(run_data['label'])} ({_esc(run_data['run_id'])})</title>
  <style>{BASE_CSS}</style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>Whiteboard Eval &amp; Trace Report · {_esc(run_data['label'])}</h1>
        <div class="meta" style="margin-top:6px">
          <span>run={_esc(run_data['run_id'])}</span>
          <span>model={_esc(run_data.get('model'))}</span>
          <span>git={_esc(rev_txt)}</span>
          <span>browser={'excalidraw-live' if run_data.get('browser_rendered') else 'off'}</span>
        </div>
      </div>
      <span class="pill {'pass' if s['pass_rate'] == 100 else ('warn' if s['score'] >= 75 else 'fail')}" style="font-size:13px;padding:5px 12px">
        Score {s['score']}/100 · {s['cases_passed']}/{s['cases_total']} Passed
      </span>
    </header>

    <div class="kpi-grid">
      <div class="kpi">
        <div class="label">Composite Score</div>
        <div class="val" style="color:{'var(--green)' if s['score'] >= 90 else ('var(--amber)' if s['score'] >= 75 else 'var(--red)')}">{s['score']}</div>
        <div class="sub">{s['cases_passed']}/{s['cases_total']} cases ({s['pass_rate']}%)</div>
      </div>
      <div class="kpi">
        <div class="label">Tool Error Rate</div>
        <div class="val">{s['tool_error_rate']}%</div>
        <div class="sub">{s['tool_errors']}/{s['tool_calls']} calls · {s['retries']} retries</div>
      </div>
      <div class="kpi">
        <div class="label">Layout Clean Rate</div>
        <div class="val">{s['layout_clean_rate']}%</div>
        <div class="sub">{s['layout_clean']}/{s['layout_checked']} Excalidraw renders</div>
      </div>
      <div class="kpi">
        <div class="label">LLM Turn Latency</div>
        <div class="val">{lat['llm_p50']:.0f}<span style="font-size:14px;color:var(--muted)">ms</span></div>
        <div class="sub">p95 {lat['llm_p95']:.0f}ms · case p50 {lat['case_p50']:.0f}ms</div>
      </div>
      <div class="kpi">
        <div class="label">Tool / Render p50</div>
        <div class="val">{lat['tool_p50']:.1f}<span style="font-size:14px;color:var(--muted)">ms</span></div>
        <div class="sub">render p50 {lat['render_p50']:.0f}ms (p95 {lat['render_p95']:.0f}ms)</div>
      </div>
      <div class="kpi">
        <div class="label">Tokens &amp; Cost</div>
        <div class="val">${s['cost_usd']:.4f}</div>
        <div class="sub">{s['tokens_in']:,} in · {s['tokens_out']:,} out</div>
      </div>
    </div>

    {trend_html}

    <div class="two-col">
      <div class="panel">
        <h3>Rubric Dimensions</h3>
        {dim_bars}
      </div>
      <div class="panel">
        <h3>Failure-Mode Funnel</h3>
        {fm_bars}
      </div>
    </div>

    {flame_html}

    <h2>Step-by-Step Agent Trajectories &amp; Rendered Excalidraw Canvases</h2>
    <div class="filter-bar">
      <button class="filter-btn active" onclick="filterCases('all', this)">All ({len(run_data.get('cases') or [])})</button>
      <button class="filter-btn" onclick="filterCases('fail', this)">Failures ({sum(1 for c in (run_data.get('cases') or []) if not c['passed'])})</button>
      <button class="filter-btn" onclick="filterCases('pass', this)">Passed ({sum(1 for c in (run_data.get('cases') or []) if c['passed'])})</button>
      <button class="filter-btn" onclick="toggleAll(true)">Expand all</button>
      <button class="filter-btn" onclick="toggleAll(false)">Collapse all</button>
    </div>
    {cases_html}

    {footprint_section}
  </div>
  <script>
    function filterCases(mode, btn) {{
      document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
      if (btn) btn.classList.add('active');
      document.querySelectorAll('.case-card').forEach(el => {{
        const show = mode === 'all' || el.dataset.status === mode;
        el.style.display = show ? '' : 'none';
      }});
    }}
    function toggleAll(open) {{
      document.querySelectorAll('.case-card').forEach(el => {{ el.open = open; }});
    }}
  </script>
</body>
</html>"""


def render_compare_report(run_a, dir_a, run_b, dir_b, history_runs=None):
    """Generates a self-contained before-vs-after hill-climbing comparison HTML report."""
    sa, sb = run_a["summary"], run_b["summary"]
    score_d = sb["score"] - sa["score"]
    pass_d = sb["pass_rate"] - sa["pass_rate"]
    err_d = sb["tool_error_rate"] - sa["tool_error_rate"]
    lat_d = sb["latency_ms"]["case_p50"] - sa["latency_ms"]["case_p50"]
    tok_d = (sb.get("footprint") or {}).get("total_est_tokens", 0) - (sa.get("footprint") or {}).get("total_est_tokens", 0)

    if score_d > 0.5 and pass_d >= 0:
        verdict_cls, verdict_txt = "keep", f"KEEP CANDIDATE: score +{score_d:.1f} pts ({sa['score']} -> {sb['score']})"
    elif score_d < -0.5 or pass_d < 0:
        verdict_cls, verdict_txt = "revert", f"REVERT CANDIDATE: score {score_d:.1f} pts ({sa['score']} -> {sb['score']})"
    elif err_d < -0.5 or tok_d < -50 or lat_d < -250:
        verdict_cls, verdict_txt = "keep", "KEEP CANDIDATE: held score while improving error rate, latency, or footprint"
    else:
        verdict_cls, verdict_txt = "mixed", f"FLAT / MIXED: score delta {score_d:+.1f} pts"

    cases_a = {c["id"]: c for c in run_a.get("cases") or []}
    cases_b = {c["id"]: c for c in run_b.get("cases") or []}
    all_ids = list(dict.fromkeys([*cases_a.keys(), *cases_b.keys()]))

    case_rows = []
    shot_diffs = []
    for cid in all_ids:
        ca = cases_a.get(cid)
        cb = cases_b.get(cid)
        name = (cb or ca)["name"]
        sc_a = ca["score"] if ca else 0.0
        sc_b = cb["score"] if cb else 0.0
        dur_a = ca["duration_ms"] if ca else 0.0
        dur_b = cb["duration_ms"] if cb else 0.0
        err_a = (ca["metrics"]["tool_errors"] if ca else 0)
        err_b = (cb["metrics"]["tool_errors"] if cb else 0)
        case_rows.append(
            f"<tr><td><strong>{_esc(name)}</strong><div style='color:var(--muted);font-family:var(--mono);font-size:11px'>{_esc(cid)}</div></td>"
            f"<td class='num'>{sc_a:.1f}</td><td class='num'>{sc_b:.1f}</td><td class='num'>{_delta_badge(sc_b - sc_a, '')}</td>"
            f"<td class='num'>{err_a} -> {err_b}</td>"
            f"<td class='num'>{dur_a:.0f} -> {dur_b:.0f}ms {_delta_badge(dur_b - dur_a, 'ms', higher_is_better=False)}</td></tr>"
        )
        img_a = _img_data_uri(ca.get("screenshot"), dir_a) if ca else None
        img_b = _img_data_uri(cb.get("screenshot"), dir_b) if cb else None
        if img_a or img_b:
            shot_diffs.append(f"""
            <div class="panel">
              <h3>{_esc(name)} ({sc_a:.1f} -> {sc_b:.1f})</h3>
              <div class="two-col">
                <div class="shot-box">
                  {'<img src="' + img_a + '"/>' if img_a else '<div style="padding:24px;color:#333">No baseline screenshot</div>'}
                  <div class="shot-caption">BEFORE · {_esc(run_a['label'])} ({sc_a:.1f})</div>
                </div>
                <div class="shot-box">
                  {'<img src="' + img_b + '"/>' if img_b else '<div style="padding:24px;color:#333">No candidate screenshot</div>'}
                  <div class="shot-caption">AFTER · {_esc(run_b['label'])} ({sc_b:.1f})</div>
                </div>
              </div>
            </div>
            """)

    all_fms = sorted(set((sa.get("failure_modes") or {}).keys()) | set((sb.get("failure_modes") or {}).keys()))
    fm_rows = "".join(
        f"<tr><td style='font-family:var(--mono)'>{_esc(fm)}</td>"
        f"<td class='num'>{(sa.get('failure_modes') or {}).get(fm, 0)}</td>"
        f"<td class='num'>{(sb.get('failure_modes') or {}).get(fm, 0)}</td>"
        f"<td class='num'>{_delta_badge((sb.get('failure_modes') or {}).get(fm, 0) - (sa.get('failure_modes') or {}).get(fm, 0), '', higher_is_better=False)}</td></tr>"
        for fm in all_fms
    ) or "<tr><td colspan='4' style='color:var(--green)'>Zero failures in both runs.</td></tr>"

    trend_html = _render_trend_svg(history_runs)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1"/>
  <title>Hill-Climb Diff · {_esc(run_a['label'])} vs {_esc(run_b['label'])}</title>
  <style>{BASE_CSS}</style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>Hill-Climbing Comparison · {_esc(run_a['label'])} vs {_esc(run_b['label'])}</h1>
        <div class="meta" style="margin-top:6px">
          <span>before={_esc(run_a['run_id'])}</span>
          <span>after={_esc(run_b['run_id'])}</span>
        </div>
      </div>
    </header>

    <div class="verdict {verdict_cls}">
      <span>{_esc(verdict_txt)}</span>
      <span style="font-family:var(--mono);font-size:12px">pass {sa['pass_rate']}% -> {sb['pass_rate']}% · err {sa['tool_error_rate']}% -> {sb['tool_error_rate']}%</span>
    </div>

    <div class="kpi-grid">
      <div class="kpi"><div class="label">Score</div><div class="val">{sb['score']}</div><div class="sub">was {sa['score']} {_delta_badge(score_d)}</div></div>
      <div class="kpi"><div class="label">Pass Rate</div><div class="val">{sb['pass_rate']}%</div><div class="sub">was {sa['pass_rate']}% {_delta_badge(pass_d, '%')}</div></div>
      <div class="kpi"><div class="label">Tool Error Rate</div><div class="val">{sb['tool_error_rate']}%</div><div class="sub">was {sa['tool_error_rate']}% {_delta_badge(err_d, '%', higher_is_better=False)}</div></div>
      <div class="kpi"><div class="label">Case Latency p50</div><div class="val">{sb['latency_ms']['case_p50']:.0f}ms</div><div class="sub">was {sa['latency_ms']['case_p50']:.0f}ms {_delta_badge(lat_d, 'ms', higher_is_better=False)}</div></div>
      <div class="kpi"><div class="label">Prompt + Schema</div><div class="val">~{(sb.get('footprint') or {}).get('total_est_tokens', 0)}</div><div class="sub">was ~{(sa.get('footprint') or {}).get('total_est_tokens', 0)} {_delta_badge(tok_d, ' tok', higher_is_better=False)}</div></div>
    </div>

    {trend_html}

    <div class="panel">
      <h3>Per-Case Before / After</h3>
      <table>
        <thead><tr><th>Case</th><th class="num">Before</th><th class="num">After</th><th class="num">Delta</th><th class="num">Tool Errors</th><th class="num">Latency</th></tr></thead>
        <tbody>{''.join(case_rows)}</tbody>
      </table>
    </div>

    <div class="panel">
      <h3>Failure-Mode Delta</h3>
      <table>
        <thead><tr><th>Failure Mode</th><th class="num">Before</th><th class="num">After</th><th class="num">Delta</th></tr></thead>
        <tbody>{fm_rows}</tbody>
      </table>
    </div>

    {('<h2>Rendered Excalidraw Visual Diff</h2>' + ''.join(shot_diffs)) if shot_diffs else ''}
  </div>
</body>
</html>"""
