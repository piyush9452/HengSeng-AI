"""PDF export of an exchange report (ReportLab, Latin text only)."""
from __future__ import annotations

import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY = colors.HexColor("#0B1220")
BLUE = colors.HexColor("#3B82F6")


def _f(v, fmt="{:+.2f}"):
    return "-" if v is None else fmt.format(v)


def _table(rows: list[list], widths: list[float]) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
    ]))
    return t


def render_pdf(rep: dict) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm,
                            title=f"HengSeng AI - {rep['exchange']} report")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], textColor=NAVY, fontSize=18)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=BLUE, fontSize=12, spaceBefore=8)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9, leading=12)
    warn = ParagraphStyle("w", parent=body, textColor=colors.HexColor("#B45309"))
    story = [Paragraph(f"HengSeng AI &mdash; {rep['exchange']} Intelligence Report", h1),
             Paragraph(f"Generated {rep['generated_at'][:19]} UTC &middot; window {rep['window_hours']}h &middot; "
                       f"dataset <b>{rep['dataset']}</b>", body)]
    if rep["dataset"] == "demo":
        story.append(Paragraph("SAMPLE DATA: this report was generated from synthetic demo data and does not "
                               "describe real market activity.", warn))
    story.append(Paragraph("Research output only. Sentiment and predictions are statistical estimates, not "
                           "investment advice.", warn))
    story.append(Paragraph("Executive insights", h2))
    for line in rep["insights"]:
        story.append(Paragraph(f"&bull; {line}", body))

    story.append(Paragraph("Asset overview", h2))
    rows = [["Ticker", "Name", "Price", "Chg %", "Mentions", "Overall", "Social (EW)", "News", "Direction",
             "Pred. close", "Pred. %", "Model", "Conf."]]
    for a in rep["assets"]:
        p = a["prediction"] or {}
        rows.append([a["ticker"], a["name"], _f(a["price"], "{:,.2f}"), _f(a["change_pct"], "{:+.2f}"),
                     a["mentions"], _f(a["overall_sentiment"]), _f(a["engagement_weighted_sentiment"]),
                     _f(a["news_sentiment"]), a["direction"] or "-", _f(p.get("predicted_close"), "{:,.2f}"),
                     _f((p.get("predicted_return") or 0) * 100 if p else None, "{:+.2f}"), p.get("model", "-"),
                     _f(p.get("confidence"), "{:.0%}")])
    story.append(_table(rows, [22 * mm, 42 * mm] + [19 * mm] * 11))

    story.append(Paragraph("Rankings", h2))
    rk = rep["rankings"]
    names = [("mention_volume", "Mentions"), ("overall_sentiment", "Sentiment"), ("bullish_momentum", "Bull mom."),
             ("bearish_momentum", "Bear mom."), ("news_sentiment", "News"), ("predicted_change", "Pred. chg")]
    rows = [["#"] + [n for _, n in names]]
    for i in range(5):
        rows.append([i + 1] + [(rk[k][i]["ticker"] if i < len(rk[k]) else "-") for k, _ in names])
    story.append(_table(rows, [10 * mm] + [38 * mm] * 6))

    story.append(Paragraph("Model performance (test block, walk-forward)", h2))
    rows = [["Ticker", "Model", "Selected", "MAE", "RMSE", "MAPE %", "Dir. acc.", "Skill vs baseline"]]
    for m in rep["model_summary"]:
        t = m["metrics"].get("test", {})
        rows.append([m["ticker"], m["model"], "yes" if m["selected"] else "", _f(t.get("mae"), "{:,.3f}"),
                     _f(t.get("rmse"), "{:,.3f}"), _f(t.get("mape"), "{:.2f}"),
                     _f(t.get("directional_accuracy"), "{:.1%}"), _f(t.get("mae_skill_vs_baseline"), "{:+.2%}")])
    story.append(_table(rows, [26 * mm, 30 * mm, 18 * mm] + [28 * mm] * 5))
    if rep["anomalies"]:
        story.append(Paragraph("Anomalies", h2))
        for a in rep["anomalies"]:
            story.append(Paragraph(f"&bull; {a['message']}", body))
    story.append(Spacer(1, 6))
    doc.build(story)
    return buf.getvalue()
