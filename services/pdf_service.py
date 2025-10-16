"""
services/pdf_service.py
-----------------------
Simple, self-contained PDF generator for daily summaries.

Uses ReportLab (pure Python) to avoid system dependencies.
`render_summary_pdf(rows)` returns raw PDF bytes.
"""

from __future__ import annotations
from typing import Iterable, Tuple
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle, SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet

def render_summary_pdf(rows: Iterable[Tuple]) -> bytes:
    """
    Build a PDF document from SQL rows.
    rows: iterable of tuples (date, total_orders, total_revenue, most_popular_pizza, total_driver_commission)
    """
    buf: list[bytes] = []
    class _Buf(list):
        def write(self, b): self.append(b)  # reportlab expects a file-like write()
    out = _Buf()

    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=40, bottomMargin=36)
    styles = getSampleStyleSheet()
    story = []

    title = Paragraph("Little Joe's - Daily Summaries", styles["Title"])
    subtitle = Paragraph("Generated from Mongo aggregation -> Azure SQL", styles["Normal"])
    story += [title, Spacer(1, 6), subtitle, Spacer(1, 18)]

    data = [["Date", "Total Orders", "Total Revenue ($)", "Most Popular Pizza", "Driver Commission ($)"]]
    for d, o, r, p, c in rows:
        data.append([str(d), int(o), f"{float(r):.2f}", p, f"{float(c):.2f}"])

    table = Table(data, colWidths=[90, 90, 110, 160, 130])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#192042")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.whitesmoke),
        ("ALIGN", (1,1), (-1,-1), "CENTER"),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTSIZE", (0,0), (-1,0), 11),
        ("GRID", (0,0), (-1,-1), 0.25, colors.HexColor("#2b335f")),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.HexColor("#0f1326"), colors.HexColor("#151a2d")]),
        ("TEXTCOLOR", (0,1), (-1,-1), colors.HexColor("#e8ecff")),
        ("LEFTPADDING", (0,0), (-1,-1), 8),
        ("RIGHTPADDING", (0,0), (-1,-1), 8),
        ("TOPPADDING", (0,0), (-1,-1), 6),
        ("BOTTOMPADDING", (0,0), (-1,-1), 6),
    ]))
    story.append(table)

    doc.build(story)
    return b"".join(out)
