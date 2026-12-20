// ============================================================
// AccessRoute — Shared Campus Data, A* Routing, Auth & SVG Engine
// Used across Admin/Staff Console, Wheelchair Navigator & VisionRoute
// ============================================================

(function (global) {
    'use strict';

    const FALLBACK_BUILDINGS = [
        { id: 'bldg-academic',   code: 'BLDG-A', name: 'Block A: Main Academic Block',       emoji: '🏛️', floors: 2 },
        { id: 'bldg-library',    code: 'BLDG-B', name: 'Block B: Central Library Complex',   emoji: '📚', floors: 2 },
        { id: 'bldg-labs',       code: 'BLDG-C', name: 'Block C: Science & Seminar Wing',    emoji: '🔬', floors: 2 },
        { id: 'bldg-union',      code: 'BLDG-D', name: 'Block D: Student Union & Cafeteria', emoji: '☕', floors: 1 },
        { id: 'bldg-auditorium', code: 'BLDG-E', name: 'Block E: Auditorium & Hostel Annex', emoji: '🎭', floors: 2 },
    ];

    const FALLBACK_NODES = {
        'main-gate':          { id: 'main-gate',          name: 'Main Gate',               floor: 0, x: 120,  y: 510, type: 'entrance', emoji: '🏛️', building_id: 'bldg-academic',   accessible_notes: 'Main accessible entrance with tactile guiding strip leading north.' },
        'gf-corridor-s':      { id: 'gf-corridor-s',      name: 'South Corridor',          floor: 0, x: 230,  y: 430, type: 'junction', emoji: '◉',  building_id: 'bldg-academic',   accessible_notes: 'Four-way ground corridor junction.' },
        'gf-corridor-c':      { id: 'gf-corridor-c',      name: 'Central Lobby',           floor: 0, x: 230,  y: 310, type: 'junction', emoji: '◉',  building_id: 'bldg-academic',   accessible_notes: 'Central indoor lobby serving classrooms and library.' },
        'gf-corridor-n':      { id: 'gf-corridor-n',      name: 'North Corridor',          floor: 0, x: 230,  y: 190, type: 'junction', emoji: '◉',  building_id: 'bldg-academic',   accessible_notes: 'North junction leading to Passenger Lift and Stairs.' },
        'classroom-101':      { id: 'classroom-101',      name: 'Classroom 101',           floor: 0, x: 80,   y: 240, type: 'room',     emoji: '📖', building_id: 'bldg-academic',   accessible_notes: 'Single-leaf doorway (90 cm width) on left side.' },
        'classroom-102':      { id: 'classroom-102',      name: 'Classroom 102',           floor: 0, x: 80,   y: 370, type: 'room',     emoji: '✏️', building_id: 'bldg-academic',   accessible_notes: 'Doorway width 85 cm on left side.' },
        'gf-lift':            { id: 'gf-lift',            name: 'Lift (Ground)',           floor: 0, x: 170,  y: 105, type: 'lift',     emoji: '🛗', building_id: 'bldg-academic',   accessible_notes: 'Ground floor elevator lobby.' },
        'gf-stairs':          { id: 'gf-stairs',          name: 'Stairs (Ground)',         floor: 0, x: 240,  y: 105, type: 'stairs',   emoji: '🪜', building_id: 'bldg-academic',   accessible_notes: 'Bottom of Main Staircase. Caution: steps ahead.' },
        'gf-ramp':            { id: 'gf-ramp',            name: 'Outdoor Ramp (Ground)',   floor: 0, x: 370,  y: 430, type: 'ramp',     emoji: '♿', building_id: 'bldg-academic',   accessible_notes: 'South-side 8% ramp base with bilateral handrails.' },
        'ff-lift':            { id: 'ff-lift',            name: 'Lift (First)',            floor: 1, x: 630,  y: 105, type: 'lift',     emoji: '🛗', building_id: 'bldg-academic',   accessible_notes: 'First floor elevator exit opening into North Corridor (1F).' },
        'ff-stairs':          { id: 'ff-stairs',          name: 'Stairs (First)',          floor: 1, x: 700,  y: 105, type: 'stairs',   emoji: '🪜', building_id: 'bldg-academic',   accessible_notes: 'First floor top landing of Main Staircase.' },
        'ff-ramp':            { id: 'ff-ramp',            name: 'Outdoor Ramp (First)',    floor: 1, x: 870,  y: 190, type: 'ramp',     emoji: '♿', building_id: 'bldg-academic',   accessible_notes: 'First floor top landing of Outdoor Ramp.' },
        'ff-corridor-n':      { id: 'ff-corridor-n',      name: 'North Corridor (1F)',     floor: 1, x: 710,  y: 190, type: 'junction', emoji: '◉',  building_id: 'bldg-academic',   accessible_notes: 'First floor north hallway.' },
        'ff-corridor-c':      { id: 'ff-corridor-c',      name: 'Central Corridor (1F)',   floor: 1, x: 710,  y: 310, type: 'junction', emoji: '◉',  building_id: 'bldg-academic',   accessible_notes: 'First floor central corridor.' },
        'ff-corridor-s':      { id: 'ff-corridor-s',      name: 'South Corridor (1F)',     floor: 1, x: 710,  y: 430, type: 'junction', emoji: '◉',  building_id: 'bldg-academic',   accessible_notes: 'First floor south hallway.' },
        'faculty-office':     { id: 'faculty-office',     name: 'Faculty Office',          floor: 1, x: 870,  y: 430, type: 'room',     emoji: '👨‍🏫', building_id: 'bldg-academic',   accessible_notes: 'Faculty Office 80 cm doorway.' },

        'library':            { id: 'library',            name: 'Library',                 floor: 0, x: 390,  y: 240, type: 'room',     emoji: '📚', building_id: 'bldg-library',    accessible_notes: 'Library entrance via gentle 3% ramp and 100 cm door.' },
        'lib-lift-gf':        { id: 'lib-lift-gf',        name: 'Library Lift (GF)',       floor: 0, x: 405,  y: 140, type: 'lift',     emoji: '🛗', building_id: 'bldg-library',    accessible_notes: 'Library Ground Floor Lift lobby.' },
        'lib-lift-ff':        { id: 'lib-lift-ff',        name: 'Library Lift (1F)',       floor: 1, x: 995,  y: 140, type: 'lift',     emoji: '🛗', building_id: 'bldg-library',    accessible_notes: 'Library First Floor Lift exit.' },
        'lib-reading-hall':   { id: 'lib-reading-hall',   name: 'Library Reading Hall',    floor: 1, x: 1005, y: 245, type: 'room',     emoji: '📖', building_id: 'bldg-library',    accessible_notes: 'Accessible reading hall on 1F.' },

        'lab-201':            { id: 'lab-201',            name: 'Computer Lab 201',        floor: 1, x: 570,  y: 240, type: 'room',     emoji: '💻', building_id: 'bldg-labs',       accessible_notes: 'Computer Lab 201 with 90 cm door.' },
        'lab-202':            { id: 'lab-202',            name: 'Electronics Lab 202',     floor: 1, x: 570,  y: 370, type: 'room',     emoji: '🔬', building_id: 'bldg-labs',       accessible_notes: 'Narrower 75 cm doorway; proceed carefully.' },
        'seminar-hall':       { id: 'seminar-hall',       name: 'Seminar Hall',            floor: 1, x: 870,  y: 310, type: 'room',     emoji: '🎓', building_id: 'bldg-labs',       accessible_notes: 'Double-door 120 cm entrance to Seminar Hall.' },
        'labs-innovation-hub':{ id: 'labs-innovation-hub',name: 'Innovation Studio',       floor: 1, x: 1005, y: 360, type: 'room',     emoji: '🤖', building_id: 'bldg-labs',       accessible_notes: 'Science Wing Robotics Studio (110 cm).' },

        'side-entrance':      { id: 'side-entrance',      name: 'Side Entrance',           floor: 0, x: 370,  y: 510, type: 'entrance', emoji: '🚪', building_id: 'bldg-union',      accessible_notes: 'Side campus gate; watch for pedestrian cross-traffic near ramp entry.' },
        'cafeteria':          { id: 'cafeteria',          name: 'Cafeteria',               floor: 0, x: 390,  y: 370, type: 'room',     emoji: '☕', building_id: 'bldg-union',      accessible_notes: 'Wide 120 cm doorway; high ambient noise at lunch hours.' },
        'union-plaza':        { id: 'union-plaza',        name: 'Student Union Plaza',     floor: 0, x: 370,  y: 625, type: 'entrance', emoji: '🌳', building_id: 'bldg-union',      accessible_notes: 'Outdoor courtyard with tactile kerb crossing.' },
        'health-clinic':      { id: 'health-clinic',      name: 'Campus Health Bay',       floor: 0, x: 175,  y: 625, type: 'room',     emoji: '🏥', building_id: 'bldg-union',      accessible_notes: 'Medical room accessed via 7.5% ramp.' },

        'auditorium-kerb':    { id: 'auditorium-kerb',    name: 'Auditorium Kerb Cut',     floor: 0, x: 545,  y: 625, type: 'junction', emoji: '♿', building_id: 'bldg-auditorium', accessible_notes: 'Flush dropped kerb transition.' },
        'auditorium-foyer':   { id: 'auditorium-foyer',   name: 'Main Auditorium',         floor: 0, x: 705,  y: 625, type: 'room',     emoji: '🎭', building_id: 'bldg-auditorium', accessible_notes: 'Main Auditorium served by 1:12 (8.3%) ramp.' },
        'hostel-block-gf':    { id: 'hostel-block-gf',    name: 'Accessible Hostel Wing',  floor: 0, x: 865,  y: 625, type: 'room',     emoji: '🏠', building_id: 'bldg-auditorium', accessible_notes: 'Accessible hostel reception.' },
        'hostel-lift-gf':     { id: 'hostel-lift-gf',     name: 'Hostel Lift (GF)',        floor: 0, x: 995,  y: 625, type: 'lift',     emoji: '🛗', building_id: 'bldg-auditorium', accessible_notes: 'Hostel Ground Floor lift lobby.' },
        'hostel-lift-ff':     { id: 'hostel-lift-ff',     name: 'Hostel Lift (1F)',        floor: 1, x: 995,  y: 515, type: 'lift',     emoji: '🛗', building_id: 'bldg-auditorium', accessible_notes: 'Hostel First Floor lift exit.' },
        'hostel-study':       { id: 'hostel-study',       name: 'Hostel Study Room (1F)',  floor: 1, x: 870,  y: 515, type: 'room',     emoji: '🛋️', building_id: 'bldg-auditorium', accessible_notes: 'Accessible study room on Hostel 1F.' },
    };

    const FALLBACK_EDGES = [
        { id: 'e1',  from: 'main-gate',        to: 'gf-corridor-s',       type: 'path',     distance: 25, slope: 0,   width: 200, stepFree: true,  status: 'operational', label: 'Paved walkway',                   tactile_guidance: 'Walk straight along the 200 cm wide paved walkway for 25 meters to South Corridor.' },
        { id: 'e2',  from: 'side-entrance',    to: 'gf-ramp',             type: 'path',     distance: 15, slope: 0,   width: 200, stepFree: true,  status: 'operational', label: 'Side path',                       tactile_guidance: 'Follow the 15 meter side path toward the Outdoor Ramp entrance.' },
        { id: 'e3',  from: 'side-entrance',    to: 'gf-corridor-s',       type: 'path',     distance: 30, slope: 0,   width: 180, stepFree: true,  status: 'operational', label: 'Connecting path',                 tactile_guidance: 'Follow the 30 meter connecting walkway from Side Entrance into South Corridor.' },
        { id: 'e4',  from: 'gf-corridor-s',    to: 'gf-corridor-c',       type: 'corridor', distance: 20, slope: 0,   width: 180, stepFree: true,  status: 'operational', label: 'Main corridor',                   tactile_guidance: 'Continue straight through the indoor Ground Floor Main Corridor for 20 meters to Central Lobby.' },
        { id: 'e5',  from: 'gf-corridor-c',    to: 'gf-corridor-n',       type: 'corridor', distance: 18, slope: 0,   width: 180, stepFree: true,  status: 'operational', label: 'Main corridor',                   tactile_guidance: 'Proceed 18 meters through Main Corridor from Central Lobby to North Corridor.' },
        { id: 'e6',  from: 'gf-corridor-n',    to: 'gf-lift',             type: 'corridor', distance: 8,  slope: 0,   width: 150, stepFree: true,  status: 'operational', label: 'Lift lobby',                      tactile_guidance: 'Proceed 8 meters to the Passenger Lift lobby.' },
        { id: 'e7',  from: 'gf-corridor-n',    to: 'gf-stairs',           type: 'corridor', distance: 8,  slope: 0,   width: 150, stepFree: true,  status: 'operational', label: 'Stairwell entrance',              tactile_guidance: 'Walk 8 meters to the Main Stairwell entrance.' },
        { id: 'e8',  from: 'gf-corridor-c',    to: 'classroom-101',       type: 'door',     distance: 5,  slope: 0,   width: 90,  stepFree: true,  status: 'operational', label: 'Door (90 cm)',                    tactile_guidance: 'Approach Classroom 101 entrance door (90 cm wide) 5 meters ahead.' },
        { id: 'e9',  from: 'gf-corridor-c',    to: 'classroom-102',       type: 'door',     distance: 5,  slope: 0,   width: 85,  stepFree: true,  status: 'operational', label: 'Door (85 cm)',                    tactile_guidance: 'Approach Classroom 102 doorway (85 cm wide) 5 meters from lobby.' },
        { id: 'e10', from: 'gf-corridor-c',    to: 'library',             type: 'door',     distance: 8,  slope: 3,   width: 100, stepFree: true,  status: 'operational', label: 'Ramp entry (3% slope, 100 cm)',   tactile_guidance: 'Proceed 8 meters up the gentle 3% entry ramp into the Library.' },
        { id: 'e11', from: 'gf-corridor-s',    to: 'cafeteria',           type: 'door',     distance: 6,  slope: 0,   width: 120, stepFree: true,  status: 'operational', label: 'Wide door (120 cm)',              tactile_guidance: 'Proceed 6 meters through the wide 120 cm double doorway into the Cafeteria.' },
        { id: 'e12', from: 'gf-lift',          to: 'ff-lift',             type: 'lift',     distance: 4,  slope: 0,   width: 100, stepFree: true,  status: 'operational', label: 'Passenger lift (100 cm door)',    tactile_guidance: 'Board Passenger Lift to First Floor.' },
        { id: 'e13', from: 'gf-stairs',        to: 'ff-stairs',           type: 'stairs',   distance: 25, slope: 60,  width: 120, stepFree: false, status: 'operational', label: 'Staircase (not step-free)',       tactile_guidance: 'Caution: Ascending Main Staircase (25 meters). Hold handrail carefully.' },
        { id: 'e14', from: 'gf-ramp',          to: 'ff-ramp',             type: 'ramp',     distance: 45, slope: 8,   width: 150, stepFree: true,  status: 'operational', label: 'Outdoor ramp (8% slope, 150 cm)', tactile_guidance: 'Follow the 45 meter Outdoor Ramp (8% incline) up to First Floor.' },
        { id: 'e15', from: 'ff-lift',          to: 'ff-corridor-n',       type: 'corridor', distance: 10, slope: 0,   width: 180, stepFree: true,  status: 'operational', label: 'Corridor from lift',              tactile_guidance: 'Exit Passenger Lift and follow First Floor North Corridor for 10 meters.' },
        { id: 'e16', from: 'ff-stairs',        to: 'ff-corridor-n',       type: 'corridor', distance: 10, slope: 0,   width: 180, stepFree: true,  status: 'operational', label: 'Corridor from stairs',            tactile_guidance: 'Exit Main Staircase landing onto First Floor North Corridor for 10 meters.' },
        { id: 'e17', from: 'ff-ramp',          to: 'ff-corridor-n',       type: 'corridor', distance: 20, slope: 0,   width: 180, stepFree: true,  status: 'operational', label: 'Corridor from ramp',              tactile_guidance: 'Enter building from Outdoor Ramp landing and walk 20 meters along North Corridor (1F).' },
        { id: 'e18', from: 'ff-corridor-n',    to: 'ff-corridor-c',       type: 'corridor', distance: 18, slope: 0,   width: 180, stepFree: true,  status: 'operational', label: 'First floor corridor',            tactile_guidance: 'Continue 18 meters along First Floor Corridor to Central Corridor intersection.' },
        { id: 'e19', from: 'ff-corridor-c',    to: 'ff-corridor-s',       type: 'corridor', distance: 18, slope: 0,   width: 180, stepFree: true,  status: 'operational', label: 'First floor corridor',            tactile_guidance: 'Proceed 18 meters south along First Floor Corridor to South Corridor (1F).' },
        { id: 'e20', from: 'ff-corridor-c',    to: 'lab-201',             type: 'door',     distance: 5,  slope: 0,   width: 90,  stepFree: true,  status: 'operational', label: 'Door (90 cm)',                    tactile_guidance: 'Walk 5 meters through the 90 cm doorway into Computer Lab 201.' },
        { id: 'e21', from: 'ff-corridor-c',    to: 'lab-202',             type: 'door',     distance: 5,  slope: 0,   width: 75,  stepFree: true,  status: 'operational', label: 'Narrow door (75 cm)',             tactile_guidance: 'Approach Electronics Lab 202 narrow 75 cm entrance 5 meters ahead.' },
        { id: 'e22', from: 'ff-corridor-c',    to: 'seminar-hall',        type: 'door',     distance: 10, slope: 0,   width: 120, stepFree: true,  status: 'operational', label: 'Double door (120 cm)',            tactile_guidance: 'Walk 10 meters through the 120 cm double doors into Seminar Hall.' },
        { id: 'e23', from: 'ff-corridor-s',    to: 'faculty-office',      type: 'door',     distance: 8,  slope: 0,   width: 80,  stepFree: true,  status: 'operational', label: 'Door (80 cm)',                    tactile_guidance: 'Continue 8 meters to the Faculty Office 80 cm entrance door.' },
        { id: 'e24', from: 'gf-corridor-s',    to: 'gf-ramp',             type: 'path',     distance: 20, slope: 0,   width: 180, stepFree: true,  status: 'operational', label: 'Path to ramp',                    tactile_guidance: 'Follow the 20 meter path from South Corridor toward the Outdoor Ramp base.' },
        { id: 'e25', from: 'library',          to: 'lib-lift-gf',         type: 'kerb',     distance: 10, slope: 4,   width: 140, stepFree: true,  status: 'operational', label: 'Library dropped kerb (4% slope)', tactile_guidance: 'Cross the gentle 4% Library dropped kerb transition (10 m).' },
        { id: 'e26', from: 'lib-lift-gf',      to: 'lib-lift-ff',         type: 'lift',     distance: 4,  slope: 0,   width: 110, stepFree: true,  status: 'operational', label: 'Library lift (110 cm door)',      tactile_guidance: 'Board Library Passenger Lift to First Floor Reading Hall.' },
        { id: 'e27', from: 'lib-lift-ff',      to: 'lib-reading-hall',    type: 'door',     distance: 12, slope: 0,   width: 120, stepFree: true,  status: 'operational', label: 'Reading hall corridor (120 cm)',  tactile_guidance: 'Walk 12 meters through wide 120 cm doors into Reading Hall.' },
        { id: 'e28', from: 'seminar-hall',     to: 'labs-innovation-hub', type: 'corridor', distance: 14, slope: 0,   width: 110, stepFree: true,  status: 'operational', label: 'Lab Wing Hallway (110 cm)',     tactile_guidance: 'Proceed 14 meters into Innovation Studio.' },
        { id: 'e29', from: 'side-entrance',    to: 'union-plaza',         type: 'kerb',     distance: 18, slope: 6,   width: 160, stepFree: true,  status: 'operational', label: 'Dropped kerb crossing (6% slope)',tactile_guidance: 'Cross via the 6% Student Union dropped kerb cut for 18 meters.' },
        { id: 'e30', from: 'union-plaza',      to: 'health-clinic',       type: 'ramp',     distance: 22, slope: 7.5, width: 150, stepFree: true,  status: 'operational', label: 'Health Bay ramp (7.5% / 1:13)',   tactile_guidance: 'Ascend the 22 meter 7.5% Health Bay ramp to Campus Health Bay.' },
        { id: 'e31', from: 'cafeteria',        to: 'union-plaza',         type: 'stairs',   distance: 14, slope: 48,  width: 120, stepFree: false, status: 'operational', label: 'Plaza steps (not step-free)',     tactile_guidance: 'Caution: Stepped exit from Cafeteria terrace down to Union Plaza.' },
        { id: 'e32', from: 'union-plaza',      to: 'auditorium-kerb',     type: 'kerb',     distance: 20, slope: 5,   width: 180, stepFree: true,  status: 'operational', label: 'Plaza kerb cut (5% slope)',       tactile_guidance: 'Follow the wide 20 meter path across the 5% flush kerb cut.' },
        { id: 'e33', from: 'auditorium-kerb',  to: 'auditorium-foyer',    type: 'ramp',     distance: 16, slope: 8.3, width: 160, stepFree: true,  status: 'operational', label: 'Auditorium 1:12 ramp (8.3%)',     tactile_guidance: 'Ascend the 16 meter compliant 1:12 (8.3%) ramp into Main Auditorium.' },
        { id: 'e34', from: 'side-entrance',    to: 'auditorium-foyer',    type: 'ramp',     distance: 26, slope: 12,  width: 140, stepFree: true,  status: 'operational', label: 'Steep service drive (12% slope)', tactile_guidance: 'Steep 12% driveway exceeding 1:12 wheelchair guideline.' },
        { id: 'e35', from: 'auditorium-foyer', to: 'hostel-block-gf',     type: 'path',     distance: 28, slope: 2,   width: 200, stepFree: true,  status: 'operational', label: 'Covered walkway (2% slope)',      tactile_guidance: 'Follow the 28 meter covered walkway to Accessible Hostel Wing.' },
        { id: 'e36', from: 'hostel-block-gf',  to: 'hostel-lift-gf',      type: 'corridor', distance: 10, slope: 0,   width: 160, stepFree: true,  status: 'operational', label: 'Hostel lift lobby',               tactile_guidance: 'Proceed 10 meters indoors to the Hostel Passenger Lift vestibule.' },
        { id: 'e37', from: 'hostel-lift-gf',   to: 'hostel-lift-ff',      type: 'lift',     distance: 4,  slope: 0,   width: 110, stepFree: true,  status: 'operational', label: 'Hostel lift (110 cm door)',       tactile_guidance: 'Take Hostel Passenger Lift from Ground Floor to First Floor.' },
        { id: 'e38', from: 'hostel-lift-ff',   to: 'hostel-study',        type: 'corridor', distance: 12, slope: 0,   width: 150, stepFree: true,  status: 'operational', label: 'Hostel 1F corridor (150 cm)',     tactile_guidance: 'Exit Hostel Lift and travel 12 meters to Hostel Study Room.' },
        { id: 'e39', from: 'auditorium-foyer', to: 'ff-corridor-s',       type: 'stairs',   distance: 24, slope: 55,  width: 120, stepFree: false, status: 'operational', label: 'Auditorium stairs (not step-free)', tactile_guidance: 'External staircase connecting Auditorium and Academic 1F.' },
    ];

    const FALLBACK_FACILITIES = [
        { edgeId: 'e12', name: 'Academic Passenger Lift', icon: '🛗', type: 'Lift',   location: 'Block A: Ground ↔ First Floor' },
        { edgeId: 'e14', name: 'Outdoor Ramp (8%)',       icon: '♿', type: 'Ramp',   location: 'Block A: South Side, GF ↔ 1F' },
        { edgeId: 'e13', name: 'Main Staircase',          icon: '🪜', type: 'Stairs', location: 'Block A: Central, GF ↔ 1F' },
        { edgeId: 'e26', name: 'Library Passenger Lift',  icon: '🛗', type: 'Lift',   location: 'Block B: Library GF ↔ 1F' },
        { edgeId: 'e25', name: 'Library Dropped Kerb',    icon: '♿', type: 'Kerb',   location: 'Block B: Library Approach' },
        { edgeId: 'e33', name: 'Auditorium 1:12 Ramp',    icon: '🎭', type: 'Ramp',   location: 'Block E: Auditorium Entry' },
        { edgeId: 'e37', name: 'Hostel Passenger Lift',   icon: '🏠', type: 'Lift',   location: 'Block E: Hostel GF ↔ 1F' },
        { edgeId: 'e32', name: 'Union Plaza Kerb Cut',    icon: '🌳', type: 'Kerb',   location: 'Block D↔E Transition' },
        { edgeId: 'e21', name: 'Lab 202 Narrow Door',     icon: '🚪', type: 'Door',   location: 'Block C: First Floor (75 cm)' },
    ];

    const NODE_EMOJIS = {
        'main-gate': '🏛️', 'side-entrance': '🚪', 'classroom-101': '📖', 'classroom-102': '✏️',
        'library': '📚', 'lib-lift-gf': '🛗', 'lib-lift-ff': '🛗', 'lib-reading-hall': '📖',
        'cafeteria': '☕', 'gf-lift': '🛗', 'gf-stairs': '🪜', 'gf-ramp': '♿',
        'ff-lift': '🛗', 'ff-stairs': '🪜', 'ff-ramp': '♿',
        'lab-201': '💻', 'lab-202': '🔬', 'seminar-hall': '🎓', 'labs-innovation-hub': '🤖',
        'faculty-office': '👨‍🏫', 'union-plaza': '🌳', 'health-clinic': '🏥',
        'auditorium-kerb': '♿', 'auditorium-foyer': '🎭', 'hostel-block-gf': '🏠',
        'hostel-lift-gf': '🛗', 'hostel-lift-ff': '🛗', 'hostel-study': '🛋️',
    };

    const NODE_ICONS = { entrance: '🚪', room: '🏠', lift: '🛗', stairs: '🪜', ramp: '♿', junction: '◉', kerb: '♿' };
    const TYPE_COLORS = { path: '#4A90D9', corridor: '#4A90D9', door: '#9CA3AF', lift: '#3498DB', stairs: '#E74C3C', ramp: '#E67E22', kerb: '#0D9488' };
    const NODE_COLORS = { entrance: '#16A34A', junction: '#6B7280', room: '#7C3AED', lift: '#3498DB', stairs: '#E74C3C', ramp: '#E67E22' };

    const REASON_LABELS = {
        'out-of-service': '🔧 Out of Service',
        'construction': '🏗️ Construction Zone',
        'blocked': '🚫 Physically Blocked',
        'maintenance': '🔨 Under Maintenance',
        'kerb-blocked': '♿ Blocked Kerb / Ramp Entry',
        'slope-damage': '⛰️ Damaged Ramp / Slippery Slope',
        'water-spill': '💧 Water / Liquid Spill',
        'pit-hole': '🕳️ Pit / Uneven Surface',
        'rock-debris': '🪨 Rock / Stones on Floor',
        'blocked-pathway': '🚧 Blocked Pathway',
        'person': '🚶 Crowd / Person Obstruction',
        'vehicle-bicycle': '🚲 Parked Vehicle / Bicycle',
        'pole-pillar': '🪵 Pole / Pillar Obstruction',
        'wall-door': '🚪 Closed / Locked Door',
        'floor-object-bag': '🎒 Object / Bag on Floor',
        'stairs-steps': '🪜 Stairs / Steps',
        'possible-clearance': '🔍 AI Cleared Check',
        'other': '❓ Other',
    };

    const OBSTACLE_CATEGORIES = [
        { id: 'pit-hole',        label: '🕳️ Possible Pit / Hole',          uncertain: true },
        { id: 'rock-debris',     label: '🪨 Rock / Stones on Floor',       uncertain: false },
        { id: 'water-spill',     label: '💧 Possible Water / Spill',       uncertain: true },
        { id: 'person',          label: '🚶 Person / Crowd',               uncertain: false },
        { id: 'vehicle-bicycle', label: '🚲 Vehicle / Bicycle',            uncertain: false },
        { id: 'pole-pillar',     label: '🪵 Pole / Pillar',                uncertain: false },
        { id: 'wall-door',       label: '🚪 Wall / Closed Door',           uncertain: false },
        { id: 'construction',    label: '🚧 Construction Material / Cone', uncertain: false },
        { id: 'floor-object-bag',label: '🎒 Bag / Object on Floor',        uncertain: false },
        { id: 'stairs-steps',    label: '🪜 Stairs / Steps',               uncertain: false },
        { id: 'blocked-pathway', label: '⛔ Blocked Pathway',              uncertain: false },
    ];

    const REPORTABLE_BLIND_CATEGORIES = new Set(['pit-hole', 'rock-debris', 'water-spill']);

    const AUTH_STORAGE_KEY = 'accessroute_auth_session';
    let _backendStatus = null;

    function getAuthSession() {
        try {
            const raw = localStorage.getItem(AUTH_STORAGE_KEY);
            return raw ? JSON.parse(raw) : null;
        } catch (e) {
            return null;
        }
    }

    function setAuthSession(token, user) {
        try {
            localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify({ token, user }));
        } catch (e) {}
    }

    function clearAuthSession() {
        try {
            localStorage.removeItem(AUTH_STORAGE_KEY);
        } catch (e) {}
    }

    function getAuthToken() {
        const s = getAuthSession();
        return (s && s.token) || '';
    }

    function getAuthUser() {
        const s = getAuthSession();
        return (s && s.user) || null;
    }

    async function checkBackend(force = false) {
        if (!force && _backendStatus !== null) return _backendStatus;
        if (window.location.protocol === 'file:') {
            _backendStatus = false;
            return false;
        }
        try {
            const ctrl = new AbortController();
            const timer = setTimeout(() => ctrl.abort(), 1800);
            const resp = await fetch('/api/health', { signal: ctrl.signal, cache: 'no-store' });
            clearTimeout(timer);
            if (!resp.ok) throw new Error('HTTP ' + resp.status);
            const json = await resp.json();
            _backendStatus = Boolean(json && json.ok);
        } catch (e) {
            _backendStatus = false;
        }
        return _backendStatus;
    }

    async function apiRequest(url, options = {}) {
        const headers = { ...(options.headers || {}) };
        if (!(options.body instanceof FormData) && !headers['Content-Type']) {
            headers['Content-Type'] = 'application/json';
        }
        const token = getAuthToken();
        if (token && !headers.Authorization) {
            headers.Authorization = `Bearer ${token}`;
        }
        const resp = await fetch(url, {
            cache: 'no-store',
            ...options,
            headers,
        });
        let data = {};
        const ct = (resp.headers.get('content-type') || '').toLowerCase();
        if (ct.includes('application/json')) {
            data = await resp.json();
        }
        if (!resp.ok || data.ok === false) {
            const err = new Error(data.error || `API request failed (${resp.status})`);
            err.status = resp.status;
            err.data = data;
            throw err;
        }
        return data;
    }

    function readLocalBarriers(scope = 'wheelchair') {
        try {
            const key = scope === 'blind' ? 'accessroute_blind_barriers' : 'accessroute_barriers';
            const raw = localStorage.getItem(key);
            const arr = raw ? JSON.parse(raw) : [];
            const nowMs = Date.now();
            return arr.filter(b => !b.expiresAt || new Date(b.expiresAt).getTime() > nowMs);
        } catch (e) {
            return [];
        }
    }

    function writeLocalBarriers(activeBarriersMap, scope = 'wheelchair') {
        try {
            const key = scope === 'blind' ? 'accessroute_blind_barriers' : 'accessroute_barriers';
            const arr = [];
            for (const [edgeId, info] of activeBarriersMap) {
                if (info.scope && info.scope !== scope) continue;
                arr.push({
                    edgeId,
                    scope,
                    reason: info.reason,
                    reportedAt: info.reportedAt instanceof Date ? info.reportedAt.toISOString() : (info.reportedAt || new Date().toISOString()),
                    expiresAt: info.expiresAt || new Date(Date.now() + 24 * 3600 * 1000).toISOString(),
                    reportedBy: info.reportedBy || 'Campus Admin',
                    notes: info.notes || '',
                    imageReference: info.imageReference || null,
                    affectsWheelchair: scope === 'wheelchair',
                    affectsBlind: scope === 'blind',
                });
            }
            localStorage.setItem(key, JSON.stringify(arr));
        } catch (e) {}
    }

    function readLocalObservations() {
        try {
            const raw = localStorage.getItem('accessroute_observations');
            return raw ? JSON.parse(raw) : [];
        } catch (e) {
            return [];
        }
    }

    function writeLocalObservations(list) {
        try {
            localStorage.setItem('accessroute_observations', JSON.stringify(list.slice(0, 100)));
        } catch (e) {}
    }

    function readBlindMemory() {
        try {
            const raw = localStorage.getItem('accessroute_blind_memory');
            if (!raw) return { reports: [], warnings: [] };
            const parsed = JSON.parse(raw);
            return {
                reports: Array.isArray(parsed.reports) ? parsed.reports : [],
                warnings: Array.isArray(parsed.warnings) ? parsed.warnings : [],
            };
        } catch (e) {
            return { reports: [], warnings: [] };
        }
    }

    function writeBlindMemory(memoryObj) {
        try {
            const safeObj = {
                reports: Array.isArray(memoryObj.reports) ? memoryObj.reports.slice(0, 100) : [],
                warnings: Array.isArray(memoryObj.warnings) ? memoryObj.warnings.slice(0, 100) : [],
                updatedAt: new Date().toISOString(),
            };
            localStorage.setItem('accessroute_blind_memory', JSON.stringify(safeObj));
        } catch (e) {}
    }

    function buildBlindMemoryFromObservations(observationsList, existingMemory = { reports: [], warnings: [] }) {
        const activeObs = (observationsList || []).filter(o =>
            (!o.nav_mode || o.nav_mode === 'blind') &&
            REPORTABLE_BLIND_CATEGORIES.has(o.obstacle_type) &&
            (o.verification_status === 'Pending Verification' || o.verification_status === 'Verified')
        );
        const warningsByObsId = new Map();
        (existingMemory.warnings || []).forEach(w => {
            if (w && w.observationId) warningsByObsId.set(w.observationId, w);
        });

        const reports = [];
        const warnings = [];
        for (const o of activeObs) {
            reports.push(o);
            const prevW = warningsByObsId.get(o.observation_id);
            warnings.push({
                observationId: o.observation_id,
                segmentId: o.route_segment_id || null,
                category: o.obstacle_type,
                location: o.location || 'Campus Pathway',
                status: o.verification_status,
                blocked: o.verification_status === 'Pending Verification' || o.route_blocked !== 0,
                description: o.description || '',
                message: (prevW && prevW.message) || o.description || `${REASON_LABELS[o.obstacle_type] || o.obstacle_type} at ${o.location || 'pathway'}`,
                createdAt: o.created_at,
            });
        }
        return { reports, warnings };
    }

    function createDualCampusMaps(payload) {
        const baseNodes = payload.nodesMap || JSON.parse(JSON.stringify(FALLBACK_NODES));
        const baseEdges = payload.edges || JSON.parse(JSON.stringify(FALLBACK_EDGES));

        const wcNodes = JSON.parse(JSON.stringify(baseNodes));
        const wcEdges = JSON.parse(JSON.stringify(baseEdges));
        const wcBarriers = new Map();

        const wcRaw = payload.wheelchairBarriers ||
            (payload.activeBarriers || []).filter(b => (b.scope ? b.scope === 'wheelchair' : b.affectsWheelchair !== false));
        wcRaw.forEach(item => {
            wcBarriers.set(item.edgeId, {
                ...item,
                scope: 'wheelchair',
                reportedAt: item.reportedAt ? new Date(item.reportedAt) : new Date(),
                affectsWheelchair: true,
                affectsBlind: false,
            });
        });

        const blindNodes = JSON.parse(JSON.stringify(baseNodes));
        const blindEdges = JSON.parse(JSON.stringify(baseEdges));
        const blindBarriers = new Map();

        const blindRaw = payload.blindBarriers ||
            (payload.allBarriers || []).filter(b => b.scope === 'blind' || b.affectsWheelchair === false);
        blindRaw.forEach(item => {
            blindBarriers.set(item.edgeId, {
                ...item,
                scope: 'blind',
                reportedAt: item.reportedAt ? new Date(item.reportedAt) : new Date(),
                affectsWheelchair: false,
                affectsBlind: true,
            });
        });

        const blindObs = payload.blindMemoryObservations || readBlindMemory().reports || [];
        blindObs.forEach(obs => {
            if (
                obs.route_segment_id &&
                REPORTABLE_BLIND_CATEGORIES.has(obs.obstacle_type) &&
                (obs.verification_status === 'Pending Verification' ||
                    (obs.verification_status === 'Verified' && obs.route_blocked !== 0)) &&
                !blindBarriers.has(obs.route_segment_id)
            ) {
                blindBarriers.set(obs.route_segment_id, {
                    edgeId: obs.route_segment_id,
                    scope: 'blind',
                    reason: obs.obstacle_type,
                    notes: obs.description || '',
                    reportedBy: obs.reported_by || 'VisionRoute AI Camera',
                    observationId: obs.observation_id,
                    source: obs.verification_status === 'Verified' ? 'Verified Blind Observation' : 'Blind Pending Memory',
                    reportedAt: obs.created_at ? new Date(obs.created_at) : new Date(),
                    affectsWheelchair: false,
                    affectsBlind: true,
                });
            }
        });

        return {
            wheelchairMap: { mode: 'wheelchair', nodes: wcNodes, edges: wcEdges, barriers: wcBarriers },
            blindMap: { mode: 'blind', nodes: blindNodes, edges: blindEdges, barriers: blindBarriers },
        };
    }

    async function loadCampusData() {
        const online = await checkBackend();
        if (online) {
            try {
                const payload = await apiRequest('/api/campus');
                const nodesMap = {};
                payload.nodes.forEach(n => { nodesMap[n.id] = n; });
                const syncedMemory = buildBlindMemoryFromObservations(
                    payload.blindMemoryObservations || [],
                    readBlindMemory()
                );
                writeBlindMemory(syncedMemory);
                const dualMaps = createDualCampusMaps({ nodesMap, ...payload });
                global.AccessRouteDualMaps = dualMaps;
                return {
                    backendOnline: true,
                    nodesMap,
                    dualMaps,
                    blindMemory: syncedMemory,
                    ...payload,
                };
            } catch (e) {
                _backendStatus = false;
            }
        }
        const wcBarriers = readLocalBarriers('wheelchair');
        const blindBarriers = readLocalBarriers('blind');
        const obs = readLocalObservations();
        const mem = buildBlindMemoryFromObservations(obs, readBlindMemory());
        writeBlindMemory(mem);

        const nodesMap = JSON.parse(JSON.stringify(FALLBACK_NODES));
        const edges = JSON.parse(JSON.stringify(FALLBACK_EDGES));
        const verifiedHazards = obs.filter(
            o => o.verification_status === 'Verified' && REPORTABLE_BLIND_CATEGORIES.has(o.obstacle_type)
        );
        const pendingObservationCount = obs.filter(
            o => o.verification_status === 'Pending Verification' && REPORTABLE_BLIND_CATEGORIES.has(o.obstacle_type)
        ).length;

        const payload = {
            backendOnline: false,
            buildings: JSON.parse(JSON.stringify(FALLBACK_BUILDINGS)),
            nodesMap,
            nodes: Object.values(FALLBACK_NODES),
            edges,
            facilities: JSON.parse(JSON.stringify(FALLBACK_FACILITIES)),
            activeBarriers: wcBarriers,
            wheelchairBarriers: wcBarriers,
            blindBarriers,
            barrierHistory: [],
            staffNotifications: [],
            pendingObservationCount,
            verifiedHazards,
            blindMemoryObservations: mem.reports,
            blindMemory: mem,
        };
        payload.dualMaps = createDualCampusMaps(payload);
        global.AccessRouteDualMaps = payload.dualMaps;
        return payload;
    }

    /**
     * Optimal A* accessible routing algorithm across 5 campus buildings.
     * Enforces step-free, slope limit (e.g., 1:12 = 8.3%), doorway width, and scoped barrier avoidance.
     */
    function astarRoute(nodesMap, edgesList, activeBarriersMap, source, destination, constraints = {}) {
        const mode = constraints.mode || 'wheelchair';
        const stepFree = constraints.stepFree !== undefined ? constraints.stepFree : true;
        const maxSlope = constraints.maxSlope !== undefined ? constraints.maxSlope : 15;
        const minWidth = constraints.minWidth !== undefined ? constraints.minWidth : 60;
        const avoidSet = new Set(constraints.avoidSegments || []);

        if (!nodesMap[source] || !nodesMap[destination] || source === destination) return null;

        const adj = {};
        for (const nid of Object.keys(nodesMap)) adj[nid] = [];

        let minScale = Infinity;
        let minCrossFloor = Infinity;

        for (const edge of edgesList) {
            const nA = nodesMap[edge.from];
            const nB = nodesMap[edge.to];
            if (nA && nB) {
                const pixD = Math.hypot(nA.x - nB.x, nA.y - nB.y);
                if (pixD > 0) minScale = Math.min(minScale, edge.distance / pixD);
                if (nA.floor !== nB.floor) minCrossFloor = Math.min(minCrossFloor, edge.distance);
            }

            if (avoidSet.has(edge.id)) continue;
            if (edge.status && edge.status !== 'operational') continue;
            if (activeBarriersMap.has(edge.id)) {
                const b = activeBarriersMap.get(edge.id);
                const bScope = b.scope || (b.affectsWheelchair === false ? 'blind' : (b.affectsBlind === false ? 'wheelchair' : null));
                const applies = bScope
                    ? (bScope === mode)
                    : (mode === 'blind' ? (b.affectsBlind !== false) : (b.affectsWheelchair !== false));
                if (applies) continue;
            }
            if (stepFree && !edge.stepFree) continue;
            if (edge.slope > maxSlope) continue;
            if (edge.width < minWidth) continue;

            adj[edge.from].push({ to: edge.to, weight: edge.distance, edge });
            adj[edge.to].push({ to: edge.from, weight: edge.distance, edge });
        }

        if (!Number.isFinite(minScale)) minScale = 0;
        if (!Number.isFinite(minCrossFloor)) minCrossFloor = 0;

        const destNode = nodesMap[destination];
        const heuristic = (nid) => {
            const n = nodesMap[nid];
            const hEuclid = Math.hypot(n.x - destNode.x, n.y - destNode.y) * minScale;
            return n.floor !== destNode.floor ? Math.max(hEuclid, minCrossFloor) : hEuclid;
        };

        const gScore = {};
        const fScore = {};
        const prev = {};
        const prevEdge = {};
        const closed = new Set();
        const openSet = new Set([source]);

        for (const nid of Object.keys(adj)) {
            gScore[nid] = Infinity;
            fScore[nid] = Infinity;
        }
        gScore[source] = 0;
        fScore[source] = heuristic(source);
        let nodesExplored = 0;

        while (openSet.size > 0) {
            let u = null;
            let bestF = Infinity;
            for (const nid of openSet) {
                if (fScore[nid] < bestF) {
                    bestF = fScore[nid];
                    u = nid;
                }
            }
            if (u === null || u === destination) break;
            openSet.delete(u);
            closed.add(u);
            nodesExplored++;

            for (const nb of adj[u]) {
                if (closed.has(nb.to)) continue;
                const tentative = gScore[u] + nb.weight;
                if (tentative < gScore[nb.to]) {
                    prev[nb.to] = u;
                    prevEdge[nb.to] = nb.edge;
                    gScore[nb.to] = tentative;
                    fScore[nb.to] = tentative + heuristic(nb.to);
                    openSet.add(nb.to);
                }
            }
        }

        if (gScore[destination] === Infinity) return null;

        const path = [];
        const edges = [];
        let cur = destination;
        while (cur !== source) {
            path.unshift(cur);
            edges.unshift(prevEdge[cur]);
            cur = prev[cur];
        }
        path.unshift(source);

        return {
            path,
            edges,
            totalDistance: gScore[destination],
            algorithm: 'A*',
            nodesExplored,
            hasLiftTransition: edges.some(e => e.type === 'lift'),
        };
    }

    const SVG_NS = 'http://www.w3.org/2000/svg';
    function createNS(tag, attrs) {
        const el = document.createElementNS(SVG_NS, tag);
        for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
        return el;
    }

    function renderCampusSVG(svg, opts) {
        if (!svg) return;
        const {
            nodesMap,
            edgesList,
            activeBarriersMap,
            currentRoute,
            sourceId,
            destId,
            activeFloor = 'both',
            verifiedHazards = [],
            lang = null,
        } = opts;
        const I18n = global.AccessRouteI18n || null;
        const svgLang = lang || (I18n ? I18n.getLang() : 'en');
        const tr = (k, fb) => (I18n && typeof I18n.t(k, svgLang) === 'string') ? I18n.t(k, svgLang) : fb;

        // Expand viewBox dynamically to hold all 5 campus buildings & outdoor plaza cleanly
        svg.setAttribute('viewBox', '0 0 1120 710');
        svg.innerHTML = '';
        const defs = document.createElementNS(SVG_NS, 'defs');
        defs.innerHTML = `
            <filter id="glow" x="-50%" y="-50%" width="200%" height="200%">
                <feGaussianBlur stdDeviation="3" result="b"/>
                <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
            </filter>
            <filter id="elevation-shadow" x="-50%" y="-50%" width="200%" height="200%">
                <feDropShadow dx="0" dy="3" stdDeviation="3" flood-color="#0F172A" flood-opacity="0.25"/>
            </filter>
            <filter id="glow-start" x="-50%" y="-50%" width="200%" height="200%">
                <feDropShadow dx="0" dy="0" stdDeviation="6" flood-color="#16A34A" flood-opacity="0.8"/>
            </filter>
            <filter id="glow-end" x="-50%" y="-50%" width="200%" height="200%">
                <feDropShadow dx="0" dy="0" stdDeviation="6" flood-color="#7C3AED" flood-opacity="0.8"/>
            </filter>
        `;
        svg.appendChild(defs);

        const zones = [
            { floor: 0, label: tr('svgZoneGround', 'GROUND FLOOR INDOOR (BLOCKS A · B · D)'), x: 15,  y: 35,  w: 445, h: 515 },
            { floor: 1, label: tr('svgZoneFirst', 'FIRST FLOOR & LIFT WINGS (BLOCKS A · B · C · E)'), x: 495, y: 35,  w: 610, h: 515 },
            { floor: 0, label: tr('svgZoneOutdoor', 'OUTDOOR CAMPUS PLAZA · DROPPED KERBS · BLOCK E (AUDITORIUM & HOSTEL)'), x: 15, y: 565, w: 1090, h: 130 },
        ];

        for (const z of zones) {
            const g = createNS('g', { 'data-floor': z.floor });
            g.classList.add('floor-section');
            if (activeFloor !== 'both' && parseInt(activeFloor, 10) !== z.floor) g.classList.add('dimmed');
            g.appendChild(createNS('rect', { x: z.x, y: z.y, width: z.w, height: z.h, rx: 12, fill: '#F8FAFC', stroke: '#E2E8F0', 'stroke-width': 1.5 }));
            const text = createNS('text', { x: z.x + z.w / 2, y: z.y + 20, 'text-anchor': 'middle', 'font-size': 11.5, 'font-weight': 800, fill: '#64748B', 'letter-spacing': 1.2 });
            text.textContent = z.label;
            g.appendChild(text);
            svg.appendChild(g);
        }

        const eg = createNS('g', { id: 'edges-layer' });
        for (const edge of edgesList) {
            const nF = nodesMap[edge.from], nT = nodesMap[edge.to];
            if (!nF || !nT) continue;
            const line = createNS('line', {
                x1: nF.x, y1: nF.y, x2: nT.x, y2: nT.y,
                stroke: TYPE_COLORS[edge.type] || '#CBD5E1',
                'stroke-width': (edge.type === 'corridor' || edge.type === 'path' || edge.type === 'kerb') ? 3 : 2.5,
                'data-edge-id': edge.id,
            });
            line.classList.add('edge-line');
            if (edge.type === 'stairs') line.setAttribute('stroke-dasharray', '4,4');
            else if (edge.type === 'ramp') line.setAttribute('stroke-dasharray', '8,3');
            else if (edge.type === 'kerb') line.setAttribute('stroke-dasharray', '5,3');
            else if (edge.type === 'lift') { line.setAttribute('stroke-dasharray', '2,4'); line.setAttribute('stroke-width', 3); }
            else if (edge.type === 'door') line.setAttribute('stroke-width', 2);
            if (nF.floor !== nT.floor) line.setAttribute('stroke-opacity', 0.55);
            eg.appendChild(line);
        }
        svg.appendChild(eg);

        const rl = createNS('g', { id: 'route-layer' });
        if (currentRoute && currentRoute.edges) {
            for (let i = 0; i < currentRoute.edges.length; i++) {
                const nF = nodesMap[currentRoute.path[i]], nT = nodesMap[currentRoute.path[i + 1]];
                if (!nF || !nT) continue;
                const line = createNS('line', { x1: nF.x, y1: nF.y, x2: nT.x, y2: nT.y });
                line.classList.add('route-path', 'route-path-animated');
                rl.appendChild(line);
            }
        }
        svg.appendChild(rl);

        const bl = createNS('g', { id: 'barrier-layer' });
        for (const [edgeId] of activeBarriersMap) {
            const edge = edgesList.find(e => e.id === edgeId);
            if (!edge) continue;
            const nF = nodesMap[edge.from], nT = nodesMap[edge.to];
            if (!nF || !nT) continue;
            const mx = (nF.x + nT.x) / 2, my = (nF.y + nT.y) / 2;
            const g = createNS('g', {});
            g.classList.add('barrier-marker');
            g.appendChild(createNS('circle', { cx: mx, cy: my, r: 11, fill: '#DC2626', stroke: '#fff', 'stroke-width': 2 }));
            for (const [a, b, c, d] of [[mx - 5, my - 5, mx + 5, my + 5], [mx + 5, my - 5, mx - 5, my + 5]]) {
                g.appendChild(createNS('line', { x1: a, y1: b, x2: c, y2: d, stroke: '#fff', 'stroke-width': 2.5, 'stroke-linecap': 'round' }));
            }
            const t = createNS('text', { x: mx, y: my + 22, 'text-anchor': 'middle', 'font-size': 8.5, 'font-weight': 700, fill: '#DC2626' });
            t.textContent = tr('svgBlocked', '⛔ BLOCKED');
            g.appendChild(t);
            bl.appendChild(g);
            const edgeLine = svg.querySelector(`[data-edge-id="${edgeId}"]`);
            if (edgeLine) {
                edgeLine.setAttribute('stroke', '#FCA5A5');
                edgeLine.setAttribute('stroke-dasharray', '3,5');
                edgeLine.setAttribute('stroke-width', 2);
            }
        }

        for (const haz of verifiedHazards) {
            if (!haz.route_segment_id || activeBarriersMap.has(haz.route_segment_id)) continue;
            const edge = edgesList.find(e => e.id === haz.route_segment_id);
            if (!edge) continue;
            const nF = nodesMap[edge.from], nT = nodesMap[edge.to];
            if (!nF || !nT) continue;
            const mx = (nF.x + nT.x) / 2, my = (nF.y + nT.y) / 2;
            const g = createNS('g', {});
            g.appendChild(createNS('circle', { cx: mx, cy: my, r: 9, fill: '#EA580C', stroke: '#fff', 'stroke-width': 1.5 }));
            const t = createNS('text', { x: mx, y: my + 3.5, 'text-anchor': 'middle', 'font-size': 9, 'font-weight': 800, fill: '#fff' });
            t.textContent = '!';
            g.appendChild(t);
            bl.appendChild(g);
        }
        svg.appendChild(bl);

        const ng = createNS('g', { id: 'nodes-layer' });
        for (const [nid, node] of Object.entries(nodesMap)) {
            const g = createNS('g', { 'data-node-id': nid });
            g.classList.add('node-group');

            if (node.type === 'junction') {
                const circle = createNS('circle', { cx: node.x, cy: node.y, r: 4.8, fill: '#64748B', stroke: '#fff', 'stroke-width': 1.5 });
                circle.classList.add('node-circle');
                g.appendChild(circle);
            } else {
                const isStart = nid === sourceId;
                const isEnd = nid === destId;
                const isElevated = isStart || isEnd;
                const emoji = node.emoji || NODE_EMOJIS[nid] || NODE_ICONS[node.type] || '📍';

                if (isElevated) {
                    const ring = createNS('circle', { cx: node.x, cy: node.y, r: 18, fill: 'none' });
                    ring.classList.add('pulse-ring', isStart ? 'ring-start' : 'ring-end');
                    g.appendChild(ring);
                }

                g.appendChild(createNS('circle', {
                    cx: node.x, cy: node.y + (isElevated ? 3.5 : 1.5),
                    r: isElevated ? 17 : 12,
                    fill: isStart ? 'rgba(22,163,74,0.35)' : isEnd ? 'rgba(124,58,237,0.35)' : 'rgba(0,0,0,0.12)',
                    filter: 'url(#elevation-shadow)',
                }));

                const badge = createNS('circle', {
                    cx: node.x, cy: node.y, r: isElevated ? 16 : 11.5,
                    fill: isStart ? '#DCFCE7' : isEnd ? '#EDE9FE' : '#FFFFFF',
                    stroke: isStart ? '#16A34A' : isEnd ? '#7C3AED' : (NODE_COLORS[node.type] || '#6B7280'),
                    'stroke-width': isElevated ? 3.5 : 2,
                });
                badge.classList.add('node-badge', isStart ? 'badge-start' : isEnd ? 'badge-end' : 'badge-normal');
                if (isElevated) badge.setAttribute('filter', isStart ? 'url(#glow-start)' : 'url(#glow-end)');
                g.appendChild(badge);

                const emojiText = createNS('text', {
                    x: node.x, y: node.y + (isElevated ? 5.5 : 4),
                    'text-anchor': 'middle', 'font-size': isElevated ? 16 : 12,
                });
                emojiText.classList.add('node-emoji', isElevated ? 'emoji-elevated' : 'emoji-normal');
                emojiText.textContent = emoji;
                g.appendChild(emojiText);

                if (isElevated) {
                    const tagGroup = createNS('g', {});
                    tagGroup.classList.add('elevated-tag', isStart ? 'tag-start' : 'tag-end');
                    const tagTextStr = isStart ? tr('svgStartTag', '🚩 START') : tr('svgDestTag', '🎯 DESTINATION');
                    const tagW = isStart ? 66 : 94;
                    const tagH = 18;
                    const tagX = Math.max(12, Math.min(1108 - tagW, node.x - tagW / 2));
                    const tagY = (node.y < 150) ? (node.y + 22) : (node.y - (tagH + 12));
                    tagGroup.appendChild(createNS('rect', {
                        x: tagX, y: tagY, width: tagW, height: tagH, rx: 9,
                        fill: isStart ? '#16A34A' : '#7C3AED', filter: 'url(#elevation-shadow)',
                    }));
                    const tagText = createNS('text', {
                        x: tagX + tagW / 2, y: tagY + 12.5, 'text-anchor': 'middle', 'font-size': 9.5, 'font-weight': 'bold', fill: '#FFFFFF',
                    });
                    tagText.textContent = tagTextStr;
                    tagGroup.appendChild(tagText);
                    g.appendChild(tagGroup);
                }

                let lx = node.x, ly = node.y - 17, anchor = 'middle';
                if (['seminar-hall', 'faculty-office', 'ff-ramp', 'library', 'cafeteria', 'gf-ramp', 'health-clinic', 'union-plaza', 'auditorium-foyer', 'hostel-block-gf', 'hostel-lift-gf'].includes(nid)) {
                    lx = node.x;
                    ly = node.y + (isElevated ? 27 : 22);
                } else if (node.x < 150 || (node.x > 500 && node.x < 620)) {
                    lx = node.x + (isElevated ? 22 : 16);
                    ly = node.y + 4;
                    anchor = 'start';
                } else if (node.x > 960) {
                    lx = node.x;
                    ly = node.y + 22;
                    anchor = 'middle';
                } else if (node.y > 450) {
                    ly = node.y + (isElevated ? 28 : 22);
                }
                const label = createNS('text', { x: lx, y: ly, 'text-anchor': anchor });
                label.classList.add('node-label');
                if (isElevated) label.classList.add('label-elevated', isStart ? 'label-start' : 'label-end');
                label.textContent = I18n ? I18n.nodeName(nid, node.name, svgLang) : node.name;
                g.appendChild(label);
            }
            ng.appendChild(g);
        }
        svg.appendChild(ng);
    }

    function attachHoldGesture(el, opts = {}) {
        if (!el) return () => {};
        const durationMs = opts.durationMs || 2000;
        let startTime = 0, rafId = null, completed = false, active = false;
        function resetVisual() {
            if (opts.progressEl) opts.progressEl.style.width = '0%';
            el.classList.remove('holding');
        }
        function cancel() {
            if (!active) return;
            active = false;
            if (rafId) cancelAnimationFrame(rafId);
            rafId = null;
            resetVisual();
            if (!completed && typeof opts.onCancel === 'function') opts.onCancel();
        }
        function step() {
            if (!active) return;
            const elapsed = performance.now() - startTime;
            const pct = Math.min(100, (elapsed / durationMs) * 100);
            if (opts.progressEl) opts.progressEl.style.width = `${pct.toFixed(1)}%`;
            if (typeof opts.onProgress === 'function') opts.onProgress(elapsed, durationMs, pct);
            if (elapsed >= durationMs) {
                completed = true; active = false; rafId = null; resetVisual();
                try { if (navigator.vibrate) navigator.vibrate([45, 30, 45]); } catch (e) {}
                if (typeof opts.onComplete === 'function') opts.onComplete();
                return;
            }
            rafId = requestAnimationFrame(step);
        }
        function begin(e) {
            if (e && e.button !== undefined && e.button !== 0) return;
            if (active) return;
            active = true; completed = false; startTime = performance.now();
            el.classList.add('holding');
            try { if (navigator.vibrate) navigator.vibrate(25); } catch (err) {}
            if (typeof opts.onStart === 'function') opts.onStart();
            rafId = requestAnimationFrame(step);
        }
        el.addEventListener('pointerdown', begin);
        el.addEventListener('pointerup', cancel);
        el.addEventListener('pointercancel', cancel);
        el.addEventListener('pointerleave', cancel);
        el.addEventListener('keydown', e => {
            if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); begin(); }
        });
        el.addEventListener('keyup', e => {
            if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); cancel(); }
        });
        return cancel;
    }

    function bindHardwareKeyHold(opts = {}) {
        const durationMs = opts.durationMs || 2000;
        const matchFn = opts.matchFn;
        if (typeof matchFn !== 'function') return () => {};
        let active = false, completed = false, startTime = 0, rafId = null;
        function reset() {
            active = false;
            if (rafId) cancelAnimationFrame(rafId);
            rafId = null;
            if (opts.progressEl) opts.progressEl.style.width = '0%';
        }
        function tick() {
            if (!active) return;
            const elapsed = performance.now() - startTime;
            const pct = Math.min(100, (elapsed / durationMs) * 100);
            if (opts.progressEl) opts.progressEl.style.width = `${pct.toFixed(1)}%`;
            if (typeof opts.onProgress === 'function') opts.onProgress(elapsed, durationMs, pct);
            if (elapsed >= durationMs) {
                completed = true; reset();
                try { if (navigator.vibrate) navigator.vibrate([50, 30, 50]); } catch (e) {}
                if (typeof opts.onComplete === 'function') opts.onComplete();
                return;
            }
            rafId = requestAnimationFrame(tick);
        }
        function onKeyDown(e) {
            const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
            if ((tag === 'input' || tag === 'textarea' || tag === 'select') && !opts.allowInsideInputs) return;
            if (!matchFn(e)) return;
            e.preventDefault();
            if (e.repeat || active) return;
            active = true; completed = false; startTime = performance.now();
            if (typeof opts.onStart === 'function') opts.onStart();
            rafId = requestAnimationFrame(tick);
        }
        function onKeyUp(e) {
            if (!active) return;
            if (matchFn(e) || e.key === 'Alt' || e.key === 'Control') {
                const wasCompleted = completed; reset();
                if (!wasCompleted && typeof opts.onCancel === 'function') opts.onCancel();
            }
        }
        document.addEventListener('keydown', onKeyDown);
        document.addEventListener('keyup', onKeyUp);
        window.addEventListener('blur', () => { if (active) { reset(); if (typeof opts.onCancel === 'function') opts.onCancel(); } });
        return () => { document.removeEventListener('keydown', onKeyDown); document.removeEventListener('keyup', onKeyUp); reset(); };
    }

    function initPowerEntryLauncher() {
        if (!document.body || document.body.dataset.powerEntry !== 'true') return;
        let btn = document.getElementById('btn-power-launch');
        if (!btn) {
            btn = document.createElement('button');
            btn.type = 'button';
            btn.id = 'btn-power-launch';
            btn.className = 'power-launch-fab';
            btn.setAttribute('aria-label', 'Hold Power button for 3 seconds to open Blind Navigation');
            btn.innerHTML = `
                <span class="power-fab-fill" id="power-launch-fill"></span>
                <span class="power-fab-content">
                    <strong>⏻ Hold Power 3s</strong>
                    <small id="power-launch-status">Open Blind Navigation</small>
                </span>
            `;
            document.body.appendChild(btn);
        }
        const fillEl = document.getElementById('power-launch-fill');
        const titleEl = btn.querySelector('strong');
        const statusEl = document.getElementById('power-launch-status');
        const ptr = (key, arg, fb) => {
            const I = global.AccessRouteI18n;
            if (!I) return fb;
            const v = I.t(key, I.getLang());
            if (typeof v === 'function') return v(arg);
            return typeof v === 'string' ? v : fb;
        };
        const syncFabLabels = () => {
            if (titleEl) titleEl.textContent = ptr('powerHoldTitle', null, '⏻ Hold Power 3s');
            if (statusEl) statusEl.textContent = ptr('powerHoldSub', null, 'Open Blind Navigation');
        };
        syncFabLabels();
        window.addEventListener('accessroute:langchange', syncFabLabels);
        const openBlindNav = () => {
            if (statusEl) statusEl.textContent = ptr('powerHoldOpening', null, 'Opening Blind Navigation...');
            window.location.href = 'visionroute.html?ready=1';
        };
        const resetMsg = () => { if (statusEl) statusEl.textContent = ptr('powerHoldReset', null, 'Hold 3s (or hold F9 / Alt+P)'); };
        const showProg = (elapsed) => {
            const left = Math.max(0, (3000 - elapsed) / 1000).toFixed(1);
            if (statusEl) statusEl.textContent = ptr('powerHoldMore', left, `Hold ${left}s more...`);
        };
        attachHoldGesture(btn, { durationMs: 3000, progressEl: fillEl, onProgress: showProg, onCancel: resetMsg, onComplete: openBlindNav });
        bindHardwareKeyHold({
            durationMs: 3000,
            progressEl: fillEl,
            matchFn: e => (e.key === 'Power' || e.key === 'WakeUp' || e.code === 'Power' || e.key === 'F9' || (e.altKey && e.key.toLowerCase() === 'p')),
            onProgress: showProg,
            onCancel: resetMsg,
            onComplete: openBlindNav,
        });
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initPowerEntryLauncher);
    else initPowerEntryLauncher();

    global.AccessRouteShared = {
        FALLBACK_BUILDINGS,
        FALLBACK_NODES,
        FALLBACK_EDGES,
        FALLBACK_FACILITIES,
        NODE_EMOJIS,
        NODE_ICONS,
        TYPE_COLORS,
        NODE_COLORS,
        REASON_LABELS,
        OBSTACLE_CATEGORIES,
        REPORTABLE_BLIND_CATEGORIES,
        checkBackend,
        apiRequest,
        getAuthSession,
        setAuthSession,
        clearAuthSession,
        getAuthToken,
        getAuthUser,
        loadCampusData,
        createDualCampusMaps,
        readLocalBarriers,
        writeLocalBarriers,
        readLocalObservations,
        writeLocalObservations,
        readBlindMemory,
        writeBlindMemory,
        buildBlindMemoryFromObservations,
        astarRoute,
        dijkstraRoute: astarRoute,
        renderCampusSVG,
        attachHoldGesture,
        bindHardwareKeyHold,
    };
})(window);
