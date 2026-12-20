"""
AccessRoute Unified SQLite Database Layer (Phase-2 Complete)
Supports:
  - 5-Building Surveyed Campus Graph (ramps, lifts, steps, kerbs, slopes, indoor-outdoor transitions)
  - Optimal A* (A-Star) Accessible Routing for Wheelchair & Blind Navigation (isolated layers)
  - R2 Barrier Reporting with Photo Evidence, 24h Auto-Expiry, Confirmation & Staff Notifications
  - R3 Facility Verification, 10-Item Sugamya Bharat Building Audits & Route Usage Analytics
  - R4 RBAC User Directory (bcrypt) & Immutable Audit Trail
"""

from __future__ import annotations

import heapq
import json
import math
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import auth

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "accessroute.db"

REPORTABLE_BLIND_CATEGORIES = {"pit-hole", "rock-debris", "water-spill"}
VALID_BARRIER_SCOPES = ("wheelchair", "blind")
VALID_WHEELCHAIR_REPORT_REASONS = {
    "out-of-service",
    "construction",
    "blocked",
    "maintenance",
    "kerb-blocked",
    "water-spill",
    "slope-damage",
    "other",
}

SUGAMYA_BHARAT_ITEMS: List[Tuple[int, str, str, str]] = [
    (1, "sb-entrance", "Accessible Entrance & Threshold", "Step-free main entry with minimum 90 cm clear door opening and level landing."),
    (2, "sb-ramp", "Compliant Ramp Gradient (1:12)", "Ramp gradient <= 8.3% (1:12), minimum 150 cm width, and non-slip surface."),
    (3, "sb-handrails", "Continuous Dual-Height Handrails", "Bilateral continuous handrails (76 cm & 90 cm height) on ramps and staircases."),
    (4, "sb-lift", "Accessible Passenger Lift", "Step-free cabin >= 110x140 cm, Braille keypad, audio floor cues, and lowered controls."),
    (5, "sb-tactile", "Tactile Ground Surface Indicators", "Continuous guiding blocks along corridors and warning blocks before kerbs/stairs."),
    (6, "sb-kerbs", "Dropped Kerbs & Curb Cuts", "Flush dropped kerbs (<= 1:12 flare) at all indoor-outdoor walkway transitions."),
    (7, "sb-washroom", "Accessible Unisex Washroom", "Ground/first floor accessible washroom with >= 90 cm outward door & grab bars."),
    (8, "sb-signage", "High-Contrast Braille Signage", "High-contrast tactile & Braille room/direction signage mounted at 120-150 cm height."),
    (9, "sb-corridor", "Obstacle-Free Wide Corridors", "Minimum 150 cm unobstructed corridor width with 150x150 cm wheelchair turning space."),
    (10, "sb-emergency", "Visual & Audible Emergency Evac", "Audio-visual fire strobes, accessible emergency call buttons, and refuge zone."),
]

SEED_BUILDINGS: List[Tuple[str, str, str, str, int, str, str]] = [
    ("bldg-academic",   "Block A: Main Academic Block",          "BLDG-A", "🏛️", 2, "Core classrooms, Main Gate entry, Passenger Lift, Outdoor 8% Ramp & Admin Wing.", "AccessRoute Survey Team"),
    ("bldg-library",    "Block B: Central Library Complex",      "BLDG-B", "📚", 2, "Central Library, dropped kerb approach, dedicated Library Lift & 1F Reading Hall.", "AccessRoute Survey Team"),
    ("bldg-labs",       "Block C: Science & Seminar Wing",       "BLDG-C", "🔬", 2, "Computer Lab 201, Electronics Lab 202 (75 cm tight door), Seminar Hall & Innovation Studio.", "AccessRoute Survey Team"),
    ("bldg-union",      "Block D: Student Union & Cafeteria",    "BLDG-D", "☕", 1, "Cafeteria (120 cm doors), Side Entrance, Student Union Plaza kerb & Medical Health Bay.", "AccessRoute Survey Team"),
    ("bldg-auditorium", "Block E: Auditorium & Hostel Annex",    "BLDG-E", "🎭", 2, "Main Auditorium with 1:12 ramp, covered outdoor walkway, Hostel Lift & 1F Study Room.", "AccessRoute Survey Team"),
]

# Preserves all original 22 node IDs & coordinates + expands to 5 surveyed buildings
SEED_NODES: List[Tuple[str, str, int, float, float, str, str, str, str]] = [
    # Building A: Main Academic Block
    ("main-gate",     "Main Gate",              0, 120, 510, "entrance", "🏛️", "Main accessible entrance with tactile guiding strip leading north.", "bldg-academic"),
    ("gf-corridor-s", "South Corridor",         0, 230, 430, "junction", "◉",  "Four-way ground corridor junction connecting Main Gate, Cafeteria, Side Entrance, and Ramp.", "bldg-academic"),
    ("gf-corridor-c", "Central Lobby",          0, 230, 310, "junction", "◉",  "Central indoor lobby with doors to Classrooms and Library ramp.", "bldg-academic"),
    ("gf-corridor-n", "North Corridor",         0, 230, 190, "junction", "◉",  "North ground junction leading to Passenger Lift lobby and Main Staircase.", "bldg-academic"),
    ("classroom-101", "Classroom 101",          0, 80,  240, "room",     "📖", "Single-leaf classroom doorway (90 cm width) on left side.", "bldg-academic"),
    ("classroom-102", "Classroom 102",          0, 80,  370, "room",     "✏️", "Narrower classroom door (85 cm width) on left side.", "bldg-academic"),
    ("gf-lift",       "Lift (Ground)",          0, 170, 105, "lift",     "🛗", "Ground floor elevator lobby; audio floor announcement available inside cabin.", "bldg-academic"),
    ("gf-stairs",     "Stairs (Ground)",        0, 240, 105, "stairs",   "🪜", "Ground floor bottom of Main Staircase. Caution: steps ahead.", "bldg-academic"),
    ("gf-ramp",       "Outdoor Ramp (Ground)",  0, 370, 430, "ramp",     "♿", "Outdoor south-side 8% ramp base with bilateral handrails.", "bldg-academic"),
    ("ff-lift",       "Lift (First)",           1, 630, 105, "lift",     "🛗", "First floor elevator exit opening into North Corridor (1F).", "bldg-academic"),
    ("ff-stairs",     "Stairs (First)",         1, 700, 105, "stairs",   "🪜", "First floor top landing of Main Staircase. Tactile warning strip at edge.", "bldg-academic"),
    ("ff-ramp",       "Outdoor Ramp (First)",   1, 870, 190, "ramp",     "♿", "First floor top landing of Outdoor Ramp joining North Corridor (1F).", "bldg-academic"),
    ("ff-corridor-n", "North Corridor (1F)",    1, 710, 190, "junction", "◉",  "First floor north hallway connecting Lift, Stairs, and Ramp.", "bldg-academic"),
    ("ff-corridor-c", "Central Corridor (1F)",  1, 710, 310, "junction", "◉",  "First floor central intersection serving Computer Lab 201, Lab 202, and Seminar Hall.", "bldg-academic"),
    ("ff-corridor-s", "South Corridor (1F)",    1, 710, 430, "junction", "◉",  "First floor south hallway toward Faculty Office.", "bldg-academic"),
    ("faculty-office","Faculty Office",         1, 870, 430, "room",     "👨‍🏫", "Faculty Office entrance (80 cm doorway).", "bldg-academic"),

    # Building B: Central Library Complex
    ("library",          "Library",                0, 390,  240, "room",     "📚", "College Library entrance via short gentle 3% ramp and 100 cm door.", "bldg-library"),
    ("lib-lift-gf",      "Library Lift (GF)",      0, 405,  140, "lift",     "🛗", "Library Ground Floor Lift lobby (indoor-outdoor accessible transfer).", "bldg-library"),
    ("lib-lift-ff",      "Library Lift (1F)",      1, 995,  140, "lift",     "🛗", "Library First Floor Lift exit.", "bldg-library"),
    ("lib-reading-hall", "Library Reading Hall",   1, 1005, 245, "room",     "📖", "Accessible silent reading hall on Library 1F with 120 cm double doors.", "bldg-library"),

    # Building C: Engineering & Seminar Complex
    ("lab-201",             "Computer Lab 201",    1, 570,  240, "room",     "💻", "Computer Lab 201 with 90 cm door.", "bldg-labs"),
    ("lab-202",             "Electronics Lab 202", 1, 570,  370, "room",     "🔬", "Electronics Lab 202 has a narrower 75 cm doorway; proceed carefully.", "bldg-labs"),
    ("seminar-hall",        "Seminar Hall",        1, 870,  310, "room",     "🎓", "Double-door 120 cm entrance to the main Seminar Hall.", "bldg-labs"),
    ("labs-innovation-hub", "Innovation Studio",   1, 1005, 360, "room",     "🤖", "Science Wing Robotics & Innovation Studio with 110 cm accessible entrance.", "bldg-labs"),

    # Building D: Student Union & Cafeteria
    ("side-entrance", "Side Entrance",          0, 370, 510, "entrance", "🚪", "Side campus gate; watch for pedestrian cross-traffic near ramp entry.", "bldg-union"),
    ("cafeteria",     "Cafeteria",              0, 390, 370, "room",     "☕", "Wide 120 cm cafeteria doorway; high ambient noise at peak hours.", "bldg-union"),
    ("union-plaza",   "Student Union Plaza",    0, 370, 625, "entrance", "🌳", "Outdoor Student Union courtyard with tactile kerb crossing.", "bldg-union"),
    ("health-clinic", "Campus Health Bay",      0, 175, 625, "room",     "🏥", "Medical & first-aid center accessed via 7.5% accessible ramp.", "bldg-union"),

    # Building E: Auditorium & Accessible Hostel Annex
    ("auditorium-kerb",  "Auditorium Kerb Cut",   0, 545, 625, "junction", "♿", "Flush dropped kerb transition from Student Union Plaza to Auditorium approach.", "bldg-auditorium"),
    ("auditorium-foyer", "Main Auditorium",       0, 705, 625, "room",     "🎭", "Main Campus Auditorium served by compliant 1:12 ramp (8.3% slope).", "bldg-auditorium"),
    ("hostel-block-gf",  "Accessible Hostel Wing",0, 865, 625, "room",     "🏠", "Accessible Ground Floor Hostel reception with covered outdoor approach.", "bldg-auditorium"),
    ("hostel-lift-gf",   "Hostel Lift (GF)",      0, 995, 625, "lift",     "🛗", "Hostel Ground Floor Elevator vestibule.", "bldg-auditorium"),
    ("hostel-lift-ff",   "Hostel Lift (1F)",      1, 995, 515, "lift",     "🛗", "Hostel First Floor Elevator landing.", "bldg-auditorium"),
    ("hostel-study",     "Hostel Study Room (1F)",1, 870, 515, "room",     "🛋️", "Accessible Hostel Study & Quiet Room on First Floor.", "bldg-auditorium"),
]

# Preserves e1..e24 verbatim + adds e25..e38 across Buildings B, C, D, E (kerbs, 1:12 ramps, lifts, steps)
SEED_EDGES: List[Tuple[str, str, str, str, float, float, float, int, str, str, str]] = [
    ("e1",  "main-gate",     "gf-corridor-s",  "path",     25, 0,   200, 1, "Paved walkway",                   "Walk straight along the 200 cm wide paved walkway for 25 meters to South Corridor.",                 "Outdoor path; check for wet patches after rain."),
    ("e2",  "side-entrance", "gf-ramp",        "path",     15, 0,   200, 1, "Side path",                       "Follow the 15 meter side path straight toward the Outdoor Ramp entrance.",                           "Near service driveway; listen for approaching bicycles or vehicles."),
    ("e3",  "side-entrance", "gf-corridor-s",  "path",     30, 0,   180, 1, "Connecting path",                 "Follow the 30 meter connecting walkway from Side Entrance into South Corridor.",                    "Moderate pedestrian foot traffic."),
    ("e4",  "gf-corridor-s", "gf-corridor-c",  "corridor", 20, 0,   180, 1, "Main corridor",                   "Continue straight through the indoor Ground Floor Main Corridor for 20 meters to Central Lobby.",     "Wide indoor corridor with wall edges on both sides."),
    ("e5",  "gf-corridor-c", "gf-corridor-n",  "corridor", 18, 0,   180, 1, "Main corridor",                   "Proceed 18 meters through Main Corridor from Central Lobby to North Corridor.",                     "Indoor hallway; pillars positioned along right wall."),
    ("e6",  "gf-corridor-n", "gf-lift",        "corridor", 8,  0,   150, 1, "Lift lobby",                      "Proceed 8 meters to the Passenger Lift lobby. Tactile buttons on right jamb.",                      "Wait clear of sliding elevator doors."),
    ("e7",  "gf-corridor-n", "gf-stairs",      "corridor", 8,  0,   150, 1, "Stairwell entrance",              "Walk 8 meters to the Main Stairwell entrance.",                                                     "Caution: stairwell approach immediately ahead."),
    ("e8",  "gf-corridor-c", "classroom-101",  "door",     5,  0,   90,  1, "Door (90 cm)",                    "Approach Classroom 101 entrance door (90 cm wide, push bar) 5 meters ahead.",                        "Swing door may open outward."),
    ("e9",  "gf-corridor-c", "classroom-102",  "door",     5,  0,   85,  1, "Door (85 cm)",                    "Approach Classroom 102 doorway (85 cm wide) 5 meters from lobby.",                                  "Verify door clearance before entering."),
    ("e10", "gf-corridor-c", "library",        "door",     8,  3,   100, 1, "Ramp entry (3% slope, 100 cm)",   "Proceed 8 meters up the gentle 3% entry ramp into the College Library (100 cm entrance).",            "Gentle 3% slope with smooth threshold."),
    ("e11", "gf-corridor-s", "cafeteria",      "door",     6,  0,   120, 1, "Wide door (120 cm)",              "Proceed 6 meters through the wide 120 cm double doorway into the Cafeteria.",                       "Crowded during break hours; listen for chairs and trays."),
    ("e12", "gf-lift",       "ff-lift",        "lift",     4,  0,   100, 1, "Passenger lift (100 cm door)",    "Board Passenger Lift to First Floor. Audio announcement chimes on arrival.",                        "Do not attempt lift access if reported out of service."),
    ("e13", "gf-stairs",     "ff-stairs",      "stairs",   25, 60,  120, 0, "Staircase (not step-free)",       "Caution: Ascending Main Staircase (not step-free, 25 meters total run). Hold handrail carefully.",   "Permanent stair hazard — inaccessible for wheelchairs; high fall risk if hurried."),
    ("e14", "gf-ramp",       "ff-ramp",        "ramp",     45, 8,   150, 1, "Outdoor ramp (8% slope, 150 cm)", "Follow the 45 meter Outdoor Ramp (8% incline, handrails on both sides) up to First Floor.",         "Outdoor incline; slippery surface possible during wet weather."),
    ("e15", "ff-lift",       "ff-corridor-n",  "corridor", 10, 0,   180, 1, "Corridor from lift",              "Exit Passenger Lift and follow First Floor North Corridor for 10 meters.",                          "Flat indoor corridor."),
    ("e16", "ff-stairs",     "ff-corridor-n",  "corridor", 10, 0,   180, 1, "Corridor from stairs",            "Exit Main Staircase landing onto First Floor North Corridor for 10 meters.",                        "Tactile strip at top step."),
    ("e17", "ff-ramp",       "ff-corridor-n",  "corridor", 20, 0,   180, 1, "Corridor from ramp",              "Enter building from Outdoor Ramp landing and walk 20 meters along First Floor North Corridor.",     "Threshold mat at outdoor-to-indoor doorway."),
    ("e18", "ff-corridor-n", "ff-corridor-c",  "corridor", 18, 0,   180, 1, "First floor corridor",            "Continue 18 meters along the First Floor Corridor to Central Corridor intersection.",               "Flat wide corridor."),
    ("e19", "ff-corridor-c", "ff-corridor-s",  "corridor", 18, 0,   180, 1, "First floor corridor",            "Proceed 18 meters south along the First Floor Corridor to South Corridor (1F).",                    "Keep cane tracking wall guide."),
    ("e20", "ff-corridor-c", "lab-201",        "door",     5,  0,   90,  1, "Door (90 cm)",                    "Walk 5 meters through the 90 cm doorway into Computer Lab 201.",                                    "Quiet lab doorway."),
    ("e21", "ff-corridor-c", "lab-202",        "door",     5,  0,   75,  1, "Narrow door (75 cm)",             "Approach Electronics Lab 202 narrow 75 cm entrance 5 meters ahead.",                                "Tight doorway clearance; bags sometimes placed near entrance."),
    ("e22", "ff-corridor-c", "seminar-hall",   "door",     10, 0,   120, 1, "Double door (120 cm)",            "Walk 10 meters through the 120 cm double doors into the Seminar Hall.",                             "Check whether double door leaf is latched."),
    ("e23", "ff-corridor-s", "faculty-office", "door",     8,  0,   80,  1, "Door (80 cm)",                    "Continue 8 meters to the Faculty Office 80 cm entrance door.",                                      "Standard office door."),
    ("e24", "gf-corridor-s", "gf-ramp",        "path",     20, 0,   180, 1, "Path to ramp",                    "Follow the 20 meter path from South Corridor out toward the Outdoor Ramp base.",                    "Curb cut transition near outdoor exit."),

    # Building B (Library) indoor-outdoor kerb, lift & 1F reading hall
    ("e25", "library",          "lib-lift-gf",      "kerb",     10, 4,   140, 1, "Library dropped kerb (4% slope)",   "Cross the gentle 4% Library dropped kerb transition (10 m) to Library Lift lobby.",             "Indoor-outdoor flush transition."),
    ("e26", "lib-lift-gf",      "lib-lift-ff",      "lift",     4,  0,   110, 1, "Library lift (110 cm door)",        "Board Library Passenger Lift to First Floor Reading Hall.",                                      "Braille buttons and voice announcement inside lift."),
    ("e27", "lib-lift-ff",      "lib-reading-hall", "door",     12, 0,   120, 1, "Reading hall corridor (120 cm)",    "Walk 12 meters through wide 120 cm doors into the Library First Floor Reading Hall.",            "Quiet zone."),

    # Building C (Labs & Seminar Wing) expansion
    ("e28", "seminar-hall",     "labs-innovation-hub", "corridor", 14, 0, 110, 1, "Lab Wing Hallway (110 cm)",       "Proceed 14 meters along the Lab Wing hallway into Innovation Studio.",                           "Accessible double doorway."),

    # Building D (Student Union & Health Bay) kerbs, ramps & stairs
    ("e29", "side-entrance",    "union-plaza",      "kerb",     18, 6,   160, 1, "Dropped kerb crossing (6% slope)",  "Cross via the 6% Student Union dropped kerb cut for 18 meters into Plaza.",                     "Pedestrian crossing; check tactile paving."),
    ("e30", "union-plaza",      "health-clinic",    "ramp",     22, 7.5, 150, 1, "Health Bay ramp (7.5% / 1:13)",     "Ascend the 22 meter 7.5% Health Bay ramp (with handrails) to Campus Health Bay.",                "Smooth non-slip concrete."),
    ("e31", "cafeteria",        "union-plaza",      "stairs",   14, 48,  120, 0, "Plaza steps (not step-free)",       "Caution: Stepped exit from Cafeteria terrace down to Union Plaza (not step-free).",              "Use Side Entrance kerb cut instead for wheelchairs."),

    # Building E (Auditorium & Hostel Annex) kerbs, 1:12 compliant ramp, steep 12% ramp, steps & Hostel lift
    ("e32", "union-plaza",      "auditorium-kerb",  "kerb",     20, 5,   180, 1, "Plaza kerb cut (5% slope)",         "Follow the wide 20 meter path across the 5% flush kerb cut toward Auditorium.",                  "Tactile warning mat at kerb edge."),
    ("e33", "auditorium-kerb",  "auditorium-foyer", "ramp",     16, 8.3, 160, 1, "Auditorium 1:12 ramp (8.3% slope)", "Ascend the 16 meter compliant 1:12 (8.3%) ramp into Main Auditorium foyer.",                     "Handrails provided on both sides."),
    ("e34", "side-entrance",    "auditorium-foyer", "ramp",     26, 12,  140, 1, "Steep service drive (12% slope)",   "Steep 12% driveway toward Auditorium — exceeds 1:12 wheelchair guideline.",                        "Unsafe for manual wheelchairs set to 1:12 (8.3%) max slope."),
    ("e35", "auditorium-foyer", "hostel-block-gf",  "path",     28, 2,   200, 1, "Covered walkway (2% slope)",        "Continue along the 28 meter covered outdoor walkway (2% grade) to Accessible Hostel Wing.",       "Shelter overhead; well-lit pathway."),
    ("e36", "hostel-block-gf",  "hostel-lift-gf",   "corridor", 10, 0,   160, 1, "Hostel lift lobby",                 "Proceed 10 meters indoors to the Hostel Passenger Lift vestibule.",                              "Flat indoor floor."),
    ("e37", "hostel-lift-gf",   "hostel-lift-ff",   "lift",     4,  0,   110, 1, "Hostel lift (110 cm door)",         "Take Hostel Passenger Lift from Ground Floor to First Floor Study Room.",                        "Indoor transition lift."),
    ("e38", "hostel-lift-ff",   "hostel-study",     "corridor", 12, 0,   150, 1, "Hostel 1F corridor (150 cm)",       "Exit Hostel Lift and travel 12 meters to Hostel Study Room.",                                    "Wide turning space."),
    ("e39", "auditorium-foyer", "ff-corridor-s",    "stairs",   24, 55,  120, 0, "Auditorium stairs (not step-free)", "External connecting staircase between Auditorium and Academic 1F (not step-free).",               "Wheelchairs must use Academic Lift or Outdoor Ramp."),
]

SEED_FACILITIES: List[Tuple[str, str, str, str, str]] = [
    ("e12", "Academic Passenger Lift", "🛗", "Lift",   "Block A: Ground ↔ First Floor"),
    ("e14", "Outdoor Ramp (8%)",       "♿", "Ramp",   "Block A: South Side, GF ↔ 1F"),
    ("e13", "Main Staircase",          "🪜", "Stairs", "Block A: Central, GF ↔ 1F"),
    ("e26", "Library Passenger Lift",  "🛗", "Lift",   "Block B: Library GF ↔ 1F"),
    ("e25", "Library Dropped Kerb",    "♿", "Kerb",   "Block B: Library Approach"),
    ("e33", "Auditorium 1:12 Ramp",    "🎭", "Ramp",   "Block E: Auditorium Entry"),
    ("e37", "Hostel Passenger Lift",   "🏠", "Lift",   "Block E: Hostel GF ↔ 1F"),
    ("e32", "Union Plaza Kerb Cut",    "🌳", "Kerb",   "Block D↔E Transition"),
    ("e21", "Lab 202 Narrow Door",     "🚪", "Door",   "Block C: First Floor (75 cm)"),
]

DEMO_USERS: List[Tuple[str, str, str, str]] = []


def get_db_path() -> Path:
    env_path = os.environ.get("ACCESSROUTE_DB_PATH")
    return Path(env_path) if env_path else DEFAULT_DB_PATH


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def utc_future_iso(hours: float = 24.0) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat().replace("+00:00", "Z")


def get_barrier_ttl_hours() -> float:
    try:
        return max(1.0, float(os.environ.get("ACCESSROUTE_BARRIER_TTL_HOURS", "24")))
    except ValueError:
        return 24.0


@contextmanager
def get_connection(db_path: Optional[Path] = None):
    path = Path(db_path) if db_path is not None else get_db_path()
    conn = sqlite3.connect(str(path), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ============================================================
# SCHEMA INITIALIZATION & MIGRATIONS
# ============================================================

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS campus_buildings (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    code TEXT NOT NULL,
    emoji TEXT NOT NULL DEFAULT '🏛️',
    floors INTEGER NOT NULL DEFAULT 1,
    description TEXT,
    surveyed_by TEXT NOT NULL,
    surveyed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS campus_nodes (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    floor INTEGER NOT NULL,
    x REAL NOT NULL,
    y REAL NOT NULL,
    type TEXT NOT NULL,
    emoji TEXT,
    accessible_notes TEXT,
    building_id TEXT REFERENCES campus_buildings(id)
);

CREATE TABLE IF NOT EXISTS campus_edges (
    id TEXT PRIMARY KEY,
    from_node TEXT NOT NULL REFERENCES campus_nodes(id),
    to_node TEXT NOT NULL REFERENCES campus_nodes(id),
    type TEXT NOT NULL,
    distance REAL NOT NULL,
    slope REAL NOT NULL DEFAULT 0,
    width REAL NOT NULL DEFAULT 150,
    step_free INTEGER NOT NULL DEFAULT 1,
    label TEXT NOT NULL,
    tactile_guidance TEXT,
    hazard_note TEXT,
    status TEXT NOT NULL DEFAULT 'operational'
);

CREATE TABLE IF NOT EXISTS facilities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    edge_id TEXT UNIQUE NOT NULL REFERENCES campus_edges(id),
    name TEXT NOT NULL,
    icon TEXT NOT NULL,
    type TEXT NOT NULL,
    location TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('wheelchair_user', 'facility_staff', 'admin')),
    display_name TEXT NOT NULL,
    preferred_lang TEXT NOT NULL DEFAULT 'en',
    must_change_password INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS obstacle_observations (
    observation_id TEXT PRIMARY KEY,
    obstacle_type TEXT NOT NULL,
    description TEXT,
    image_reference TEXT,
    location TEXT,
    route_segment_id TEXT REFERENCES campus_edges(id),
    confidence REAL NOT NULL DEFAULT 0.0,
    reported_by TEXT NOT NULL,
    source TEXT NOT NULL CHECK(source IN ('AI Detection', 'User Report')),
    nav_mode TEXT NOT NULL DEFAULT 'blind' CHECK(nav_mode IN ('blind')),
    created_at TEXT NOT NULL,
    verification_status TEXT NOT NULL DEFAULT 'Pending Verification'
        CHECK(verification_status IN ('Pending Verification', 'Verified', 'Rejected', 'Resolved')),
    verified_by TEXT,
    verified_at TEXT,
    change_type TEXT DEFAULT 'new_obstacle',
    duplicate_of TEXT,
    duplicate_count INTEGER NOT NULL DEFAULT 1,
    model_used TEXT,
    affects_wheelchair INTEGER NOT NULL DEFAULT 0,
    affects_blind INTEGER NOT NULL DEFAULT 1,
    route_blocked INTEGER NOT NULL DEFAULT 0,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS active_barriers (
    barrier_id INTEGER PRIMARY KEY AUTOINCREMENT,
    edge_id TEXT NOT NULL REFERENCES campus_edges(id),
    scope TEXT NOT NULL DEFAULT 'wheelchair' CHECK(scope IN ('wheelchair', 'blind')),
    reason TEXT NOT NULL,
    description TEXT,
    location_label TEXT,
    image_reference TEXT,
    reported_by TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'Admin',
    observation_id TEXT REFERENCES obstacle_observations(observation_id),
    reported_at TEXT NOT NULL,
    expires_at TEXT,
    last_confirmed_at TEXT,
    confirmed_count INTEGER NOT NULL DEFAULT 1,
    verification_status TEXT NOT NULL DEFAULT 'Verified',
    verified_at TEXT,
    verified_by TEXT,
    is_temporary INTEGER NOT NULL DEFAULT 1,
    affects_wheelchair INTEGER NOT NULL DEFAULT 1,
    affects_blind INTEGER NOT NULL DEFAULT 0,
    UNIQUE(edge_id, scope)
);

CREATE TABLE IF NOT EXISTS barrier_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    edge_id TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'wheelchair',
    facility_name TEXT,
    facility_icon TEXT,
    reason TEXT NOT NULL,
    reported_by TEXT NOT NULL,
    notes TEXT,
    image_reference TEXT,
    action TEXT NOT NULL,
    expires_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS staff_notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    notification_id TEXT UNIQUE NOT NULL,
    barrier_id INTEGER,
    edge_id TEXT NOT NULL,
    location_label TEXT,
    reason TEXT NOT NULL,
    notes TEXT,
    image_reference TEXT,
    reported_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    acknowledged_by TEXT,
    acknowledged_at TEXT
);

CREATE TABLE IF NOT EXISTS building_audits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    building_id TEXT NOT NULL REFERENCES campus_buildings(id),
    item_number INTEGER NOT NULL CHECK(item_number BETWEEN 1 AND 10),
    item_code TEXT NOT NULL,
    title TEXT NOT NULL,
    criterion TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pass' CHECK(status IN ('pass', 'partial', 'fail')),
    notes TEXT,
    audited_by TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE(building_id, item_number)
);

CREATE TABLE IF NOT EXISTS route_usage_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_node TEXT NOT NULL,
    destination_node TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'wheelchair',
    profile TEXT DEFAULT 'manual',
    total_distance REAL NOT NULL DEFAULT 0,
    step_count INTEGER NOT NULL DEFAULT 0,
    has_lift_transition INTEGER NOT NULL DEFAULT 0,
    algorithm TEXT NOT NULL DEFAULT 'A*',
    user_role TEXT DEFAULT 'wheelchair_user',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT,
    username TEXT NOT NULL,
    role TEXT NOT NULL,
    action TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    details TEXT,
    ip_masked TEXT,
    status_code INTEGER NOT NULL DEFAULT 200,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assistance_requests (
    request_id TEXT PRIMARY KEY,
    module TEXT NOT NULL,
    location TEXT,
    route_segment_id TEXT,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Open',
    created_at TEXT NOT NULL,
    handled_by TEXT
);

CREATE TABLE IF NOT EXISTS campus_maps (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    nodes_json TEXT NOT NULL,
    edges_json TEXT NOT NULL,
    facilities_json TEXT NOT NULL DEFAULT '[]',
    created_by TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_obs_status ON obstacle_observations(verification_status);
CREATE INDEX IF NOT EXISTS idx_obs_segment ON obstacle_observations(route_segment_id);
CREATE INDEX IF NOT EXISTS idx_obs_created ON obstacle_observations(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_route_usage_created ON route_usage_logs(created_at DESC);
"""


def _migrate_legacy_schema(conn: sqlite3.Connection) -> None:
    """Upgrades existing SQLite databases cleanly in-place with Phase-2 columns & constraints."""
    node_cols = {r["name"] for r in conn.execute("PRAGMA table_info(campus_nodes)")}
    if node_cols and "building_id" not in node_cols:
        conn.execute("ALTER TABLE campus_nodes ADD COLUMN building_id TEXT REFERENCES campus_buildings(id)")

    obs_cols = {r["name"] for r in conn.execute("PRAGMA table_info(obstacle_observations)")}
    if obs_cols and "nav_mode" not in obs_cols:
        conn.execute("ALTER TABLE obstacle_observations ADD COLUMN nav_mode TEXT NOT NULL DEFAULT 'blind'")
        conn.execute("UPDATE obstacle_observations SET affects_wheelchair = 0, affects_blind = 1")
        conn.execute("UPDATE campus_edges SET status = 'operational'")

    user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
    if user_cols and "must_change_password" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE users SET must_change_password = 1 WHERE role = 'admin'")

    hist_cols = {r["name"] for r in conn.execute("PRAGMA table_info(barrier_history)")}
    if hist_cols:
        if "scope" not in hist_cols:
            conn.execute("ALTER TABLE barrier_history ADD COLUMN scope TEXT NOT NULL DEFAULT 'wheelchair'")
        if "image_reference" not in hist_cols:
            conn.execute("ALTER TABLE barrier_history ADD COLUMN image_reference TEXT")
        if "expires_at" not in hist_cols:
            conn.execute("ALTER TABLE barrier_history ADD COLUMN expires_at TEXT")

    ab_cols = {r["name"] for r in conn.execute("PRAGMA table_info(active_barriers)")}
    if ab_cols and "scope" not in ab_cols:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute(
            """CREATE TABLE active_barriers_v2 (
                barrier_id INTEGER PRIMARY KEY AUTOINCREMENT,
                edge_id TEXT NOT NULL REFERENCES campus_edges(id),
                scope TEXT NOT NULL DEFAULT 'wheelchair' CHECK(scope IN ('wheelchair', 'blind')),
                reason TEXT NOT NULL,
                description TEXT,
                location_label TEXT,
                image_reference TEXT,
                reported_by TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'Admin',
                observation_id TEXT REFERENCES obstacle_observations(observation_id),
                reported_at TEXT NOT NULL,
                expires_at TEXT,
                last_confirmed_at TEXT,
                confirmed_count INTEGER NOT NULL DEFAULT 1,
                verification_status TEXT NOT NULL DEFAULT 'Verified',
                verified_at TEXT,
                verified_by TEXT,
                is_temporary INTEGER NOT NULL DEFAULT 1,
                affects_wheelchair INTEGER NOT NULL DEFAULT 1,
                affects_blind INTEGER NOT NULL DEFAULT 0,
                UNIQUE(edge_id, scope)
            )"""
        )
        rows = conn.execute("SELECT * FROM active_barriers").fetchall()
        for r in rows:
            is_blind_obs = bool(r["observation_id"] or "VisionRoute" in (r["reported_by"] or "") or "AI" in (r["source"] or ""))
            scope = "blind" if is_blind_obs else "wheelchair"
            aw = 0 if is_blind_obs else 1
            ab = 1 if is_blind_obs else 0
            conn.execute(
                """INSERT OR REPLACE INTO active_barriers_v2
                   (barrier_id, edge_id, scope, reason, description, reported_by, source, observation_id,
                    reported_at, expires_at, last_confirmed_at, confirmed_count, verification_status,
                    verified_at, verified_by, is_temporary, affects_wheelchair, affects_blind)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'Verified', ?, ?, ?, ?, ?)""",
                (
                    r["barrier_id"], r["edge_id"], scope, r["reason"], r["description"],
                    r["reported_by"], r["source"], r["observation_id"], r["reported_at"],
                    utc_future_iso(24.0), r["reported_at"], r["verified_at"], r["verified_by"],
                    r["is_temporary"], aw, ab,
                ),
            )
        conn.execute("DROP TABLE active_barriers")
        conn.execute("ALTER TABLE active_barriers_v2 RENAME TO active_barriers")
        conn.execute("UPDATE campus_edges SET status = 'operational'")
        conn.execute("PRAGMA foreign_keys = ON")
    elif ab_cols:
        for col_name, col_def in [
            ("location_label", "TEXT"),
            ("image_reference", "TEXT"),
            ("expires_at", "TEXT"),
            ("last_confirmed_at", "TEXT"),
            ("confirmed_count", "INTEGER NOT NULL DEFAULT 1"),
            ("verification_status", "TEXT NOT NULL DEFAULT 'Verified'"),
        ]:
            if col_name not in ab_cols:
                conn.execute(f"ALTER TABLE active_barriers ADD COLUMN {col_name} {col_def}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_barriers_expires ON active_barriers(expires_at)")


def _seed_buildings_and_graph(conn: sqlite3.Connection) -> None:
    now = utc_now_iso()
    for b_id, name, code, emoji, floors, desc, surveyor in SEED_BUILDINGS:
        conn.execute(
            """INSERT OR IGNORE INTO campus_buildings
               (id, name, code, emoji, floors, description, surveyed_by, surveyed_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (b_id, name, code, emoji, floors, desc, surveyor, now),
        )

    for nid, name, floor, x, y, ntype, emoji, notes, b_id in SEED_NODES:
        conn.execute(
            """INSERT OR IGNORE INTO campus_nodes
               (id, name, floor, x, y, type, emoji, accessible_notes, building_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (nid, name, floor, x, y, ntype, emoji, notes, b_id),
        )
        conn.execute(
            "UPDATE campus_nodes SET building_id = COALESCE(building_id, ?) WHERE id = ?",
            (b_id, nid),
        )

    for eid, fn, tn, etype, dist, slope, width, sf, label, tg, hn in SEED_EDGES:
        conn.execute(
            """INSERT OR IGNORE INTO campus_edges
               (id, from_node, to_node, type, distance, slope, width, step_free, label, tactile_guidance, hazard_note, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'operational')""",
            (eid, fn, tn, etype, dist, slope, width, sf, label, tg, hn),
        )

    for edge_id, name, icon, ftype, loc in SEED_FACILITIES:
        conn.execute(
            "INSERT OR IGNORE INTO facilities (edge_id, name, icon, type, location) VALUES (?, ?, ?, ?, ?)",
            (edge_id, name, icon, ftype, loc),
        )


def _seed_users_and_audits(conn: sqlite3.Connection) -> None:
    now = utc_now_iso()
    env_accounts = [
        (
            (os.environ.get("ACCESSROUTE_ADMIN_ID") or "admin").strip(),
            (os.environ.get("ACCESSROUTE_ADMIN_PASSWORD") or "").strip(),
            "admin",
            "Campus Admin",
        ),
        (
            (os.environ.get("ACCESSROUTE_STAFF_ID") or "staff").strip(),
            (os.environ.get("ACCESSROUTE_STAFF_PASSWORD") or "").strip(),
            "facility_staff",
            "Facility Staff",
        ),
    ]
    for username, plain_pw, role, display_name in env_accounts:
        if not username or not plain_pw or len(plain_pw) < 6:
            continue
        existing = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if not existing:
            pw_hash = auth.hash_password(plain_pw)
            must_change = 1 if role == "admin" else 0
            conn.execute(
                """INSERT INTO users (username, password_hash, role, display_name, preferred_lang, must_change_password, created_at)
                   VALUES (?, ?, ?, ?, 'en', ?, ?)""",
                (username, pw_hash, role, display_name, must_change, now),
            )

    # Ensure initial multi-map snapshot exists for the current default campus graph
    _ensure_default_map_snapshot(conn)

    # Seed realistic initial Sugamya Bharat 10-item checklist across all 5 buildings
    building_defaults = {
        "bldg-academic":   {7: ("partial", "Ground floor washroom door 85 cm; upgrading latch."), 9: ("pass", "180 cm corridors clear.")},
        "bldg-library":    {3: ("pass", "Dual-height handrails inspected."), 10: ("partial", "Audio strobe installed; refuge signage pending.")},
        "bldg-labs":       {4: ("partial", "Lab access uses Block A Lift + corridor."), 9: ("partial", "Lab 202 doorway width is 75 cm (tight clearance).")},
        "bldg-union":      {7: ("pass", "Ground floor accessible washroom operational."), 5: ("partial", "Extending tactile tiles across plaza.")},
        "bldg-auditorium": {2: ("pass", "1:12 compliant ramp at foyer."), 8: ("partial", "Braille room plates ordered for Study Room.")},
    }
    for b_id, _, _, _, _, _, _ in SEED_BUILDINGS:
        overrides = building_defaults.get(b_id, {})
        for item_num, item_code, title, criterion in SUGAMYA_BHARAT_ITEMS:
            status, note = overrides.get(item_num, ("pass", "Survey verified compliant."))
            conn.execute(
                """INSERT OR IGNORE INTO building_audits
                   (building_id, item_number, item_code, title, criterion, status, notes, audited_by, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'AccessRoute Survey Team', ?)""",
                (b_id, item_num, item_code, title, criterion, status, note, now),
            )


def init_db(db_path: Optional[Path] = None) -> Path:
    path = Path(db_path) if db_path is not None else get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    uploads_dir = path.parent / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    with get_connection(path) as conn:
        conn.executescript(SCHEMA_SQL)
        _migrate_legacy_schema(conn)
        _seed_buildings_and_graph(conn)
        _seed_users_and_audits(conn)
        expire_stale_barriers_in_conn(conn)

    return path


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return dict(row) if row is not None else {}


# ============================================================
# USERS, AUTH & IMMUTABLE AUDIT LOGS (R4)
# ============================================================

def authenticate_user(username: str, password: str, *, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    uname = (username or "").strip().lower()
    if not uname or not password:
        return None
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE LOWER(username) = ?", (uname,)).fetchone()
        if not row or not auth.verify_password(password, row["password_hash"]):
            return None
        return _row_to_dict(row)


def get_user_by_id(user_id: str, *, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _row_to_dict(row) if row else None


def is_admin_first_time_setup(*, db_path: Optional[Path] = None) -> bool:
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin' AND must_change_password = 1"
        ).fetchone()
        return bool(row and row["cnt"] > 0)


def update_user_password(
    user_id: Any,
    new_plain_password: str,
    *,
    clear_must_change: bool = True,
    db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    pw_hash = auth.hash_password(new_plain_password)
    with get_connection(db_path) as conn:
        if clear_must_change:
            conn.execute(
                "UPDATE users SET password_hash = ?, must_change_password = 0 WHERE id = ?",
                (pw_hash, user_id),
            )
        else:
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (pw_hash, user_id),
            )
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _row_to_dict(row) if row else None


def get_user_by_username(username: str, *, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    uname = (username or "").strip().lower()
    if not uname:
        return None
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE LOWER(username) = ?", (uname,)).fetchone()
        return _row_to_dict(row) if row else None


def write_audit_log(
    *,
    user: Optional[Dict[str, Any]],
    action: str,
    target_type: Optional[str] = None,
    target_id: Optional[str] = None,
    details: Any = None,
    ip_address: Optional[str] = None,
    status_code: int = 200,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    now = utc_now_iso()
    uname = (user or {}).get("username") or "anonymous"
    uid = str((user or {}).get("sub") or (user or {}).get("id") or "") or None
    role = (user or {}).get("role") or "anonymous"
    clean_details = auth.sanitize_for_log(details)
    if isinstance(clean_details, (dict, list)):
        import json
        details_str = json.dumps(clean_details, ensure_ascii=False)[:1000]
    else:
        details_str = str(clean_details or "")[:1000]
    masked_ip = auth.mask_ip(ip_address)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """INSERT INTO audit_logs
               (user_id, username, role, action, target_type, target_id, details, ip_masked, status_code, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (uid, uname, role, action, target_type, target_id, details_str, masked_ip, int(status_code), now),
        )
        row = conn.execute("SELECT * FROM audit_logs WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_dict(row)


def list_audit_logs(
    *,
    role_filter: Optional[str] = None,
    action_filter: Optional[str] = None,
    limit: int = 100,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    clauses: List[str] = []
    params: List[Any] = []
    if role_filter and role_filter != "ALL":
        clauses.append("role = ?")
        params.append(role_filter)
    if action_filter and action_filter != "ALL":
        clauses.append("action LIKE ?")
        params.append(f"%{action_filter}%")
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(min(250, max(1, int(limit))))
    with get_connection(db_path) as conn:
        return [
            _row_to_dict(r)
            for r in conn.execute(
                f"SELECT * FROM audit_logs {where_sql} ORDER BY id DESC LIMIT ?",
                params,
            )
        ]


# ============================================================
# BARRIER EXPIRY, NOTIFICATIONS & MANAGEMENT (R2)
# ============================================================

def expire_stale_barriers_in_conn(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Expires any active temporary barrier whose 24h TTL has elapsed unless confirmed again."""
    now = utc_now_iso()
    stale_rows = conn.execute(
        """SELECT * FROM active_barriers
           WHERE is_temporary = 1
             AND expires_at IS NOT NULL
             AND expires_at <= ?""",
        (now,),
    ).fetchall()
    expired_items: List[Dict[str, Any]] = []
    for r in stale_rows:
        edge = conn.execute("SELECT * FROM campus_edges WHERE id = ?", (r["edge_id"],)).fetchone()
        fac = conn.execute("SELECT * FROM facilities WHERE edge_id = ?", (r["edge_id"],)).fetchone()
        conn.execute("DELETE FROM active_barriers WHERE barrier_id = ?", (r["barrier_id"],))
        conn.execute(
            """INSERT INTO barrier_history
               (edge_id, scope, facility_name, facility_icon, reason, reported_by, notes, image_reference, action, expires_at, created_at)
               VALUES (?, ?, ?, ?, ?, 'System Auto-Expiry (24h)', ?, ?, 'expired', ?, ?)""",
            (
                r["edge_id"],
                r["scope"],
                fac["name"] if fac else (edge["label"] if edge else r["edge_id"]),
                fac["icon"] if fac else "🚧",
                r["reason"],
                "Barrier expired after 24 hours without re-confirmation.",
                r["image_reference"] if "image_reference" in r.keys() else None,
                r["expires_at"],
                now,
            ),
        )
        expired_items.append({"barrierId": r["barrier_id"], "edgeId": r["edge_id"], "scope": r["scope"]})
    return expired_items


def expire_stale_barriers(*, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        return expire_stale_barriers_in_conn(conn)


def _create_staff_notification_in_conn(
    conn: sqlite3.Connection,
    *,
    barrier_id: Optional[int],
    edge_id: str,
    location_label: str,
    reason: str,
    notes: str,
    image_reference: Optional[str],
    reported_by: str,
) -> Dict[str, Any]:
    notif_id = f"NTF-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:5].upper()}"
    now = utc_now_iso()
    conn.execute(
        """INSERT INTO staff_notifications
           (notification_id, barrier_id, edge_id, location_label, reason, notes, image_reference, reported_by, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (notif_id, barrier_id, edge_id, location_label, reason, notes, image_reference, reported_by, now),
    )
    row = conn.execute("SELECT * FROM staff_notifications WHERE notification_id = ?", (notif_id,)).fetchone()
    return _row_to_dict(row)


def list_staff_notifications(*, limit: int = 40, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        return [
            _row_to_dict(r)
            for r in conn.execute(
                "SELECT * FROM staff_notifications ORDER BY id DESC LIMIT ?",
                (min(100, max(1, int(limit))),),
            )
        ]


def acknowledge_staff_notification(notification_id: str, acknowledged_by: str, *, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE staff_notifications SET acknowledged_by = ?, acknowledged_at = ? WHERE notification_id = ?",
            (acknowledged_by, now, notification_id),
        )
        row = conn.execute("SELECT * FROM staff_notifications WHERE notification_id = ?", (notification_id,)).fetchone()
        return _row_to_dict(row) if row else None


# ============================================================
# BUILDINGS & 10-ITEM SUGAMYA BHARAT AUDITS (R1 + R3)
# ============================================================

def _compute_building_score(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not items:
        return {"score": 0, "maxScore": 100, "grade": "N/A", "passCount": 0, "partialCount": 0, "failCount": 0}
    pts = 0
    pass_cnt = partial_cnt = fail_cnt = 0
    for it in items:
        st = it["status"]
        if st == "pass":
            pts += 10
            pass_cnt += 1
        elif st == "partial":
            pts += 5
            partial_cnt += 1
        else:
            fail_cnt += 1
    pct = round((pts / (len(items) * 10)) * 100, 1)
    grade = "A (Fully Compliant)" if pct >= 90 else ("B (Accessible w/ Minor Gaps)" if pct >= 75 else ("C (Needs Upgrades)" if pct >= 55 else "D (High Priority)"))
    return {
        "score": pct,
        "maxScore": 100,
        "grade": grade,
        "passCount": pass_cnt,
        "partialCount": partial_cnt,
        "failCount": fail_cnt,
    }


def list_buildings_with_audits(*, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        buildings = [_row_to_dict(r) for r in conn.execute("SELECT * FROM campus_buildings ORDER BY code")]
        audits_rows = [_row_to_dict(r) for r in conn.execute("SELECT * FROM building_audits ORDER BY building_id, item_number")]
        by_bldg: Dict[str, List[Dict[str, Any]]] = {}
        for a in audits_rows:
            by_bldg.setdefault(a["building_id"], []).append(a)
        node_counts = {
            r["building_id"]: r["cnt"]
            for r in conn.execute("SELECT building_id, COUNT(*) AS cnt FROM campus_nodes GROUP BY building_id")
        }
        out: List[Dict[str, Any]] = []
        for b in buildings:
            items = by_bldg.get(b["id"], [])
            summary = _compute_building_score(items)
            out.append({
                **b,
                "nodeCount": node_counts.get(b["id"], 0),
                "checklist": items,
                **summary,
            })
        return out


def update_building_audit_item(
    building_id: str,
    item_number: int,
    *,
    status: str,
    notes: Optional[str] = None,
    audited_by: str = "Facility Staff",
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    if status not in ("pass", "partial", "fail"):
        raise ValueError("Audit item status must be 'pass', 'partial', or 'fail'.")
    if not (1 <= int(item_number) <= 10):
        raise ValueError("item_number must be between 1 and 10.")
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM building_audits WHERE building_id = ? AND item_number = ?",
            (building_id, int(item_number)),
        ).fetchone()
        if not row:
            raise ValueError(f"Audit item {item_number} not found for building {building_id}")
        conn.execute(
            """UPDATE building_audits
               SET status = ?, notes = COALESCE(?, notes), audited_by = ?, updated_at = ?
               WHERE building_id = ? AND item_number = ?""",
            (status, notes, audited_by, now, building_id, int(item_number)),
        )
    all_b = list_buildings_with_audits(db_path=db_path)
    updated_b = next((b for b in all_b if b["id"] == building_id), None)
    return updated_b or {}


# ============================================================
# ROUTE USAGE ANALYTICS (R3)
# ============================================================

def record_route_usage(
    *,
    source: str,
    destination: str,
    mode: str,
    profile: str,
    total_distance: float,
    step_count: int,
    has_lift_transition: bool,
    algorithm: str = "A*",
    user_role: str = "wheelchair_user",
    db_path: Optional[Path] = None,
) -> None:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """INSERT INTO route_usage_logs
               (source_node, destination_node, mode, profile, total_distance, step_count,
                has_lift_transition, algorithm, user_role, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                source,
                destination,
                mode,
                profile or "manual",
                float(total_distance),
                int(step_count),
                1 if has_lift_transition else 0,
                algorithm,
                user_role or "wheelchair_user",
                now,
            ),
        )


def get_analytics_summary(*, db_path: Optional[Path] = None) -> Dict[str, Any]:
    with get_connection(db_path) as conn:
        nodes = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM campus_nodes")}
        total_trips = conn.execute("SELECT COUNT(*) FROM route_usage_logs").fetchone()[0]
        avg_dist_row = conn.execute("SELECT AVG(total_distance) FROM route_usage_logs").fetchone()
        avg_dist = round(float(avg_dist_row[0] or 0.0), 1)
        lift_trips = conn.execute("SELECT COUNT(*) FROM route_usage_logs WHERE has_lift_transition = 1").fetchone()[0]

        top_paths_rows = conn.execute(
            """SELECT source_node, destination_node, mode, COUNT(*) AS trip_count,
                      ROUND(AVG(total_distance), 1) AS avg_distance
               FROM route_usage_logs
               GROUP BY source_node, destination_node, mode
               ORDER BY trip_count DESC, avg_distance ASC
               LIMIT 8"""
        ).fetchall()
        top_paths = [
            {
                "source": r["source_node"],
                "destination": r["destination_node"],
                "sourceName": nodes.get(r["source_node"], r["source_node"]),
                "destinationName": nodes.get(r["destination_node"], r["destination_node"]),
                "mode": r["mode"],
                "tripCount": r["trip_count"],
                "avgDistance": r["avg_distance"],
            }
            for r in top_paths_rows
        ]

        profile_rows = conn.execute(
            "SELECT profile, COUNT(*) AS cnt FROM route_usage_logs GROUP BY profile ORDER BY cnt DESC"
        ).fetchall()
        by_profile = [{"profile": r["profile"], "count": r["cnt"]} for r in profile_rows]

        barrier_counts = conn.execute(
            """SELECT reason, COUNT(*) AS cnt
               FROM barrier_history
               WHERE action IN ('reported', 'expired')
               GROUP BY reason
               ORDER BY cnt DESC
               LIMIT 6"""
        ).fetchall()
        top_barriers = [{"reason": r["reason"], "count": r["cnt"]} for r in barrier_counts]

    buildings = list_buildings_with_audits(db_path=db_path)
    avg_audit = round(sum(b["score"] for b in buildings) / len(buildings), 1) if buildings else 0.0

    return {
        "totalRoutedTrips": total_trips,
        "averageDistanceMeters": avg_dist,
        "liftAssistedTrips": lift_trips,
        "topPaths": top_paths,
        "byProfile": by_profile,
        "topBarrierReasons": top_barriers,
        "buildingScores": [{"id": b["id"], "name": b["name"], "code": b["code"], "score": b["score"], "grade": b["grade"]} for b in buildings],
        "averageBuildingScore": avg_audit,
    }


# ============================================================
# CAMPUS QUERY & MUTATION HELPERS
# ============================================================

def get_campus_payload(db_path: Optional[Path] = None) -> Dict[str, Any]:
    with get_connection(db_path) as conn:
        expire_stale_barriers_in_conn(conn)
        buildings = [_row_to_dict(r) for r in conn.execute("SELECT * FROM campus_buildings ORDER BY code")]
        nodes = [_row_to_dict(r) for r in conn.execute("SELECT * FROM campus_nodes ORDER BY floor, id")]
        edges_raw = [_row_to_dict(r) for r in conn.execute("SELECT * FROM campus_edges ORDER BY CAST(SUBSTR(id, 2) AS INTEGER), id")]
        edges = []
        for e in edges_raw:
            e["stepFree"] = bool(e["step_free"])
            e["from"] = e["from_node"]
            e["to"] = e["to_node"]
            edges.append(e)

        facilities = [
            {
                "id": r["id"],
                "edgeId": r["edge_id"],
                "name": r["name"],
                "icon": r["icon"],
                "type": r["type"],
                "location": r["location"],
            }
            for r in conn.execute("SELECT * FROM facilities ORDER BY id")
        ]

        barriers = []
        wheelchair_barriers = []
        blind_barriers = []
        for r in conn.execute("SELECT * FROM active_barriers ORDER BY reported_at DESC"):
            item = {
                "barrierId": r["barrier_id"],
                "edgeId": r["edge_id"],
                "scope": r["scope"] or ("blind" if not r["affects_wheelchair"] else "wheelchair"),
                "reason": r["reason"],
                "notes": r["description"] or "",
                "locationLabel": r["location_label"] if "location_label" in r.keys() else "",
                "imageReference": r["image_reference"] if "image_reference" in r.keys() else None,
                "reportedBy": r["reported_by"],
                "source": r["source"],
                "observationId": r["observation_id"],
                "reportedAt": r["reported_at"],
                "expiresAt": r["expires_at"] if "expires_at" in r.keys() else None,
                "lastConfirmedAt": r["last_confirmed_at"] if "last_confirmed_at" in r.keys() else r["reported_at"],
                "confirmedCount": r["confirmed_count"] if "confirmed_count" in r.keys() else 1,
                "verificationStatus": r["verification_status"] if "verification_status" in r.keys() else "Verified",
                "verifiedAt": r["verified_at"],
                "verifiedBy": r["verified_by"],
                "isTemporary": bool(r["is_temporary"]),
                "affectsWheelchair": bool(r["affects_wheelchair"]),
                "affectsBlind": bool(r["affects_blind"]),
            }
            barriers.append(item)
            if item["scope"] == "blind":
                blind_barriers.append(item)
            else:
                wheelchair_barriers.append(item)

        history = []
        for r in conn.execute("SELECT * FROM barrier_history ORDER BY id DESC LIMIT 100"):
            history.append({
                "id": r["id"],
                "edgeId": r["edge_id"],
                "scope": r["scope"] if "scope" in r.keys() else "wheelchair",
                "facilityName": r["facility_name"],
                "facilityIcon": r["facility_icon"],
                "reason": r["reason"],
                "reportedBy": r["reported_by"],
                "notes": r["notes"] or "",
                "imageReference": r["image_reference"] if "image_reference" in r.keys() else None,
                "action": r["action"],
                "expiresAt": r["expires_at"] if "expires_at" in r.keys() else None,
                "createdAt": r["created_at"],
            })

        pending_obs_count = conn.execute(
            "SELECT COUNT(*) FROM obstacle_observations WHERE nav_mode = 'blind' AND verification_status = 'Pending Verification'"
        ).fetchone()[0]

        verified_obs_hazards = [
            _row_to_dict(r)
            for r in conn.execute(
                "SELECT * FROM obstacle_observations WHERE nav_mode = 'blind' AND verification_status = 'Verified' ORDER BY verified_at DESC"
            )
        ]

        blind_memory_observations = [
            _row_to_dict(r)
            for r in conn.execute(
                """SELECT * FROM obstacle_observations
                   WHERE nav_mode = 'blind'
                     AND verification_status IN ('Pending Verification', 'Verified')
                     AND obstacle_type IN ('pit-hole', 'rock-debris', 'water-spill')
                   ORDER BY created_at DESC"""
            )
        ]

        notifications = [
            _row_to_dict(r)
            for r in conn.execute("SELECT * FROM staff_notifications ORDER BY id DESC LIMIT 25")
        ]

        _ensure_default_map_snapshot(conn)
        active_map_id = _get_active_map_id_in_conn(conn)
        maps_list = _list_maps_in_conn(conn)

        return {
            "activeMapId": active_map_id,
            "maps": maps_list,
            "buildings": buildings,
            "nodes": nodes,
            "edges": edges,
            "facilities": facilities,
            "activeBarriers": wheelchair_barriers,
            "wheelchairBarriers": wheelchair_barriers,
            "blindBarriers": blind_barriers,
            "allBarriers": barriers,
            "barrierHistory": history,
            "pendingObservationCount": pending_obs_count,
            "verifiedHazards": verified_obs_hazards,
            "blindMemoryObservations": blind_memory_observations,
            "staffNotifications": notifications,
        }


def update_edge_infrastructure(
    edge_id: str,
    *,
    status: Optional[str] = None,
    step_free: Optional[bool] = None,
    slope: Optional[float] = None,
    width: Optional[float] = None,
    hazard_note: Optional[str] = None,
    tactile_guidance: Optional[str] = None,
    label: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM campus_edges WHERE id = ?", (edge_id,)).fetchone()
        if not row:
            raise ValueError(f"Unknown campus edge: {edge_id}")

        updates = []
        params: List[Any] = []
        if status is not None:
            if status not in ("operational", "unavailable"):
                raise ValueError("status must be 'operational' or 'unavailable'")
            updates.append("status = ?")
            params.append(status)
        if step_free is not None:
            updates.append("step_free = ?")
            params.append(1 if step_free else 0)
        if slope is not None:
            val = float(slope)
            if not (0.0 <= val <= 100.0):
                raise ValueError("slope must be between 0 and 100")
            updates.append("slope = ?")
            params.append(val)
        if width is not None:
            val = float(width)
            if not (30.0 <= val <= 500.0):
                raise ValueError("width must be between 30 and 500 cm")
            updates.append("width = ?")
            params.append(val)
        if hazard_note is not None:
            updates.append("hazard_note = ?")
            params.append(hazard_note)
        if tactile_guidance is not None:
            updates.append("tactile_guidance = ?")
            params.append(tactile_guidance)
        if label is not None:
            updates.append("label = ?")
            params.append(label)

        if updates:
            params.append(edge_id)
            conn.execute(f"UPDATE campus_edges SET {', '.join(updates)} WHERE id = ?", params)

        updated = _row_to_dict(conn.execute("SELECT * FROM campus_edges WHERE id = ?", (edge_id,)).fetchone())
        updated["stepFree"] = bool(updated["step_free"])
        updated["from"] = updated["from_node"]
        updated["to"] = updated["to_node"]
        return updated


def _upsert_scoped_barrier(
    conn: sqlite3.Connection,
    *,
    edge_id: str,
    scope: str,
    reason: str,
    reported_by: str,
    notes: str,
    source: str,
    observation_id: Optional[str],
    verified_by: Optional[str],
    is_temporary: bool,
    affects_wheelchair: bool,
    affects_blind: bool,
    image_reference: Optional[str] = None,
    location_label: Optional[str] = None,
    verification_status: str = "Verified",
    expires_at: Optional[str] = None,
    notify_staff: bool = False,
) -> Dict[str, Any]:
    now = utc_now_iso()
    ttl_hours = get_barrier_ttl_hours()
    exp = expires_at if expires_at else (utc_future_iso(ttl_hours) if is_temporary else None)

    edge = conn.execute("SELECT * FROM campus_edges WHERE id = ?", (edge_id,)).fetchone()
    if not edge:
        raise ValueError(f"Unknown route segment: {edge_id}")
    fac = conn.execute("SELECT * FROM facilities WHERE edge_id = ?", (edge_id,)).fetchone()
    fac_name = fac["name"] if fac else edge["label"]
    fac_icon = fac["icon"] if fac else "🚧"
    loc_text = location_label or (fac["location"] if fac else edge["label"])

    conn.execute(
        """INSERT INTO active_barriers
           (edge_id, scope, reason, description, location_label, image_reference, reported_by, source, observation_id,
            reported_at, expires_at, last_confirmed_at, confirmed_count, verification_status,
            verified_at, verified_by, is_temporary, affects_wheelchair, affects_blind)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(edge_id, scope) DO UPDATE SET
               reason = excluded.reason,
               description = excluded.description,
               location_label = COALESCE(excluded.location_label, active_barriers.location_label),
               image_reference = COALESCE(excluded.image_reference, active_barriers.image_reference),
               reported_by = excluded.reported_by,
               source = excluded.source,
               observation_id = excluded.observation_id,
               reported_at = excluded.reported_at,
               expires_at = excluded.expires_at,
               last_confirmed_at = excluded.last_confirmed_at,
               confirmed_count = active_barriers.confirmed_count + 1,
               verification_status = excluded.verification_status,
               verified_at = excluded.verified_at,
               verified_by = excluded.verified_by,
               is_temporary = excluded.is_temporary,
               affects_wheelchair = excluded.affects_wheelchair,
               affects_blind = excluded.affects_blind""",
        (
            edge_id,
            scope,
            reason,
            notes,
            loc_text,
            image_reference,
            reported_by,
            source,
            observation_id,
            now,
            exp,
            now,
            verification_status,
            now if verification_status == "Verified" else None,
            verified_by,
            1 if is_temporary else 0,
            1 if affects_wheelchair else 0,
            1 if affects_blind else 0,
        ),
    )
    conn.execute(
        """INSERT INTO barrier_history
           (edge_id, scope, facility_name, facility_icon, reason, reported_by, notes, image_reference, action, expires_at, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'reported', ?, ?)""",
        (edge_id, scope, fac_name, fac_icon, reason, reported_by, notes, image_reference, exp, now),
    )
    row = conn.execute(
        "SELECT * FROM active_barriers WHERE edge_id = ? AND scope = ?", (edge_id, scope)
    ).fetchone()
    res = _row_to_dict(row)
    if notify_staff:
        notif = _create_staff_notification_in_conn(
            conn,
            barrier_id=res["barrier_id"],
            edge_id=edge_id,
            location_label=loc_text,
            reason=reason,
            notes=notes,
            image_reference=image_reference,
            reported_by=reported_by,
        )
        res["staffNotification"] = notif
    return res


def add_barrier(
    edge_id: str,
    reason: str,
    reported_by: str = "Campus Admin",
    notes: str = "",
    *,
    scope: str = "wheelchair",
    source: str = "Admin",
    observation_id: Optional[str] = None,
    verified_by: Optional[str] = None,
    affects_wheelchair: Optional[bool] = None,
    affects_blind: Optional[bool] = None,
    is_temporary: bool = True,
    image_reference: Optional[str] = None,
    location_label: Optional[str] = None,
    verification_status: Optional[str] = None,
    expires_at: Optional[str] = None,
    notify_staff: bool = False,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    if scope not in VALID_BARRIER_SCOPES:
        raise ValueError(f"Invalid barrier scope: {scope}")
    aw = (scope == "wheelchair") if affects_wheelchair is None else bool(affects_wheelchair)
    ab = (scope == "blind") if affects_blind is None else bool(affects_blind)
    v_status = verification_status or ("Verified" if source in ("Admin", "Verified Blind Observation") else "Pending Verification")
    with get_connection(db_path) as conn:
        return _upsert_scoped_barrier(
            conn,
            edge_id=edge_id,
            scope=scope,
            reason=reason,
            reported_by=reported_by,
            notes=notes,
            source=source,
            observation_id=observation_id,
            verified_by=verified_by or (reported_by if v_status == "Verified" else None),
            is_temporary=is_temporary,
            affects_wheelchair=aw,
            affects_blind=ab,
            image_reference=image_reference,
            location_label=location_label,
            verification_status=v_status,
            expires_at=expires_at,
            notify_staff=notify_staff,
        )


def confirm_barrier(barrier_id: int, confirmed_by: str, *, db_path: Optional[Path] = None) -> Dict[str, Any]:
    now = utc_now_iso()
    new_exp = utc_future_iso(get_barrier_ttl_hours())
    with get_connection(db_path) as conn:
        expire_stale_barriers_in_conn(conn)
        row = conn.execute("SELECT * FROM active_barriers WHERE barrier_id = ?", (barrier_id,)).fetchone()
        if not row:
            raise ValueError(f"Active barrier not found or already expired: {barrier_id}")
        conn.execute(
            """UPDATE active_barriers
               SET expires_at = ?, last_confirmed_at = ?, confirmed_count = confirmed_count + 1
               WHERE barrier_id = ?""",
            (new_exp, now, barrier_id),
        )
        conn.execute(
            """INSERT INTO barrier_history
               (edge_id, scope, facility_name, facility_icon, reason, reported_by, notes, action, expires_at, created_at)
               VALUES (?, ?, ?, '🔁', ?, ?, 'Barrier confirmed still active (+24h).', 'confirmed', ?, ?)""",
            (row["edge_id"], row["scope"], row["location_label"] or row["edge_id"], row["reason"], confirmed_by, new_exp, now),
        )
        updated = conn.execute("SELECT * FROM active_barriers WHERE barrier_id = ?", (barrier_id,)).fetchone()
        return _row_to_dict(updated)


def verify_wheelchair_barrier(
    barrier_id: int,
    *,
    action: str,  # 'verify' | 'reject' | 'resolve'
    verified_by: str,
    notes: str = "",
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    if action not in ("verify", "reject", "resolve"):
        raise ValueError("action must be 'verify', 'reject', or 'resolve'")
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM active_barriers WHERE barrier_id = ?", (barrier_id,)).fetchone()
        if not row:
            raise ValueError(f"Barrier {barrier_id} not found.")
        edge = conn.execute("SELECT * FROM campus_edges WHERE id = ?", (row["edge_id"],)).fetchone()
        fac = conn.execute("SELECT * FROM facilities WHERE edge_id = ?", (row["edge_id"],)).fetchone()
        fac_name = fac["name"] if fac else (edge["label"] if edge else row["edge_id"])
        fac_icon = fac["icon"] if fac else "🚧"

        if action == "verify":
            conn.execute(
                """UPDATE active_barriers
                   SET verification_status = 'Verified', verified_by = ?, verified_at = ?,
                       expires_at = ?, last_confirmed_at = ?
                   WHERE barrier_id = ?""",
                (verified_by, now, utc_future_iso(get_barrier_ttl_hours()), now, barrier_id),
            )
            conn.execute(
                """INSERT INTO barrier_history
                   (edge_id, scope, facility_name, facility_icon, reason, reported_by, notes, image_reference, action, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'verified', ?)""",
                (row["edge_id"], row["scope"], fac_name, fac_icon, row["reason"], verified_by, notes or "Verified by staff/admin.", row["image_reference"], now),
            )
            return _row_to_dict(conn.execute("SELECT * FROM active_barriers WHERE barrier_id = ?", (barrier_id,)).fetchone())

        conn.execute("DELETE FROM active_barriers WHERE barrier_id = ?", (barrier_id,))
        hist_action = "rejected" if action == "reject" else "cleared"
        conn.execute(
            """INSERT INTO barrier_history
               (edge_id, scope, facility_name, facility_icon, reason, reported_by, notes, image_reference, action, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (row["edge_id"], row["scope"], fac_name, fac_icon, row["reason"], verified_by, notes or f"Barrier {hist_action}.", row["image_reference"], hist_action, now),
        )
        return {"barrierId": barrier_id, "edgeId": row["edge_id"], "status": hist_action}


def clear_barrier(
    edge_id: str,
    cleared_by: str = "Campus Admin",
    notes: str = "",
    *,
    scope: Optional[str] = "wheelchair",
    db_path: Optional[Path] = None,
) -> bool:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        edge = conn.execute("SELECT * FROM campus_edges WHERE id = ?", (edge_id,)).fetchone()
        if not edge:
            return False
        fac = conn.execute("SELECT * FROM facilities WHERE edge_id = ?", (edge_id,)).fetchone()
        fac_name = fac["name"] if fac else edge["label"]
        fac_icon = fac["icon"] if fac else "🚧"

        if scope is not None:
            if scope not in VALID_BARRIER_SCOPES:
                raise ValueError(f"Invalid barrier scope: {scope}")
            existing_rows = conn.execute(
                "SELECT * FROM active_barriers WHERE edge_id = ? AND scope = ?", (edge_id, scope)
            ).fetchall()
            conn.execute("DELETE FROM active_barriers WHERE edge_id = ? AND scope = ?", (edge_id, scope))
        else:
            existing_rows = conn.execute(
                "SELECT * FROM active_barriers WHERE edge_id = ?", (edge_id,)
            ).fetchall()
            conn.execute("DELETE FROM active_barriers WHERE edge_id = ?", (edge_id,))

        if scope is None:
            conn.execute("UPDATE campus_edges SET status = 'operational' WHERE id = ?", (edge_id,))

        for existing in existing_rows:
            conn.execute(
                """INSERT INTO barrier_history
                   (edge_id, scope, facility_name, facility_icon, reason, reported_by, notes, action, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'cleared', ?)""",
                (
                    edge_id,
                    existing["scope"] if "scope" in existing.keys() else (scope or "wheelchair"),
                    fac_name,
                    fac_icon,
                    existing["reason"],
                    cleared_by,
                    notes or existing["description"] or "",
                    now,
                ),
            )
        return len(existing_rows) > 0


def clear_all_barriers(*, scope: Optional[str] = None, db_path: Optional[Path] = None) -> None:
    with get_connection(db_path) as conn:
        if scope is not None:
            if scope not in VALID_BARRIER_SCOPES:
                raise ValueError(f"Invalid barrier scope: {scope}")
            conn.execute("DELETE FROM active_barriers WHERE scope = ?", (scope,))
            conn.execute("DELETE FROM barrier_history WHERE scope = ?", (scope,))
        else:
            conn.execute("DELETE FROM active_barriers")
            conn.execute("DELETE FROM barrier_history")
            conn.execute("UPDATE campus_edges SET status = 'operational'")


# ============================================================
# BLIND NAVIGATION OBSERVATIONS (ISOLATED LAYER)
# ============================================================

def _sync_blind_segment_barrier(conn: sqlite3.Connection, segment_id: Optional[str]) -> None:
    if not segment_id:
        return
    row = conn.execute(
        """SELECT * FROM obstacle_observations
           WHERE nav_mode = 'blind'
             AND route_segment_id = ?
             AND obstacle_type IN ('pit-hole', 'rock-debris', 'water-spill')
             AND verification_status IN ('Pending Verification', 'Verified')
             AND (verification_status = 'Pending Verification' OR route_blocked = 1)
           ORDER BY CASE verification_status WHEN 'Verified' THEN 0 ELSE 1 END, created_at DESC
           LIMIT 1""",
        (segment_id,),
    ).fetchone()

    if row:
        src_label = "Verified Blind Observation" if row["verification_status"] == "Verified" else "Blind Auto-Report (Pending)"
        _upsert_scoped_barrier(
            conn,
            edge_id=segment_id,
            scope="blind",
            reason=row["obstacle_type"],
            reported_by=row["reported_by"],
            notes=row["description"] or "",
            source=src_label,
            observation_id=row["observation_id"],
            verified_by=row["verified_by"],
            is_temporary=True,
            affects_wheelchair=False,
            affects_blind=True,
            verification_status=row["verification_status"],
        )
    else:
        existing = conn.execute(
            "SELECT * FROM active_barriers WHERE edge_id = ? AND scope = 'blind' AND observation_id IS NOT NULL",
            (segment_id,),
        ).fetchone()
        if existing:
            conn.execute("DELETE FROM active_barriers WHERE edge_id = ? AND scope = 'blind'", (segment_id,))
            now = utc_now_iso()
            edge = conn.execute("SELECT * FROM campus_edges WHERE id = ?", (segment_id,)).fetchone()
            fac = conn.execute("SELECT * FROM facilities WHERE edge_id = ?", (segment_id,)).fetchone()
            conn.execute(
                """INSERT INTO barrier_history
                   (edge_id, scope, facility_name, facility_icon, reason, reported_by, notes, action, created_at)
                   VALUES (?, 'blind', ?, ?, ?, 'Campus Admin', 'Blind observation resolved/rejected.', 'cleared', ?)""",
                (
                    segment_id,
                    fac["name"] if fac else (edge["label"] if edge else segment_id),
                    fac["icon"] if fac else "🚧",
                    existing["reason"],
                    now,
                ),
            )


def create_or_merge_observation(
    *,
    obstacle_type: str,
    description: str,
    image_reference: Optional[str],
    location: str,
    route_segment_id: Optional[str],
    confidence: float,
    reported_by: str,
    source: str,
    nav_mode: str = "blind",
    model_used: Optional[str] = None,
    change_type: str = "new_obstacle",
    notes: str = "",
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    if source not in ("AI Detection", "User Report"):
        raise ValueError("source must be 'AI Detection' or 'User Report'")
    if nav_mode != "blind" or "wheelchair" in (reported_by or "").lower():
        raise ValueError("Blind Navigation endpoint only accepts nav_mode='blind'. Use /api/barriers/report for Wheelchair barrier reports.")
    if change_type != "disappeared_obstacle" and obstacle_type not in REPORTABLE_BLIND_CATEGORIES:
        raise ValueError(
            f"Only pit, rock, or floor fluid hazards may be reported (received '{obstacle_type}')."
        )

    now = utc_now_iso()
    conf = round(max(0.0, min(1.0, float(confidence))), 3)

    with get_connection(db_path) as conn:
        valid_segment = None
        if route_segment_id:
            edge = conn.execute("SELECT * FROM campus_edges WHERE id = ?", (route_segment_id,)).fetchone()
            if edge:
                valid_segment = route_segment_id

        blind_barrier = None
        if valid_segment:
            blind_barrier = conn.execute(
                "SELECT * FROM active_barriers WHERE edge_id = ? AND scope = 'blind'", (valid_segment,)
            ).fetchone()

        if source == "AI Detection":
            if valid_segment:
                recent_dup = conn.execute(
                    """SELECT * FROM obstacle_observations
                       WHERE nav_mode = 'blind' AND route_segment_id = ? AND obstacle_type = ?
                         AND verification_status IN ('Pending Verification', 'Verified')
                       ORDER BY created_at DESC LIMIT 1""",
                    (valid_segment, obstacle_type),
                ).fetchone()
            else:
                recent_dup = conn.execute(
                    """SELECT * FROM obstacle_observations
                       WHERE nav_mode = 'blind' AND route_segment_id IS NULL AND location = ? AND obstacle_type = ?
                         AND verification_status IN ('Pending Verification', 'Verified')
                       ORDER BY created_at DESC LIMIT 1""",
                    (location, obstacle_type),
                ).fetchone()

            if recent_dup:
                new_count = int(recent_dup["duplicate_count"] or 1) + 1
                best_conf = max(float(recent_dup["confidence"] or 0.0), conf)
                conn.execute(
                    """UPDATE obstacle_observations
                       SET duplicate_count = ?, confidence = ?, notes = COALESCE(?, notes),
                           image_reference = COALESCE(?, image_reference)
                       WHERE observation_id = ?""",
                    (new_count, best_conf, notes or None, image_reference, recent_dup["observation_id"]),
                )
                if valid_segment and change_type != "disappeared_obstacle":
                    _sync_blind_segment_barrier(conn, valid_segment)
                updated = _row_to_dict(
                    conn.execute("SELECT * FROM obstacle_observations WHERE observation_id = ?", (recent_dup["observation_id"],)).fetchone()
                )
                updated["deduplicated"] = True
                return updated

            if change_type != "disappeared_obstacle":
                if blind_barrier:
                    change_type = "confirmed_existing_obstacle" if blind_barrier["reason"] == obstacle_type else "changed_obstacle"
                elif valid_segment:
                    prior_other = conn.execute(
                        """SELECT * FROM obstacle_observations
                           WHERE nav_mode = 'blind' AND route_segment_id = ? AND obstacle_type != ?
                             AND verification_status IN ('Pending Verification', 'Verified')
                           ORDER BY created_at DESC LIMIT 1""",
                        (valid_segment, obstacle_type),
                    ).fetchone()
                    if prior_other:
                        change_type = "changed_obstacle"

        is_blocking = 1 if (valid_segment and change_type != "disappeared_obstacle") else 0
        obs_id = f"OBS-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        conn.execute(
            """INSERT INTO obstacle_observations
               (observation_id, obstacle_type, description, image_reference, location, route_segment_id,
                confidence, reported_by, source, nav_mode, created_at, verification_status,
                verified_by, verified_at, change_type, model_used, affects_wheelchair, affects_blind, route_blocked, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'blind', ?, 'Pending Verification', NULL, NULL, ?, ?, 0, 1, ?, ?)""",
            (obs_id, obstacle_type, description, image_reference, location, valid_segment, conf, reported_by, source, now, change_type, model_used, is_blocking, notes),
        )
        if valid_segment and change_type != "disappeared_obstacle":
            _sync_blind_segment_barrier(conn, valid_segment)

        created = _row_to_dict(conn.execute("SELECT * FROM obstacle_observations WHERE observation_id = ?", (obs_id,)).fetchone())
        created["deduplicated"] = False
        return created


def record_clear_path_change_check(
    *,
    route_segment_id: Optional[str],
    location: str,
    confidence: float,
    image_reference: Optional[str] = None,
    model_used: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    if not route_segment_id or confidence < 0.65:
        return None
    with get_connection(db_path) as conn:
        active_or_verified = conn.execute(
            "SELECT * FROM active_barriers WHERE edge_id = ? AND scope = 'blind'", (route_segment_id,)
        ).fetchone()
        if not active_or_verified:
            return None
        existing_disappear = conn.execute(
            """SELECT * FROM obstacle_observations
               WHERE nav_mode = 'blind' AND route_segment_id = ? AND change_type = 'disappeared_obstacle'
                 AND verification_status = 'Pending Verification'""",
            (route_segment_id,),
        ).fetchone()
        if existing_disappear:
            return None

    return create_or_merge_observation(
        obstacle_type="possible-clearance",
        description=f"AI observed clear path where Blind hazard ({active_or_verified['reason']}) was active.",
        image_reference=image_reference,
        location=location,
        route_segment_id=route_segment_id,
        confidence=confidence,
        reported_by="VisionRoute Change Detector",
        source="AI Detection",
        nav_mode="blind",
        model_used=model_used,
        change_type="disappeared_obstacle",
        notes="Environmental Change Detection: possible disappearance of Blind obstacle.",
        db_path=db_path,
    )


def list_observations(
    *,
    status: Optional[str] = None,
    source: Optional[str] = None,
    nav_mode: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    clauses = ["o.nav_mode = 'blind'"] if not nav_mode or nav_mode == "blind" else ["o.nav_mode = ?"]
    params: List[Any] = []
    if nav_mode and nav_mode != "blind":
        params.append(nav_mode)
    if status and status != "ALL":
        clauses.append("o.verification_status = ?")
        params.append(status)
    if source and source != "ALL":
        clauses.append("o.source = ?")
        params.append(source)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT o.*, e.label AS edge_label, e.status AS edge_status,
               nf.name AS from_name, nt.name AS to_name
        FROM obstacle_observations o
        LEFT JOIN campus_edges e ON o.route_segment_id = e.id
        LEFT JOIN campus_nodes nf ON e.from_node = nf.id
        LEFT JOIN campus_nodes nt ON e.to_node = nt.id
        {where_sql}
        ORDER BY CASE o.verification_status WHEN 'Pending Verification' THEN 0 ELSE 1 END, o.created_at DESC
        LIMIT 200
    """
    with get_connection(db_path) as conn:
        return [_row_to_dict(r) for r in conn.execute(sql, params)]


def admin_update_observation(
    observation_id: str,
    *,
    action: Optional[str] = None,
    obstacle_type: Optional[str] = None,
    description: Optional[str] = None,
    location: Optional[str] = None,
    route_segment_id: Optional[str] = None,
    verified_by: str = "Campus Admin",
    block_route: Optional[bool] = None,
    notes: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        obs = conn.execute("SELECT * FROM obstacle_observations WHERE observation_id = ?", (observation_id,)).fetchone()
        if not obs:
            raise ValueError(f"Observation not found: {observation_id}")

        old_segment = obs["route_segment_id"]
        updates: List[str] = []
        params: List[Any] = []

        if obstacle_type is not None:
            updates.append("obstacle_type = ?")
            params.append(obstacle_type)
        if description is not None:
            updates.append("description = ?")
            params.append(description)
        if location is not None:
            updates.append("location = ?")
            params.append(location)
        if route_segment_id is not None:
            seg = route_segment_id.strip() or None
            if seg:
                edge = conn.execute("SELECT id FROM campus_edges WHERE id = ?", (seg,)).fetchone()
                if not edge:
                    raise ValueError(f"Invalid route_segment_id: {seg}")
            updates.append("route_segment_id = ?")
            params.append(seg)
        if notes is not None:
            updates.append("notes = ?")
            params.append(notes)

        effective_type = obstacle_type if obstacle_type is not None else obs["obstacle_type"]
        effective_segment = (route_segment_id.strip() or None) if route_segment_id is not None else obs["route_segment_id"]

        if action == "approve":
            is_clear = obs["change_type"] == "disappeared_obstacle" or effective_type == "possible-clearance"
            should_block = 0 if (is_clear or block_route is False) else (1 if effective_segment else 0)
            updates.extend(["verification_status = 'Verified'", "verified_by = ?", "verified_at = ?", "route_blocked = ?"])
            params.extend([verified_by, now, should_block])
        elif action == "reject":
            updates.extend(["verification_status = 'Rejected'", "verified_by = ?", "verified_at = ?", "route_blocked = 0"])
            params.extend([verified_by, now])
        elif action == "resolve":
            updates.extend(["verification_status = 'Resolved'", "verified_by = ?", "verified_at = ?", "route_blocked = 0"])
            params.extend([verified_by, now])
        elif action == "block_route":
            if not effective_segment:
                raise ValueError("Assign a route segment before marking Blind route unavailable.")
            if obs["verification_status"] != "Verified":
                updates.extend(["verification_status = 'Verified'", "verified_by = ?", "verified_at = ?"])
                params.extend([verified_by, now])
            updates.append("route_blocked = 1")
        elif action == "unblock_route":
            updates.append("route_blocked = 0")

        if updates:
            params.append(observation_id)
            conn.execute(f"UPDATE obstacle_observations SET {', '.join(updates)} WHERE observation_id = ?", params)

        updated_obs = _row_to_dict(
            conn.execute("SELECT * FROM obstacle_observations WHERE observation_id = ?", (observation_id,)).fetchone()
        )
        seg = updated_obs.get("route_segment_id")

        if action == "approve" and seg and updated_obs.get("change_type") == "disappeared_obstacle":
            conn.execute(
                """UPDATE obstacle_observations
                   SET verification_status = 'Resolved', route_blocked = 0, verified_by = ?, verified_at = ?
                   WHERE nav_mode = 'blind' AND route_segment_id = ? AND observation_id != ?
                     AND verification_status IN ('Pending Verification', 'Verified')""",
                (verified_by, now, seg, observation_id),
            )
            conn.execute("DELETE FROM active_barriers WHERE edge_id = ? AND scope = 'blind'", (seg,))
        else:
            if old_segment and old_segment != seg:
                _sync_blind_segment_barrier(conn, old_segment)
            if seg:
                _sync_blind_segment_barrier(conn, seg)

        return updated_obs


def create_assistance_request(
    *,
    module: str,
    location: str,
    route_segment_id: Optional[str],
    reason: str,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    req_id = f"HELP-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:5].upper()}"
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """INSERT INTO assistance_requests
               (request_id, module, location, route_segment_id, reason, status, created_at)
               VALUES (?, ?, ?, ?, ?, 'Open', ?)""",
            (req_id, module, location, route_segment_id or None, reason, now),
        )
        row = conn.execute("SELECT * FROM assistance_requests WHERE request_id = ?", (req_id,)).fetchone()
        return _row_to_dict(row)


def list_assistance_requests(db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    with get_connection(db_path) as conn:
        return [_row_to_dict(r) for r in conn.execute("SELECT * FROM assistance_requests ORDER BY created_at DESC LIMIT 50")]


# ============================================================
# ROUTE ENGINE — A* SEARCH (Two Strictly Isolated Map Layers)
# ============================================================

def compute_accessible_route(
    *,
    source: str,
    destination: str,
    mode: str = "wheelchair",
    step_free: bool = True,
    max_slope: float = 10.0,
    min_width: float = 75.0,
    avoid_segments: Optional[List[str]] = None,
    record_usage: bool = False,
    profile: str = "manual",
    user_role: str = "wheelchair_user",
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    import time
    t0 = time.perf_counter()
    avoid_set = set(avoid_segments or [])
    route_scope = "blind" if mode == "blind" else "wheelchair"
    with get_connection(db_path) as conn:
        expire_stale_barriers_in_conn(conn)
        nodes = {r["id"]: _row_to_dict(r) for r in conn.execute("SELECT * FROM campus_nodes")}
        if source not in nodes or destination not in nodes:
            raise ValueError("Invalid source or destination node ID.")
        if source == destination:
            return {"found": False, "sameNode": True, "algorithm": "A*", "message": "Start and destination are the same location."}

        edges_rows = [_row_to_dict(r) for r in conn.execute("SELECT * FROM campus_edges")]
        active_barriers = {
            r["edge_id"]: _row_to_dict(r)
            for r in conn.execute("SELECT * FROM active_barriers WHERE scope = ?", (route_scope,))
        }

        blind_obs_by_seg: Dict[str, List[Dict[str, Any]]] = {}
        if route_scope == "blind":
            for r in conn.execute(
                """SELECT * FROM obstacle_observations
                   WHERE nav_mode = 'blind'
                     AND route_segment_id IS NOT NULL
                     AND obstacle_type IN ('pit-hole', 'rock-debris', 'water-spill')
                     AND verification_status IN ('Pending Verification', 'Verified')"""
            ):
                blind_obs_by_seg.setdefault(r["route_segment_id"], []).append(_row_to_dict(r))

    adj: Dict[str, List[Dict[str, Any]]] = {nid: [] for nid in nodes}
    blocked_list: List[Dict[str, Any]] = []
    min_scale = float("inf")
    min_cross_floor = float("inf")

    for edge in edges_rows:
        eid = edge["id"]
        edge["stepFree"] = bool(edge["step_free"])
        edge["from"] = edge["from_node"]
        edge["to"] = edge["to_node"]

        n_a = nodes.get(edge["from_node"])
        n_b = nodes.get(edge["to_node"])
        if n_a and n_b:
            pix_d = math.hypot(n_a["x"] - n_b["x"], n_a["y"] - n_b["y"])
            if pix_d > 0:
                min_scale = min(min_scale, float(edge["distance"]) / pix_d)
            if n_a["floor"] != n_b["floor"]:
                min_cross_floor = min(min_cross_floor, float(edge["distance"]))

        if eid in avoid_set:
            continue
        if edge["status"] != "operational":
            blocked_list.append({"edgeId": eid, "label": edge["label"], "reason": "marked unavailable"})
            continue
        if eid in active_barriers:
            b = active_barriers[eid]
            blocked_list.append({"edgeId": eid, "label": edge["label"], "reason": b["reason"]})
            continue
        if route_scope == "blind" and eid in blind_obs_by_seg:
            active_obs = [
                o for o in blind_obs_by_seg[eid]
                if o["verification_status"] == "Pending Verification" or o.get("route_blocked", 1) == 1
            ]
            if active_obs:
                blocked_list.append({"edgeId": eid, "label": edge["label"], "reason": active_obs[0]["obstacle_type"]})
                continue

        if step_free and not edge["stepFree"]:
            continue
        if edge["slope"] > max_slope:
            continue
        if edge["width"] < min_width:
            continue

        adj[edge["from_node"]].append({"to": edge["to_node"], "weight": float(edge["distance"]), "edge": edge})
        adj[edge["to_node"]].append({"to": edge["from_node"], "weight": float(edge["distance"]), "edge": edge})

    if min_scale == float("inf"):
        min_scale = 0.0
    if min_cross_floor == float("inf"):
        min_cross_floor = 0.0

    dest_node = nodes[destination]

    def heuristic(nid: str) -> float:
        n = nodes[nid]
        h_euclid = math.hypot(n["x"] - dest_node["x"], n["y"] - dest_node["y"]) * min_scale
        if n["floor"] != dest_node["floor"]:
            return max(h_euclid, min_cross_floor)
        return h_euclid

    g_score: Dict[str, float] = {nid: float("inf") for nid in nodes}
    g_score[source] = 0.0
    prev: Dict[str, str] = {}
    prev_edge: Dict[str, Dict[str, Any]] = {}
    closed = set()
    heap: List[Tuple[float, float, str]] = [(heuristic(source), 0.0, source)]
    explored = 0

    while heap:
        _, g_cur, u = heapq.heappop(heap)
        if u in closed:
            continue
        closed.add(u)
        explored += 1
        if u == destination:
            break
        for nb in adj[u]:
            v = nb["to"]
            if v in closed:
                continue
            tentative = g_cur + nb["weight"]
            if tentative < g_score[v]:
                g_score[v] = tentative
                prev[v] = u
                prev_edge[v] = nb["edge"]
                heapq.heappush(heap, (tentative + heuristic(v), tentative, v))

    compute_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    if g_score[destination] == float("inf"):
        return {
            "found": False,
            "mode": route_scope,
            "algorithm": "A*",
            "nodesExplored": explored,
            "computeMs": compute_ms,
            "path": [],
            "edges": [],
            "totalDistance": 0,
            "blockedFacilities": blocked_list,
            "message": "No verified safe route is currently available. AccessRoute refuses to suggest blocked or unsafe stair/hazard pathways.",
        }

    path: List[str] = []
    edges_out: List[Dict[str, Any]] = []
    cur = destination
    while cur != source:
        path.insert(0, cur)
        e = prev_edge[cur]
        e_copy = dict(e)
        e_copy["verifiedObservations"] = (
            [o for o in blind_obs_by_seg.get(e["id"], []) if o["verification_status"] == "Verified"]
            if route_scope == "blind"
            else []
        )
        edges_out.insert(0, e_copy)
        cur = prev[cur]
    path.insert(0, source)

    has_lift = any(e["type"] == "lift" for e in edges_out)
    buildings_visited: List[str] = []
    for nid in path:
        bid = nodes[nid].get("building_id")
        if bid and (not buildings_visited or buildings_visited[-1] != bid):
            buildings_visited.append(bid)

    if record_usage:
        record_route_usage(
            source=source,
            destination=destination,
            mode=route_scope,
            profile=profile,
            total_distance=g_score[destination],
            step_count=len(edges_out),
            has_lift_transition=has_lift,
            algorithm="A*",
            user_role=user_role,
            db_path=db_path,
        )

    return {
        "found": True,
        "mode": route_scope,
        "algorithm": "A*",
        "nodesExplored": explored,
        "computeMs": compute_ms,
        "hasLiftTransition": has_lift,
        "buildingsVisited": buildings_visited,
        "path": path,
        "edges": edges_out,
        "totalDistance": g_score[destination],
        "blockedFacilities": blocked_list,
    }


# ============================================================
# MAP EDITOR CRUD (Add / Update / Delete Landmarks & Paths)
# ============================================================

def upsert_node(
    *,
    node_id: str,
    name: str,
    floor: int = 0,
    x: float = 200.0,
    y: float = 200.0,
    node_type: str = "room",
    emoji: str = "📍",
    accessible_notes: str = "",
    building_id: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    nid = node_id.strip().lower().replace(" ", "-")
    if not nid or not name.strip():
        raise ValueError("Node ID and name are required.")
    floor_val = 1 if int(floor) == 1 else 0
    x_val = max(20.0, min(1100.0, float(x)))
    y_val = max(55.0, min(685.0, float(y)))
    with get_connection(db_path) as conn:
        existing = conn.execute("SELECT id FROM campus_nodes WHERE id = ?", (nid,)).fetchone()
        if existing:
            conn.execute(
                """UPDATE campus_nodes
                   SET name = ?, floor = ?, x = ?, y = ?, type = ?, emoji = ?, accessible_notes = ?, building_id = ?
                   WHERE id = ?""",
                (name.strip(), floor_val, x_val, y_val, node_type.strip() or "room", emoji.strip() or "📍", accessible_notes.strip(), building_id or None, nid),
            )
            action = "updated"
        else:
            conn.execute(
                """INSERT INTO campus_nodes (id, name, floor, x, y, type, emoji, accessible_notes, building_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (nid, name.strip(), floor_val, x_val, y_val, node_type.strip() or "room", emoji.strip() or "📍", accessible_notes.strip(), building_id or None),
            )
            action = "created"
        _sync_active_map_snapshot(conn)
    return {"action": action, "id": nid}


def delete_node(node_id: str, *, db_path: Optional[Path] = None) -> bool:
    nid = node_id.strip()
    with get_connection(db_path) as conn:
        edges = conn.execute(
            "SELECT id FROM campus_edges WHERE from_node = ? OR to_node = ?",
            (nid, nid),
        ).fetchall()
        for row in edges:
            eid = row["id"]
            conn.execute("DELETE FROM facilities WHERE edge_id = ?", (eid,))
            conn.execute("DELETE FROM active_barriers WHERE edge_id = ?", (eid,))
        conn.execute("DELETE FROM campus_edges WHERE from_node = ? OR to_node = ?", (nid, nid))
        cur = conn.execute("DELETE FROM campus_nodes WHERE id = ?", (nid,))
        _sync_active_map_snapshot(conn)
        return cur.rowcount > 0


def upsert_edge(
    *,
    edge_id: str,
    from_node: str,
    to_node: str,
    edge_type: str = "corridor",
    distance: float = 10.0,
    slope: float = 0.0,
    width: float = 150.0,
    step_free: bool = True,
    label: str = "",
    tactile_guidance: str = "",
    hazard_note: str = "",
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    eid = edge_id.strip().lower().replace(" ", "-")
    if not eid or not from_node or not to_node or from_node == to_node:
        raise ValueError("Edge ID and two different endpoints are required.")
    dist_val = max(1.0, float(distance))
    slope_val = max(0.0, min(30.0, float(slope)))
    width_val = max(50.0, min(400.0, float(width)))
    sf_val = 1 if step_free else 0
    lbl = label.strip() or f"{edge_type.title()} ({dist_val:.0f} m)"
    with get_connection(db_path) as conn:
        n1 = conn.execute("SELECT id FROM campus_nodes WHERE id = ?", (from_node,)).fetchone()
        n2 = conn.execute("SELECT id FROM campus_nodes WHERE id = ?", (to_node,)).fetchone()
        if not n1 or not n2:
            raise ValueError("Both 'From' and 'To' landmarks must exist on the map.")
        existing = conn.execute("SELECT id FROM campus_edges WHERE id = ?", (eid,)).fetchone()
        if existing:
            conn.execute(
                """UPDATE campus_edges
                   SET from_node = ?, to_node = ?, type = ?, distance = ?, slope = ?, width = ?,
                       step_free = ?, label = ?, tactile_guidance = ?, hazard_note = ?
                   WHERE id = ?""",
                (from_node, to_node, edge_type.strip() or "corridor", dist_val, slope_val, width_val, sf_val, lbl, tactile_guidance.strip(), hazard_note.strip(), eid),
            )
            action = "updated"
        else:
            conn.execute(
                """INSERT INTO campus_edges (id, from_node, to_node, type, distance, slope, width, step_free, label, tactile_guidance, hazard_note, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'operational')""",
                (eid, from_node, to_node, edge_type.strip() or "corridor", dist_val, slope_val, width_val, sf_val, lbl, tactile_guidance.strip(), hazard_note.strip()),
            )
            action = "created"
        _sync_active_map_snapshot(conn)
    return {"action": action, "id": eid}


def delete_edge(edge_id: str, *, db_path: Optional[Path] = None) -> bool:
    eid = edge_id.strip()
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM facilities WHERE edge_id = ?", (eid,))
        conn.execute("DELETE FROM active_barriers WHERE edge_id = ?", (eid,))
        cur = conn.execute("DELETE FROM campus_edges WHERE id = ?", (eid,))
        _sync_active_map_snapshot(conn)
        return cur.rowcount > 0


# ============================================================
# MULTI-MAP STORAGE & SWITCHING ("Add Map" Feature)
# ============================================================

DEFAULT_MAP_ID = "main-campus"


def _slugify_map_id(raw: str) -> str:
    cleaned = "".join(ch.lower() if (ch.isalnum() or ch in ("-", "_")) else "-" for ch in str(raw or "").strip())
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return cleaned.strip("-_")[:64]


def _get_active_map_id_in_conn(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT value FROM app_settings WHERE key = 'active_map_id'").fetchone()
    return row["value"] if row and row["value"] else DEFAULT_MAP_ID


def _snapshot_live_graph(conn: sqlite3.Connection) -> Tuple[str, str, str]:
    nodes = [_row_to_dict(r) for r in conn.execute("SELECT * FROM campus_nodes ORDER BY floor, id")]
    edges = [_row_to_dict(r) for r in conn.execute("SELECT * FROM campus_edges ORDER BY id")]
    facs = [_row_to_dict(r) for r in conn.execute("SELECT edge_id, name, icon, type, location FROM facilities ORDER BY id")]
    return json.dumps(nodes), json.dumps(edges), json.dumps(facs)


def _ensure_default_map_snapshot(conn: sqlite3.Connection) -> None:
    count = conn.execute("SELECT COUNT(*) FROM campus_maps").fetchone()[0]
    if count == 0:
        now = utc_now_iso()
        nj, ej, fj = _snapshot_live_graph(conn)
        conn.execute(
            """INSERT OR IGNORE INTO campus_maps
               (id, name, description, nodes_json, edges_json, facilities_json, created_by, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 'system', ?, ?)""",
            (DEFAULT_MAP_ID, "Main Campus (5 Buildings)", "Default surveyed 5-building campus accessibility map.", nj, ej, fj, now, now),
        )
        conn.execute(
            "INSERT OR REPLACE INTO app_settings (key, value) VALUES ('active_map_id', ?)",
            (DEFAULT_MAP_ID,),
        )


def _sync_active_map_snapshot(conn: sqlite3.Connection) -> None:
    _ensure_default_map_snapshot(conn)
    active_id = _get_active_map_id_in_conn(conn)
    nj, ej, fj = _snapshot_live_graph(conn)
    conn.execute(
        """UPDATE campus_maps
           SET nodes_json = ?, edges_json = ?, facilities_json = ?, updated_at = ?
           WHERE id = ?""",
        (nj, ej, fj, utc_now_iso(), active_id),
    )


def _list_maps_in_conn(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    active_id = _get_active_map_id_in_conn(conn)
    rows = conn.execute("SELECT * FROM campus_maps ORDER BY created_at ASC").fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        try:
            nc = len(json.loads(r["nodes_json"] or "[]"))
        except Exception:
            nc = 0
        try:
            ec = len(json.loads(r["edges_json"] or "[]"))
        except Exception:
            ec = 0
        out.append({
            "id": r["id"],
            "name": r["name"],
            "description": r["description"] or "",
            "nodeCount": nc,
            "edgeCount": ec,
            "isActive": r["id"] == active_id,
            "createdBy": r["created_by"] or "",
            "createdAt": r["created_at"],
            "updatedAt": r["updated_at"],
        })
    return out


def list_maps(*, db_path: Optional[Path] = None) -> Dict[str, Any]:
    with get_connection(db_path) as conn:
        _ensure_default_map_snapshot(conn)
        return {"activeMapId": _get_active_map_id_in_conn(conn), "maps": _list_maps_in_conn(conn)}


def _load_map_into_live_tables(conn: sqlite3.Connection, row: sqlite3.Row) -> None:
    nodes = json.loads(row["nodes_json"] or "[]")
    edges = json.loads(row["edges_json"] or "[]")
    facs = json.loads(row["facilities_json"] or "[]")
    # SQLite only honors PRAGMA foreign_keys = OFF outside an active transaction
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("DELETE FROM active_barriers")
        conn.execute("DELETE FROM facilities")
        conn.execute("DELETE FROM campus_edges")
        conn.execute("DELETE FROM campus_nodes")
        for n in nodes:
            conn.execute(
                """INSERT OR REPLACE INTO campus_nodes (id, name, floor, x, y, type, emoji, accessible_notes, building_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    n["id"], n["name"], int(n.get("floor", 0)), float(n.get("x", 200)), float(n.get("y", 200)),
                    n.get("type") or "room", n.get("emoji") or "📍", n.get("accessible_notes") or "", n.get("building_id"),
                ),
            )
        for e in edges:
            conn.execute(
                """INSERT OR REPLACE INTO campus_edges (id, from_node, to_node, type, distance, slope, width, step_free, label, tactile_guidance, hazard_note, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    e["id"], e["from_node"], e["to_node"], e.get("type") or "corridor",
                    float(e.get("distance", 10)), float(e.get("slope", 0)), float(e.get("width", 150)),
                    int(e.get("step_free", 1)), e.get("label") or "", e.get("tactile_guidance") or "",
                    e.get("hazard_note") or "", e.get("status") or "operational",
                ),
            )
        for f in facs:
            conn.execute(
                "INSERT OR IGNORE INTO facilities (edge_id, name, icon, type, location) VALUES (?, ?, ?, ?, ?)",
                (f["edge_id"], f["name"], f.get("icon") or "📍", f.get("type") or "Facility", f.get("location") or ""),
            )
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('active_map_id', ?)", (row["id"],))
        conn.commit()
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def create_map(
    *,
    map_id: str,
    name: str,
    description: str = "",
    template: str = "blank",
    activate: bool = True,
    created_by: str = "admin",
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    mid = _slugify_map_id(map_id or name)
    clean_name = str(name or "").strip()
    if not mid or not clean_name:
        raise ValueError("Map ID and Map Name are required.")
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        _ensure_default_map_snapshot(conn)
        _sync_active_map_snapshot(conn)
        if conn.execute("SELECT id FROM campus_maps WHERE id = ?", (mid,)).fetchone():
            raise ValueError(f"A map with ID '{mid}' already exists.")
        if template == "copy":
            nj, ej, fj = _snapshot_live_graph(conn)
        else:
            starter_nodes = [
                {
                    "id": "main-gate",
                    "name": "Main Entrance",
                    "floor": 0,
                    "x": 160,
                    "y": 620,
                    "type": "entrance",
                    "emoji": "🏛️",
                    "accessible_notes": "Starter entrance landmark — click map to add more landmarks.",
                    "building_id": None,
                },
                {
                    "id": "lift-gf",
                    "name": "Passenger Lift (GF)",
                    "floor": 0,
                    "x": 240,
                    "y": 240,
                    "type": "lift",
                    "emoji": "🛗",
                    "accessible_notes": "Starter Ground Floor lift.",
                    "building_id": None,
                },
                {
                    "id": "lift-1f",
                    "name": "Passenger Lift (1F)",
                    "floor": 1,
                    "x": 680,
                    "y": 240,
                    "type": "lift",
                    "emoji": "🛗",
                    "accessible_notes": "Starter First Floor lift.",
                    "building_id": None,
                },
            ]
            starter_edges = [
                {
                    "id": "e1",
                    "from_node": "main-gate",
                    "to_node": "lift-gf",
                    "type": "ramp",
                    "distance": 20,
                    "slope": 5.0,
                    "width": 150,
                    "step_free": 1,
                    "label": "Entry Ramp (5% slope)",
                    "tactile_guidance": "Accessible entry ramp to passenger lift.",
                    "hazard_note": "",
                    "status": "operational",
                },
                {
                    "id": "e2",
                    "from_node": "lift-gf",
                    "to_node": "lift-1f",
                    "type": "lift",
                    "distance": 8,
                    "slope": 0,
                    "width": 110,
                    "step_free": 1,
                    "label": "Passenger Lift (GF to 1F)",
                    "tactile_guidance": "Step-free elevator between floors.",
                    "hazard_note": "",
                    "status": "operational",
                },
            ]
            starter_facs = [
                {"edge_id": "e1", "name": "Entry Ramp", "icon": "♿", "type": "Ramp", "location": clean_name},
                {"edge_id": "e2", "name": "Passenger Lift", "icon": "🛗", "type": "Lift", "location": clean_name},
            ]
            nj, ej, fj = json.dumps(starter_nodes), json.dumps(starter_edges), json.dumps(starter_facs)

        conn.execute(
            """INSERT INTO campus_maps
               (id, name, description, nodes_json, edges_json, facilities_json, created_by, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (mid, clean_name, str(description or "").strip(), nj, ej, fj, created_by, now, now),
        )
        if activate:
            row = conn.execute("SELECT * FROM campus_maps WHERE id = ?", (mid,)).fetchone()
            _load_map_into_live_tables(conn, row)
    return {"id": mid, "name": clean_name, "activated": bool(activate)}


def activate_map(map_id: str, *, db_path: Optional[Path] = None) -> Dict[str, Any]:
    mid = str(map_id or "").strip()
    with get_connection(db_path) as conn:
        _ensure_default_map_snapshot(conn)
        _sync_active_map_snapshot(conn)
        row = conn.execute("SELECT * FROM campus_maps WHERE id = ?", (mid,)).fetchone()
        if not row:
            raise ValueError(f"Map '{mid}' not found.")
        _load_map_into_live_tables(conn, row)
    return {"activeMapId": mid, "name": row["name"]}


def delete_map(map_id: str, *, db_path: Optional[Path] = None) -> bool:
    mid = str(map_id or "").strip()
    with get_connection(db_path) as conn:
        _ensure_default_map_snapshot(conn)
        total = conn.execute("SELECT COUNT(*) FROM campus_maps").fetchone()[0]
        if total <= 1:
            raise ValueError("Cannot delete the only remaining campus map.")
        target = conn.execute("SELECT id FROM campus_maps WHERE id = ?", (mid,)).fetchone()
        if not target:
            return False
        active_id = _get_active_map_id_in_conn(conn)
        if mid == active_id:
            fallback = conn.execute("SELECT * FROM campus_maps WHERE id != ? ORDER BY created_at ASC LIMIT 1", (mid,)).fetchone()
            _load_map_into_live_tables(conn, fallback)
        cur = conn.execute("DELETE FROM campus_maps WHERE id = ?", (mid,))
        return cur.rowcount > 0
