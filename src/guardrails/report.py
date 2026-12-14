"""One-page static HTML report and a PNG summary for email."""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # no display needed
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

from guardrails.checks import REGISTRY, STANDARD_CHECK  # noqa: E402
from guardrails.checks.base import month_name  # noqa: E402
from guardrails.models import BLOCK, PASS, SKIPPED, WARN, CheckResult  # noqa: E402

COLORS = {  # (fill, text)
    PASS: ("#E7F4EC", "#1E6B43"),
    WARN: ("#FFF3DC", "#8A5300"),
    BLOCK: ("#FCE6E4", "#A1261B"),
    SKIPPED: ("#F1F2F4", "#7A808A"),
}
CELL_TEXT = {PASS: "✓", WARN: "WARN", BLOCK: "BLOCK", SKIPPED: "–"}
INK, MUTED, LINE = "#1F2933", "#5F6B7A", "#E3E6EA"


def _short(month: str) -> str:
    return month_name(month)[:3]


def overall_status(results: list[CheckResult]) -> str:
    """BLOCK if any check blocked, WARN if any warned, else PASS."""
    statuses = {r.status for r in results}
    for status in (BLOCK, WARN):
        if status in statuses:
            return status
    return PASS


def _headline_text(results: list[CheckResult]) -> tuple[str, str]:
    status = overall_status(results)
    blocked = sorted({r.month for r in results if r.status == BLOCK})
    warned = sorted({r.month for r in results if r.status == WARN} - set(blocked))
    if status == BLOCK:
        title = "Submission blocked"
        detail = (f"{len(blocked)} of {len({r.month for r in results})} months need a fix before they can be submitted: "
                  + ", ".join(month_name(m) for m in blocked) + ".")
        if warned:
            detail += f" {len(warned)} more need a review: " + ", ".join(month_name(m) for m in warned) + "."
    elif status == WARN:
        title = "Ready after review"
        detail = "No blocking issues. These months need a named reviewer's sign-off: " + \
                 ", ".join(month_name(m) for m in warned) + "."
    else:
        title = "Ready to submit"
        detail = "Every check passed for every month."
    return title, detail


def _grid_rows(results: list[CheckResult], months: list[str]) -> str:
    lookup = {(r.check, r.month): r for r in results}
    rows = []
    for name, (_, label) in REGISTRY.items():
        cells = []
        for month in months:
            r = lookup.get((name, month))
            status = r.status if r else SKIPPED
            fill, text = COLORS[status]
            tip = escape(r.message) if r else ""
            cells.append(f'<td title="{tip}" style="background:{fill};color:{text}">{CELL_TEXT[status]}</td>')
        tag = ' <span class="tag">standard</span>' if name == "row_count_reconciliation" else ""
        rows.append(f"<tr><th scope=\"row\">{escape(label)}{tag}</th>{''.join(cells)}</tr>")
    return "\n".join(rows)


def _findings(results: list[CheckResult]) -> str:
    items = [r for r in results if r.failed]
    if not items:
        return "<p class=\"muted\">Nothing needs attention.</p>"
    items.sort(key=lambda r: (r.month, r.status != BLOCK))
    out = []
    for r in items:
        fill, text = COLORS[r.status]
        label = REGISTRY[r.check][1]
        out.append(
            f'<li><span class="pill" style="background:{fill};color:{text}">{r.status}</span>'
            f'<div><div class="finding-head">{month_name(r.month)} · {escape(label)}</div>'
            f'<div>{escape(r.message)}</div></div></li>')
    return "<ul class=\"findings\">" + "\n".join(out) + "</ul>"


def _score_cards(score: dict[str, Any]) -> str:
    n = score["planted_defects"]
    if n == 0:
        return ""
    cards = [
        (f"{score['row_count_only_caught']} of {n}", "defects caught by row-count checks alone"),
        (f"{score['guardrails_caught']} of {n}", "defects caught by layered guardrails"),
        (str(len(score["false_alarms"])), "false alarms on normal months"),
    ]
    return '<div class="cards">' + "".join(
        f'<div class="card"><div class="big">{v}</div><div class="muted">{escape(t)}</div></div>' for v, t in cards
    ) + "</div>"


def _missed_note(score: dict[str, Any]) -> str:
    """Call out any planted defect the standard row-count check let through."""
    missed = [d for d in score.get("defects", []) if STANDARD_CHECK not in d["caught_by"]]
    if not missed:
        return ""
    names = ", ".join(month_name(d["month"]) for d in missed)
    return (f'<p class="note"><b>Why layers matter:</b> in {escape(names)}, every row and every dollar matched the '
            "source system, so the standard row-count check passed. The numbers looked right, but their meaning had "
            "changed. Only the eligibility mix checks caught it.</p>")


def render_html(results: list[CheckResult], months: list[str], score: dict[str, Any], run_meta: dict[str, Any]) -> str:
    """Build the complete report as a single HTML string (inline CSS, no external files)."""
    title, detail = _headline_text(results)
    status = overall_status(results)
    fill, text = COLORS[status]
    header_cells = "".join(f"<th scope=\"col\">{_short(m)}</th>" for m in months)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Medicaid Reporting Guardrails - run report</title>
<style>
  body {{ font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; color:{INK};
         margin:0; background:#FAFBFC; line-height:1.5; }}
  main {{ max-width: 1040px; margin: 0 auto; padding: 32px 24px 48px; }}
  .eyebrow {{ font-size:12px; letter-spacing:.08em; text-transform:uppercase; color:{MUTED}; }}
  h1 {{ font-size:26px; margin:4px 0 4px; }}
  h2 {{ font-size:17px; margin:32px 0 12px; }}
  .muted {{ color:{MUTED}; font-size:14px; }}
  .banner {{ border-radius:10px; padding:18px 20px; margin-top:20px; background:{fill}; color:{text}; }}
  .banner strong {{ font-size:20px; display:block; }}
  .cards {{ display:grid; grid-template-columns:repeat(3,1fr); gap:12px; margin-top:16px; }}
  .card {{ background:#fff; border:1px solid {LINE}; border-radius:10px; padding:14px 16px; }}
  .big {{ font-size:28px; font-weight:650; }}
  .note {{ font-size:14px; margin-top:12px; }}
  table {{ border-collapse:separate; border-spacing:3px; width:100%; background:#fff;
           border:1px solid {LINE}; border-radius:10px; padding:8px; table-layout:fixed; }}
  thead th:first-child {{ width:210px; }}
  th, td {{ font-size:12.5px; text-align:center; padding:7px 4px; }}
  thead th {{ color:{MUTED}; font-weight:600; }}
  tbody th {{ text-align:left; font-weight:600; white-space:nowrap; padding-right:10px; }}
  td {{ border-radius:5px; font-weight:650; }}
  .tag {{ font-size:10.5px; color:{MUTED}; border:1px solid {LINE}; border-radius:4px; padding:0 4px; font-weight:500; }}
  .findings {{ list-style:none; padding:0; margin:0; }}
  .findings li {{ display:flex; gap:12px; align-items:flex-start; background:#fff; border:1px solid {LINE};
                  border-radius:10px; padding:12px 14px; margin-bottom:8px; font-size:14px; }}
  .pill {{ font-size:11px; font-weight:700; border-radius:999px; padding:2px 9px; flex:0 0 auto; margin-top:2px; }}
  .finding-head {{ font-weight:600; }}
  footer {{ margin-top:32px; font-size:12.5px; color:{MUTED}; border-top:1px solid {LINE}; padding-top:14px; }}
  @media (max-width:700px) {{ .cards {{ grid-template-columns:1fr; }} table {{ font-size:11px; }} }}
</style></head>
<body><main>
  <div class="eyebrow">Synthetic data · Monthly submission guardrails</div>
  <h1>Medicaid Reporting Guardrails</h1>
  <div class="muted">Can leaders trust these numbers before they are submitted? Run {escape(run_meta['run_id'])} ·
    {escape(run_meta['timestamp'])} · config {escape(run_meta['config_hash'])}</div>

  <div class="banner"><strong>{escape(title)}</strong>{escape(detail)}</div>
  {_score_cards(score)}
  {_missed_note(score)}

  <h2>Check results by month</h2>
  <table><thead><tr><th></th>{header_cells}</tr></thead><tbody>
  {_grid_rows(results, months)}
  </tbody></table>
  <p class="muted"><b>BLOCK</b>: stop, fix the cause, rerun. <b>WARN</b>: a named person reviews and signs off
  before submission. <b>–</b>: not evaluated (for example, the first month has nothing earlier to compare with).
  Hover over a cell for details.</p>

  <h2>What needs attention</h2>
  {_findings(results)}

  <footer>All data in this report is synthetic and fabricated for demonstration. It does not describe any real
  person, provider or agency. Full detail for every check is in the audit log for this run
  ({escape(run_meta['audit_log'])}); what to do for each check is in docs/RUNBOOK.md.</footer>
</main></body></html>
"""


def render_png(results: list[CheckResult], months: list[str], score: dict[str, Any], path: Path) -> None:
    """A compact image of the headline and the grid, sized to embed in an email or README."""
    lookup = {(r.check, r.month): r.status for r in results}
    title, detail = _headline_text(results)
    status = overall_status(results)
    n_rows, n_cols = len(REGISTRY), len(months)

    fig = plt.figure(figsize=(11, 5.6), dpi=150)
    fig.patch.set_facecolor("white")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 110)
    ax.set_ylim(0, 56)
    ax.axis("off")

    ax.text(3, 52.5, "SYNTHETIC DATA · MONTHLY SUBMISSION GUARDRAILS", fontsize=8, color=MUTED)
    ax.text(3, 48.8, "Medicaid Reporting Guardrails", fontsize=17, fontweight="bold", color=INK)
    fill, text = COLORS[status]
    ax.add_patch(FancyBboxPatch((3, 40.5), 104, 5.6, boxstyle="round,pad=0,rounding_size=1.2", fc=fill, ec="none"))
    ax.text(4.5, 43.3, title + "  ", fontsize=11.5, fontweight="bold", color=text, va="center")
    ax.text(4.5 + len(title) * 1.15 + 2, 43.3, detail, fontsize=8.6, color=text, va="center")

    if score["planted_defects"]:
        n = score["planted_defects"]
        cards = [(f"{score['row_count_only_caught']} of {n}", "caught by row-count checks alone"),
                 (f"{score['guardrails_caught']} of {n}", "caught by layered guardrails"),
                 (str(len(score["false_alarms"])), "false alarms on normal months")]
        for i, (big, small) in enumerate(cards):
            x = 3 + i * 35
            ax.add_patch(FancyBboxPatch((x, 32), 33.5, 6.6, boxstyle="round,pad=0,rounding_size=1.2",
                                        fc="white", ec=LINE))
            ax.text(x + 1.5, 35.4, big, fontsize=15, fontweight="bold", color=INK, va="center")
            ax.text(x + 3 + 1.25 * len(big), 35.4, small, fontsize=8.4, color=MUTED, va="center")

    label_w, left, top, cell_w, cell_h = 26, 3, 28.3, 6.4, 3.5
    for j, month in enumerate(months):
        ax.text(left + label_w + j * cell_w + cell_w / 2, top + 1.2, _short(month), fontsize=8, color=MUTED, ha="center")
    for i, (name, (_, label)) in enumerate(REGISTRY.items()):
        y = top - (i + 1) * cell_h
        ax.text(left, y + cell_h / 2, label, fontsize=8.4, color=INK, va="center", fontweight="bold")
        for j, month in enumerate(months):
            s = lookup.get((name, month), SKIPPED)
            f, t = COLORS[s]
            x = left + label_w + j * cell_w
            ax.add_patch(FancyBboxPatch((x + 0.3, y + 0.3), cell_w - 0.6, cell_h - 0.6,
                                        boxstyle="round,pad=0,rounding_size=0.6", fc=f, ec="none"))
            ax.text(x + cell_w / 2, y + cell_h / 2, CELL_TEXT[s].replace("✓", "OK"), fontsize=7,
                    color=t, ha="center", va="center", fontweight="bold")
    missed = [d for d in score["defects"] if STANDARD_CHECK not in d["caught_by"] and d["caught_by"]]
    if missed:
        names = ", ".join(month_name(d["month"]).split()[0] for d in missed)
        ax.text(3, 3.2, f"{names}: every row and dollar matched the source, so the row-count check passed. "
                        "Only the eligibility mix checks caught it.", fontsize=8.2, color=INK, style="italic")
    ax.text(3, 0.6, "All data is synthetic. BLOCK = fix before submitting · WARN = reviewer sign-off · – = not evaluated.",
            fontsize=7.5, color=MUTED)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def write_reports(results: list[CheckResult], months: list[str], score: dict[str, Any],
                  run_meta: dict[str, Any], output_dir: Path) -> tuple[Path, Path]:
    """Write guardrail_report.html and guardrail_summary.png into output_dir."""
    html_path = output_dir / "guardrail_report.html"
    png_path = output_dir / "guardrail_summary.png"
    html_path.write_text(render_html(results, months, score, run_meta))
    render_png(results, months, score, png_path)
    return html_path, png_path
