# ♿ AccessRoute — Project Documentation & Technical Report

**Theme**: AI for Bharat · Smart Infrastructure · Open Innovation  
**Build Type**: Software-First Accessible Navigation System  
**Testbed**: Dual-Floor College Academic Building (Measured Topological Network)  
**Document Version**: 1.0 (Production-Ready Prototype)  
**File Size**: < 1 MB  

---

## 1. Executive Summary

Physical accessibility measures mandated under the **Sugamya Bharat Abhiyan (Accessible India Campaign)**—such as ramps, lifts, and tactile paving—are vital for inclusive education and smart public infrastructure. However, real-world accessibility is not a permanent, static attribute; it is a **dynamic, hourly condition**. A single out-of-service lift, a ramp closed for monsoon drainage work, or a corridor blocked by construction immediately renders a supposedly "accessible" building impassable.

**AccessRoute** bridges the gap between static civil infrastructure and real-time navigation. It is a dual-portal smart campus navigation platform that factors in individual mobility constraints (step-free mandates, maximum slope tolerances, minimum doorway clearances) and dynamically reroutes wheelchair users around temporary physical obstructions. Crucially, AccessRoute enforces a **strict safety refusal protocol**: when all verified step-free routes are blocked, it refuses to recommend hazardous alternatives like stairs, issuing an emergency safety advisory instead.

---

## 2. Target Users

AccessRoute is designed for distinct user cohorts across university campuses, hospitals, and public facilities:

### 2.1 Primary End-Users (Mobility Seekers)
1. **Manual Wheelchair Users**:
   - *Key Constraints*: Inability to traverse stairs; high sensitivity to steep inclines (standard threshold: $\le 8\%$ slope); requires adequate doorway clearance ($\ge 75\text{ cm}$).
   - *Value Delivered*: Routes filtered strictly for gentle ramps, elevators, and wide corridors; advance warnings on incline changes.
2. **Motorized / Power Wheelchair Users**:
   - *Key Constraints*: Can tolerate moderate slopes ($\le 10\%$), but requires wider turning radii and doorways ($\ge 80\text{ cm}$); completely dependent on functional lifts for vertical transit.
   - *Value Delivered*: Guarantees elevator operational verification before routing to upper floors.
3. **Persons with Temporary Mobility Impairments**:
   - *Key Cohort*: Students or faculty on crutches, recovering from surgery, or using walking frames.
   - *Value Delivered*: Step-free navigation reduces physical strain and prevents secondary injury.
4. **Campus Visitors & Delivery Handlers**:
   - Parents with strollers, elderly visitors, and facility staff transporting heavy cart loads across multi-level facilities.

### 2.2 Secondary Users (Facility Administrators & Maintenance Staff)
1. **Campus Estate & Facilities Management**:
   - Logs maintenance schedules, elevator breakdowns, and construction zones.
   - Monitors verification ages to prevent stale reports from misinforming travelers.
2. **Campus Security & Mobility Assist Officers**:
   - Receives automatic notifications when safety refusal alerts trigger, enabling rapid in-person assistance dispatch.

---

## 3. Working Prototype: Features & Known Limitations

### 3.1 Features That Work (Fully Implemented)

| Feature | Working Implementation Details |
|---|---|
| **Graph-Based Topological Mapping** | Measured dual-floor network: 22 nodes (entrances, rooms, junctions, lifts, stairs, ramps) and 24 bidirectional edges. |
| **Constrained Dijkstra Routing** | Filters out inaccessible edges before calculating the shortest path based on user preferences. |
| **Personal Mobility Presets** | Three instant profiles: **Manual Chair** (slope $\le 8\%$, width $\ge 75\text{ cm}$), **Power Chair** (slope $\le 10\%$, width $\ge 80\text{ cm}$), and **Custom**. |
| **Dual Interactive SVG Map** | Visualizes Ground Floor and First Floor simultaneously with room-specific emojis, path types, and floor transitions. |
| **Elevated Start/Destination Pins** | Selected origin glows with a green ripple halo and a floating `🚩 START` chip; destination glows purple with `🎯 DESTINATION`. |
| **Live Barrier Reporting & Rerouting** | Immediate recalculation when lifts or ramps are reported out of service, with visual barrier markers (`⛔ BLOCKED`). |
| **Report Verification Timestamps** | Tracks report age with color-coded status badges: **Fresh** (<30 min), **Aging** (30–120 min), and **Stale** (>2 hrs). |
| **Safety Refusal Protocol (No-Safe-Route Warning)** | Refuses to suggest stairs or unverified paths when all accessible routes fail. Displays emergency assistance helpline info. |
| **Real-Time Cross-Portal Synchronization** | Changes in the Admin Console immediately propagate to the User Navigator via `localStorage` event broadcasting. |
| **Zero-Install Mobile Onboarding** | Scannable QR code (`qr.html` & PNG/SVG) enables smartphone access on local Wi-Fi without app downloads. |
| **1-Tap Quick Destinations** | One-touch chips (`🎓 Seminar Hall`, `📚 Library`, `☕ Cafeteria`, `💻 Lab 201`) for instant routing. |

### 3.2 Known Limitations & Scope Limits

1. **Testbed Scope**:
   - *Current*: Mapped to a single multi-floor academic building block (IIT Delhi Block VI layout).
   - *Future*: Expanding to multi-building outdoor-indoor campus topologies via GeoJSON / OpenStreetMap integration.
2. **Reporting Mechanism**:
   - *Current*: Administrative logging via portal toggles and quick-scenario simulation buttons.
   - *Future*: Automated IoT telemetry (lift power monitors, vibration sensors) and crowd-verified user reporting.
3. **Indoor Positioning**:
   - *Current*: Users select origin and destination manually or click on map pins.
   - *Future*: Bluetooth Low Energy (BLE) beacons or Wi-Fi RTT trilateration for automated "You Are Here" positioning.
4. **Data Synchronization**:
   - *Current*: Local web storage (`localStorage`) and local Wi-Fi HTTP daemon for hackathon presentation simplicity.
   - *Future*: Centralized WebSocket server / cloud database (PostgreSQL/Firebase) for multi-campus synchronization.

---

## 4. Technical Architecture & Algorithms

### 4.1 Campus Graph Representation
- **Graph Definition**: $G = (V, E)$
- **Vertices ($V$)**: $v \in V$ characterized by $\{ \text{id}, \text{name}, \text{floor}, x, y, \text{type} \}$.
- **Edges ($E$)**: $e = (u, v) \in E$ characterized by:
  - $d(e)$: Physical length in meters
  - $s(e)$: Incline / slope gradient percentage ($0\%$ flat, $8\%$ ramp, $60\%$ stairs)
  - $w(e)$: Minimum passage / doorway width in centimeters
  - $\text{stepFree}(e)$: Boolean indicator ($\text{true}$ for corridors, ramps, lifts; $\text{false}$ for stairs)
  - $\text{blocked}(e)$: Real-time operational availability status

### 4.2 Constrained Dijkstra Pathfinding
1. **Edge Pruning Phase**: Given user constraints $C = (\text{stepFreeReq}, s_{\max}, w_{\min})$ and active barrier set $B$:
   $$E_{\text{valid}} = \{ e \in E \mid e \notin B \land (\neg C.\text{stepFreeReq} \lor e.\text{stepFree}) \land e.s \le C.s_{\max} \land e.w \ge C.w_{\min} \}$$
2. **Shortest Path Search**:
   Compute minimum cost $\min \sum_{e \in P} d(e)$ from source $S$ to target $T$ over sub-graph $G' = (V, E_{\text{valid}})$.
3. **Safety Guard**: If distance to target $T$ remains $\infty$, trigger the Safety Refusal Protocol; do **not** fall back to $E \setminus E_{\text{valid}}$.

---

## 5. Live Demonstration Scenarios for Evaluators

| Step | Action Taken | System Response & Technical Outcome |
|---|---|---|
| **Demo 1: Baseline** | User selects `Main Gate` → `Seminar Hall` | Finds shortest step-free path via **Passenger Lift** ($113\text{ m}$, $\sim 2\text{ min}$). |
| **Demo 2: Lift Failure** | Admin marks **Passenger Lift** as broken | Graph drops lift edge; system auto-reroutes via **Outdoor Ramp** ($154\text{ m}$, $\sim 3\text{ min}$). |
| **Demo 3: Ramp Blocked** | Admin reports **Outdoor Ramp** under construction | All step-free vertical links severed. **Safety Alert Modal** triggers: refuses stairs, lists barriers, provides helpline. |

---

## 6. Conclusion & Vision for Bharat

AccessRoute demonstrates that making India accessible does not always require rebuilding physical concrete—it requires **intelligent, real-time coordination of existing infrastructure**. By providing open-source, mobile-accessible, and safety-first navigation, AccessRoute sets a standard for smart universities, transit terminals, and public hospitals across India.
