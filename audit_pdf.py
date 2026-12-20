"""
AccessRoute ReportLab Management Audit PDF Generator (R3)
Generates a multi-section Sugamya Bharat Abhiyan Accessibility Audit Report
covering all 5 buildings, 10 checklist items per building, active barriers,
and route usage analytics.
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import db


def generate_audit_pdf_bytes(
    *,
    generated_by: str = "Campus Admin",
    db_path: Optional[Path] = None,
) -> bytes:
    """Renders the campus accessibility audit report to PDF bytes in memory."""
    buildings = db.list_buildings_with_audits(db_path=db_path)
    analytics = db.get_analytics_summary(db_path=db_path)
    campus = db.get_campus_payload(db_path=db_path)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="AccessRoute Sugamya Bharat Accessibility Audit Report",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "AuditTitle",
        parent=styles["Heading1"],
        fontSize=17,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "AuditSub",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    h2_style = ParagraphStyle(
        "AuditH2",
        parent=styles["Heading2"],
        fontSize=12.5,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=10,
        spaceAfter=6,
    )
    cell_style = ParagraphStyle("AuditCell", parent=styles["Normal"], fontSize=8.5, leading=11)

    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    elements: List[Any] = [
        Paragraph("AccessRoute Campus Accessibility Audit Report", title_style),
        Paragraph(
            f"Sugamya Bharat Abhiyan Compliance Summary | Generated: {now_str} | By: {generated_by}",
            subtitle_style,
        ),
    ]

    # Executive Summary KPI Table
    wc_barriers = campus.get("wheelchairBarriers", [])
    blind_barriers = campus.get("blindBarriers", [])
    summary_data = [
        ["Surveyed Buildings", "Avg Audit Score", "Active WC Barriers", "Routed Trips", "Lift-Assisted Trips"],
        [
            str(len(buildings)),
            f"{analytics.get('averageBuildingScore', 0)}%",
            str(len(wc_barriers)),
            str(analytics.get("totalRoutedTrips", 0)),
            str(analytics.get("liftAssistedTrips", 0)),
        ],
    ]
    summary_tbl = Table(summary_data, colWidths=[35 * mm] * 5)
    summary_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F1F5F9")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    elements.extend([summary_tbl, Spacer(1, 8)])

    # Building Scores Overview
    elements.append(Paragraph("1. Building Accessibility Scores (10 Sugamya Bharat Indicators)", h2_style))
    bldg_rows = [["Code", "Building Name", "Score", "Pass / Partial / Fail", "Compliance Grade"]]
    for b in buildings:
        bldg_rows.append([
            b["code"],
            Paragraph(b["name"], cell_style),
            f"{b['score']}%",
            f"{b['passCount']} / {b['partialCount']} / {b['failCount']}",
            Paragraph(b["grade"], cell_style),
        ])
    bldg_tbl = Table(bldg_rows, colWidths=[18 * mm, 66 * mm, 18 * mm, 34 * mm, 42 * mm])
    bldg_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    elements.extend([bldg_tbl, Spacer(1, 8)])

    # Detailed Checklist Gaps (Partial or Fail items across buildings)
    elements.append(Paragraph("2. Detailed Sugamya Bharat Checklist Findings (Action Items)", h2_style))
    gap_rows = [["Building", "Item", "Status", "Survey Note"]]
    for b in buildings:
        for item in b.get("checklist", []):
            if item["status"] != "pass":
                gap_rows.append([
                    b["code"],
                    Paragraph(f"#{item['item_number']} {item['title']}", cell_style),
                    item["status"].upper(),
                    Paragraph(item.get("notes") or "-", cell_style),
                ])
    if len(gap_rows) == 1:
        gap_rows.append(["ALL", "All 50 indicators passed across 5 buildings.", "PASS", "No remediation needed."])
    gap_tbl = Table(gap_rows, colWidths=[20 * mm, 68 * mm, 22 * mm, 68 * mm])
    gap_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FFFBEB")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    elements.extend([gap_tbl, Spacer(1, 8)])

    # Active Temporary Barriers
    elements.append(Paragraph("3. Active Wheelchair Barriers & 24h Expiry Schedule", h2_style))
    bar_rows = [["Segment", "Reason", "Reported By", "Status", "Expires At"]]
    for br in wc_barriers[:15]:
        bar_rows.append([
            br.get("edgeId", ""),
            br.get("reason", ""),
            Paragraph(br.get("reportedBy", ""), cell_style),
            br.get("verificationStatus", "Verified"),
            (br.get("expiresAt") or "Manual")[:19].replace("T", " "),
        ])
    if len(bar_rows) == 1:
        bar_rows.append(["None", "All wheelchair segments operational", "-", "Clear", "-"])
    bar_tbl = Table(bar_rows, colWidths=[22 * mm, 32 * mm, 44 * mm, 34 * mm, 46 * mm])
    bar_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#991B1B")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    elements.extend([bar_tbl, Spacer(1, 8)])

    # Route Usage Analytics
    elements.append(Paragraph("4. Most-Used Accessible Paths Analytics", h2_style))
    top_paths = analytics.get("topPaths", [])
    ana_rows = [["Origin", "Destination", "Mode", "Trips", "Avg Distance"]]
    for tp in top_paths:
        ana_rows.append([
            Paragraph(tp["sourceName"], cell_style),
            Paragraph(tp["destinationName"], cell_style),
            tp["mode"],
            str(tp["tripCount"]),
            f"{tp['avgDistance']} m",
        ])
    if len(ana_rows) == 1:
        ana_rows.append(["No trips recorded yet", "-", "-", "0", "-"])
    ana_tbl = Table(ana_rows, colWidths=[56 * mm, 56 * mm, 24 * mm, 18 * mm, 24 * mm])
    ana_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#065F46")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    elements.append(ana_tbl)

    if blind_barriers:
        elements.extend([
            Spacer(1, 6),
            Paragraph(
                f"Note: {len(blind_barriers)} isolated Blind Navigation hazard(s) remain tracked separately from Wheelchair paths.",
                subtitle_style,
            ),
        ])

    doc.build(elements)
    return buf.getvalue()
