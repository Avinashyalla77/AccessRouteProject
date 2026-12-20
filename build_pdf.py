from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
import os

pdf_path = r"C:\Users\valib\.gemini\antigravity\scratch\accessroute\AccessRoute_Project_Document.pdf"
doc = SimpleDocTemplate(
    pdf_path,
    pagesize=letter,
    rightMargin=40, leftMargin=40,
    topMargin=40, bottomMargin=40
)

styles = getSampleStyleSheet()
primary = colors.HexColor("#1D4ED8")
dark = colors.HexColor("#0F172A")
gray = colors.HexColor("#64748B")

title_style = ParagraphStyle(
    'DocTitle',
    parent=styles['Normal'],
    fontName='Helvetica-Bold',
    fontSize=20,
    leading=24,
    textColor=primary,
    spaceAfter=4
)

subtitle_style = ParagraphStyle(
    'DocSubTitle',
    parent=styles['Normal'],
    fontName='Helvetica',
    fontSize=11,
    leading=15,
    textColor=gray,
    spaceAfter=12
)

h1_style = ParagraphStyle(
    'H1',
    parent=styles['Normal'],
    fontName='Helvetica-Bold',
    fontSize=13,
    leading=17,
    textColor=dark,
    spaceBefore=14,
    spaceAfter=6
)

h2_style = ParagraphStyle(
    'H2',
    parent=styles['Normal'],
    fontName='Helvetica-Bold',
    fontSize=10.5,
    leading=14,
    textColor=primary,
    spaceBefore=8,
    spaceAfter=4
)

body_style = ParagraphStyle(
    'Body',
    parent=styles['Normal'],
    fontName='Helvetica',
    fontSize=9.5,
    leading=13.5,
    textColor=colors.HexColor("#334155"),
    spaceAfter=6
)

bullet_style = ParagraphStyle(
    'Bullet',
    parent=body_style,
    leftIndent=14,
    spaceAfter=3
)

story = []

# Title & Metadata
story.append(Paragraph("AccessRoute — Project Documentation", title_style))
story.append(Paragraph("Accessible Navigation System That Reacts to Real-World Temporary Barriers", subtitle_style))
story.append(Paragraph("<b>Theme:</b> AI for Bharat &bull; Smart Infrastructure &bull; Open Innovation | <b>HackWithAditya 2026</b>", body_style))
story.append(HRFlowable(width="100%", thickness=1.5, color=primary, spaceBefore=4, spaceAfter=10))

# 1. Executive Summary & Problem
story.append(Paragraph("1. Executive Summary & Problem Statement", h1_style))
story.append(Paragraph("Under India's <b>Sugamya Bharat Abhiyan (Accessible India Campaign)</b>, educational institutions have added accessibility facilities like ramps and passenger lifts. However, physical facilities are only effective if they are operational when a journey is planned.", body_style))
story.append(Paragraph("<b>The Core Problem:</b> Traditional navigation tools assume facilities are perpetually functional. When a lift breaks down or a ramp undergoes maintenance, wheelchair users are guided into impassable dead-ends or hazardous stairs.", body_style))
story.append(Paragraph("<b>AccessRoute Solution:</b> AccessRoute maps a dual-floor campus network with measured slope tolerances, doorway clearances, and step-free attributes. Coupled with a real-time barrier intelligence engine, it dynamically reroutes users or enforces a <i>strict safety refusal policy</i>—never suggesting stairs when accessible paths fail.", body_style))

# 2. Target Users
story.append(Paragraph("2. Target Users", h1_style))
story.append(Paragraph("&bull; <b>Manual Wheelchair Users:</b> Independent mobility requiring step-free paths and slopes &le; 8%.", bullet_style))
story.append(Paragraph("&bull; <b>Power / Motorized Wheelchair Users:</b> Dependent on operational elevators; requires &ge; 75–80 cm doorway clearance.", bullet_style))
story.append(Paragraph("&bull; <b>Temporary Mobility Impairments:</b> Students, staff, or faculty with sports injuries, fractures, or crutches.", bullet_style))
story.append(Paragraph("&bull; <b>Campus Estate & Security Officers:</b> Facility managers tracking barrier reports and dispatching physical assist teams.", bullet_style))

# 3. Working Prototype Features
story.append(Paragraph("3. Working Prototype Architecture & Key Features", h1_style))

table_data = [
    [Paragraph("<b>Component / Feature</b>", body_style), Paragraph("<b>Implementation Details</b>", body_style)],
    [Paragraph("<b>Measured Campus Graph</b>", body_style), Paragraph("22 physical nodes across Ground & 1st Floor, connected by 24 bidirectional edges with measured distances, gradients, and doorway widths.", body_style)],
    [Paragraph("<b>Constrained Dijkstra Algorithm</b>", body_style), Paragraph("Sub-millisecond (&lt;0.5 ms) shortest-path pathfinding dynamically pruning edges that violate personal mobility constraints or carry active barriers.", body_style)],
    [Paragraph("<b>Dual-Portal Architecture</b>", body_style), Paragraph("Dedicated <b>User Navigator</b> (user.html) for students and <b>Admin Console</b> (index.html) with barrier reporting and live simulation controls.", body_style)],
    [Paragraph("<b>Real-Time Synchronization</b>", body_style), Paragraph("Zero-latency cross-tab sync via Web Storage API (localStorage); auto-reroutes user journeys instantly when an administrator blocks a facility.", body_style)],
    [Paragraph("<b>Interactive SVG Canvas</b>", body_style), Paragraph("Hardware-accelerated vector dual-floor map with room emojis, elevated glowing start/destination pins, and animated route lines.", body_style)],
    [Paragraph("<b>No-Safe-Route Protocol</b>", body_style), Paragraph("Explicitly refuses to display unsafe alternatives (like stairs); triggers an emergency safety modal with campus mobility helpline numbers.", body_style)],
    [Paragraph("<b>Mobile QR Code Access</b>", body_style), Paragraph("Zero-install QR onboarding (qr.html) allowing mobile users on campus Wi-Fi to navigate directly from smartphone browsers.", body_style)]
]

t = Table(table_data, colWidths=[160, 370])
t.setStyle(TableStyle([
    ('BACKGROUND', (0,0), (-1,0), colors.HexColor("#F1F5F9")),
    ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor("#CBD5E1")),
    ('VALIGN', (0,0), (-1,-1), 'TOP'),
    ('TOPPADDING', (0,0), (-1,-1), 4),
    ('BOTTOMPADDING', (0,0), (-1,-1), 4),
]))
story.append(t)
story.append(Spacer(1, 6))

# 4. Live Hackathon Scenarios
story.append(Paragraph("4. Live Evaluator Demonstration Scenarios", h1_style))
story.append(Paragraph("<b>Scenario 1 (Normal Operations):</b> Main Gate &rarr; Seminar Hall routes via Passenger Lift (113 m, ~2 min step-free).", bullet_style))
story.append(Paragraph("<b>Scenario 2 (Lift Failure):</b> Admin marks Passenger Lift broken; system immediately auto-reroutes via Outdoor Ramp (8% slope, 154 m).", bullet_style))
story.append(Paragraph("<b>Scenario 3 (All Routes Blocked):</b> Admin blocks Outdoor Ramp; Safety Refusal Modal triggers, refusing stairs and providing helpline contacts.", bullet_style))

# 5. Technical Specifications & Limitations
story.append(Paragraph("5. Technical Specifications & Limitations", h1_style))
story.append(Paragraph("<b>Tech Stack:</b> HTML5, CSS3, SVG 2.0, Vanilla JavaScript ES6+, Python 3 (ReportLab, QRCode). Zero external framework dependencies; payload &lt; 150 KB.", body_style))
story.append(Paragraph("<b>Known Prototype Limitations:</b> Single building block testbed (IIT Delhi Block VI); manual barrier toggling; local Wi-Fi synchronization.", body_style))
story.append(Paragraph("<b>Future Roadmap:</b> IoT current-monitoring sensors on elevators, BLE indoor beacon trilateration, and nationwide deployment.", body_style))

story.append(Spacer(1, 10))
story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#CBD5E1"), spaceBefore=6, spaceAfter=8))
story.append(Paragraph("AccessRoute Prototype &bull; Repository: https://github.com/Avinashyalla77/AccessRoute &bull; File Size: &lt; 100 KB", subtitle_style))

doc.build(story)
print("PDF generated successfully at", pdf_path)
