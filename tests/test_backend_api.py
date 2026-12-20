"""
Comprehensive Automated Test Suite for AccessRoute + Blind Navigation (VisionRoute)
Runs the real Starlette/Uvicorn HTTP server in a test thread over an isolated temporary SQLite DB
and probes all REST APIs, CV algorithms, safety protocols, and database workflows.
"""

from __future__ import annotations

import base64
import io
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import requests
import uvicorn
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import db
import server


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def encode_img_data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def make_corridor_base() -> Image.Image:
    img = Image.new("RGB", (480, 340), (216, 222, 230))
    d = ImageDraw.Draw(img)
    d.polygon([(0, 0), (130, 142), (130, 221), (0, 340)], fill=(203, 213, 225))
    d.polygon([(480, 0), (350, 142), (350, 221), (480, 340)], fill=(203, 213, 225))
    d.rectangle([(0, 153), (480, 340)], fill=(148, 163, 184))
    for y in range(175, 340, 28):
        d.line([(0, y), (480, y)], fill=(130, 146, 166), width=1)
    return img


class AccessRouteIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.test_db = Path(cls.tmpdir.name) / "test_accessroute.db"
        cls.test_uploads = Path(cls.tmpdir.name) / "uploads"
        os.environ["ACCESSROUTE_DB_PATH"] = str(cls.test_db)
        os.environ["ACCESSROUTE_UPLOADS_DIR"] = str(cls.test_uploads)
        os.environ.setdefault("ACCESSROUTE_JWT_SECRET", "test-suite-jwt-secret-key-at-least-32-chars")
        db.init_db(cls.test_db)

        # Keep generous rate limits inside functional test fixture (rate limiting tested explicitly in test_phase2.py)
        cls._prev_rate_env = os.environ.get("ACCESSROUTE_RATE_LIMIT_PER_MIN")
        cls._prev_auth_env = os.environ.get("ACCESSROUTE_AUTH_RATE_LIMIT_PER_MIN")
        os.environ["ACCESSROUTE_RATE_LIMIT_PER_MIN"] = "5000"
        os.environ["ACCESSROUTE_AUTH_RATE_LIMIT_PER_MIN"] = "500"
        server.rate_limiter.reset()

        cls.port = find_free_port()
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.http = requests.Session()
        cls.http.trust_env = False
        cls.uv_config = uvicorn.Config(server.app, host="127.0.0.1", port=cls.port, log_level="warning")
        cls.uv_server = uvicorn.Server(cls.uv_config)
        cls.thread = threading.Thread(target=cls.uv_server.run, daemon=True)
        cls.thread.start()

        for _ in range(50):
            try:
                r = cls.http.get(f"{cls.base_url}/api/health", timeout=0.5)
                if r.status_code == 200:
                    break
            except Exception:
                time.sleep(0.1)

        login_res = cls.http.post(
            f"{cls.base_url}/api/auth/login",
            json={"username": "admin", "password": "Admin@123"},
            timeout=3,
        )
        assert login_res.status_code == 200, f"Admin login failed: {login_res.text}"
        cls.admin_token = login_res.json()["token"]

    @classmethod
    def tearDownClass(cls):
        cls.http.close()
        cls.uv_server.should_exit = True
        cls.thread.join(timeout=3)
        if cls._prev_rate_env is None:
            os.environ.pop("ACCESSROUTE_RATE_LIMIT_PER_MIN", None)
        else:
            os.environ["ACCESSROUTE_RATE_LIMIT_PER_MIN"] = cls._prev_rate_env
        if cls._prev_auth_env is None:
            os.environ.pop("ACCESSROUTE_AUTH_RATE_LIMIT_PER_MIN", None)
        else:
            os.environ["ACCESSROUTE_AUTH_RATE_LIMIT_PER_MIN"] = cls._prev_auth_env
        server.rate_limiter.reset()
        os.environ.pop("ACCESSROUTE_DB_PATH", None)
        os.environ.pop("ACCESSROUTE_UPLOADS_DIR", None)
        cls.tmpdir.cleanup()

    def setUp(self):
        self.http.post(f"{self.base_url}/api/demo/1", timeout=3)
        with db.get_connection(self.test_db) as conn:
            conn.execute("DELETE FROM obstacle_observations")
            conn.execute("DELETE FROM assistance_requests")

    def test_01_schema_static_pages_and_seed_data(self):
        with db.get_connection(self.test_db) as conn:
            obs_cols = [r["name"] for r in conn.execute("PRAGMA table_info(obstacle_observations)")]
            ab_cols = [r["name"] for r in conn.execute("PRAGMA table_info(active_barriers)")]
        required_cols = [
            "observation_id", "obstacle_type", "description", "image_reference",
            "location", "route_segment_id", "confidence", "reported_by", "source",
            "nav_mode", "created_at", "verification_status", "verified_by", "verified_at",
        ]
        for col in required_cols:
            self.assertIn(col, obs_cols, f"Missing required column: {col}")
        self.assertIn("scope", ab_cols)

        # Verify all HTML portals are served cleanly
        for page in ("index.html", "user.html", "visionroute.html", "qr.html"):
            r = self.http.get(f"{self.base_url}/{page}", timeout=3)
            self.assertEqual(r.status_code, 200, f"Failed serving {page}")

        # Verify user.html does NOT expose Admin link or any obstacle reporting controls
        user_html = self.http.get(f"{self.base_url}/user.html", timeout=3).text
        self.assertIn("visionroute.html", user_html)
        self.assertIn("Blind Navigation", user_html)
        self.assertNotIn('href="index.html"', user_html)
        self.assertNotIn("Report Obstacle", user_html)

        body = self.http.get(f"{self.base_url}/api/campus", timeout=3).json()
        self.assertEqual(len(body["nodes"]), 34)
        self.assertEqual(len(body["edges"]), 39)
        self.assertEqual(len(body["facilities"]), 9)
        self.assertEqual(len(body["buildings"]), 5)
        self.assertEqual(len(body["wheelchairBarriers"]), 0)
        self.assertEqual(len(body["blindBarriers"]), 0)

    def test_02_wheelchair_routing_and_safety_refusal_scenarios(self):
        r1 = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=seminar-hall&mode=wheelchair&stepFree=true&maxSlope=8&minWidth=75").json()
        self.assertTrue(r1["found"])
        self.assertEqual(r1["totalDistance"], 113)
        self.assertIn("ff-lift", r1["path"])

        self.assertEqual(self.http.post(f"{self.base_url}/api/demo/2").status_code, 200)
        r2 = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=seminar-hall&mode=wheelchair&stepFree=true&maxSlope=8&minWidth=75").json()
        self.assertTrue(r2["found"])
        self.assertEqual(r2["totalDistance"], 138)
        self.assertIn("gf-ramp", r2["path"])

        self.assertEqual(self.http.post(f"{self.base_url}/api/demo/3").status_code, 200)
        r3 = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=seminar-hall&mode=wheelchair&stepFree=true&maxSlope=8&minWidth=75").json()
        self.assertFalse(r3["found"])
        self.assertGreaterEqual(len(r3["blockedFacilities"]), 2)

    def test_03_cv_detectors_and_safety_boundaries(self):
        # 1. Dark / Unclear visibility
        dark = Image.new("RGB", (480, 340), (6, 6, 8))
        res_dark = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(dark),
            "location": "South Corridor",
            "routeSegmentId": "e4",
            "isSimulatedFeed": True,
        }).json()
        self.assertTrue(res_dark["unclearPath"])
        self.assertIn("unclear", res_dark["primaryWarning"]["voice"].lower())

        # 2. Construction orange barricade -> warns Blind user ONLY (does NOT report to Admin!)
        con_img = make_corridor_base()
        dc = ImageDraw.Draw(con_img)
        dc.rectangle([(115, 175), (365, 255)], fill=(249, 115, 22))
        res_con = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(con_img),
            "location": "South Corridor",
            "routeSegmentId": "e4",
            "isSimulatedFeed": True,
        }).json()
        self.assertEqual(res_con["status"], "hazard_detected")
        self.assertIn("construction", [d["category"] for d in res_con["detections"]])
        self.assertTrue(res_con["warnOnly"])
        self.assertFalse(res_con["adminReported"])
        self.assertEqual(len(res_con["environmentalChanges"]), 0)

        # 3. Stairs periodic pattern -> warns Blind user ONLY (NO Admin report!)
        stairs_img = make_corridor_base()
        ds = ImageDraw.Draw(stairs_img)
        for k in range(8):
            y_top = 120 + k * 24
            ds.rectangle([(86, y_top), (394, y_top + 10)], fill=(71, 85, 105))
            ds.rectangle([(86, y_top + 10), (394, y_top + 24)], fill=(226, 232, 240))
        res_stairs = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(stairs_img),
            "location": "North Corridor",
            "routeSegmentId": "e7",
            "isSimulatedFeed": True,
        }).json()
        self.assertIn("stairs-steps", [d["category"] for d in res_stairs["detections"]])
        self.assertTrue(res_stairs["warnOnly"])
        self.assertFalse(res_stairs["adminReported"])

        # 4. Water spill glossy reflection -> REPORTABLE (Pending Verification on Blind Map ONLY, NEVER Wheelchair!)
        water_img = Image.new("RGB", (480, 340), (124, 139, 158))
        dw = ImageDraw.Draw(water_img)
        dw.rectangle([(0, 0), (480, 150)], fill=(208, 214, 222))
        dw.ellipse([(130, 200), (350, 300)], fill=(248, 250, 252))
        res_water = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(water_img),
            "location": "Paved Walkway",
            "routeSegmentId": "e1",
            "isSimulatedFeed": True,
        }).json()
        water_dets = [d for d in res_water["detections"] if d["category"] == "water-spill"]
        self.assertGreaterEqual(len(water_dets), 1)
        self.assertTrue(water_dets[0]["uncertain"])
        self.assertTrue(res_water["adminReported"])
        self.assertEqual(res_water["environmentalChanges"][0]["verification_status"], "Pending Verification")
        # Duplicate merge on water-spill
        res_water_dup = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(water_img),
            "location": "Paved Walkway",
            "routeSegmentId": "e1",
            "isSimulatedFeed": True,
        }).json()
        self.assertTrue(res_water_dup["environmentalChanges"][0]["deduplicated"])
        self.assertEqual(res_water_dup["environmentalChanges"][0]["duplicate_count"], 2)

        # Resolve water-spill on e1 so e1 does not block main-gate for remaining sub-checks
        self.http.patch(
            f"{self.base_url}/api/observations/{res_water['environmentalChanges'][0]['observation_id']}",
            json={"action": "resolve", "verifiedBy": "Campus Admin"},
        )

        # 5. Dark pit / cavity -> REPORTABLE (blocks Blind Map e2 immediately, Wheelchair e2 stays open!)
        pit_img = Image.new("RGB", (480, 340), (203, 213, 225))
        dp = ImageDraw.Draw(pit_img)
        dp.ellipse([(155, 205), (325, 295)], fill=(9, 13, 22))
        res_pit = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(pit_img),
            "location": "Side Path",
            "routeSegmentId": "e2",
            "isSimulatedFeed": True,
        }).json()
        pit_dets = [d for d in res_pit["detections"] if d["category"] == "pit-hole"]
        self.assertGreaterEqual(len(pit_dets), 1)
        self.assertTrue(pit_dets[0]["uncertain"])
        self.assertTrue(res_pit["adminReported"])

        # 5b. Faceted floor rock -> REPORTABLE (blocks Blind Map e12 immediately, Wheelchair STILL 113m via e12!)
        rock_img = make_corridor_base()
        drock = ImageDraw.Draw(rock_img)
        drock.polygon([(178, 278), (187, 224), (221, 200), (264, 214), (283, 265), (245, 289)], fill=(87, 83, 78))
        drock.polygon([(187, 224), (221, 200), (250, 234), (206, 245)], fill=(120, 113, 108))
        drock.polygon([(206, 245), (250, 234), (283, 265), (245, 289)], fill=(63, 58, 54))
        drock.rectangle([(202, 218), (216, 225)], fill=(135, 128, 122))
        drock.rectangle([(230, 252), (246, 258)], fill=(135, 128, 122))
        drock.rectangle([(216, 231), (228, 239)], fill=(74, 69, 64))
        res_rock = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(rock_img),
            "location": "Passenger Lift Lobby",
            "routeSegmentId": "e12",
            "isSimulatedFeed": True,
        }).json()
        self.assertIn("rock-debris", [d["category"] for d in res_rock["detections"]])
        self.assertTrue(res_rock["adminReported"])

        # Blind route reroutes around e12 -> 138m via Ramp, while Wheelchair route STAYS 113m via Lift!
        blind_route = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=seminar-hall&mode=blind&stepFree=true&maxSlope=15&minWidth=70").json()
        wc_route = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=seminar-hall&mode=wheelchair&stepFree=true&maxSlope=8&minWidth=75").json()
        self.assertTrue(blind_route["found"] and blind_route["totalDistance"] == 138)
        self.assertTrue(wc_route["found"] and wc_route["totalDistance"] == 113)

        # 6. Upright Person silhouette (Warn-Only — MUST NOT report to Admin!)
        person_img = make_corridor_base()
        dper = ImageDraw.Draw(person_img)
        dper.rectangle([(185, 115), (255, 265)], fill=(30, 41, 59))
        dper.ellipse([(198, 70), (242, 114)], fill=(253, 186, 116))
        res_per = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(person_img),
            "location": "Central Lobby",
            "routeSegmentId": "e5",
            "isSimulatedFeed": True,
        }).json()
        self.assertIn("person", [d["category"] for d in res_per["detections"]])
        self.assertTrue(res_per["warnOnly"])
        self.assertFalse(res_per["adminReported"])
        self.assertEqual(len(res_per["environmentalChanges"]), 0)
        self.assertIsNotNone(res_per["primaryWarning"]["approx_distance_m"])
        self.assertIn(res_per["primaryWarning"]["avoid_side"], ("left", "right"))

        # 6b. Pole / Pillar (Warn-Only — estimates distance + right/left clearance, MUST NOT report to Admin!)
        pole_img = make_corridor_base()
        dpole = ImageDraw.Draw(pole_img)
        dpole.rectangle([(192, 41), (222, 292)], fill=(30, 41, 59))
        dpole.rectangle([(199, 41), (206, 292)], fill=(71, 85, 105))
        res_pole = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(pole_img),
            "location": "North Corridor",
            "routeSegmentId": "e5",
            "isSimulatedFeed": True,
        }).json()
        self.assertIn("pole-pillar", [d["category"] for d in res_pole["detections"]])
        self.assertTrue(res_pole["warnOnly"])
        self.assertFalse(res_pole["adminReported"])
        self.assertEqual(len(res_pole["environmentalChanges"]), 0)
        self.assertEqual(res_pole["primaryWarning"]["avoid_side"], "right")

        # 7. Bag / Floor object (Warn-Only — MUST NOT report to Admin!)
        bag_img = make_corridor_base()
        dbag = ImageDraw.Draw(bag_img)
        dbag.rectangle([(192, 218), (278, 292)], fill=(29, 78, 216))
        dbag.rectangle([(206, 235), (264, 252)], fill=(245, 158, 11))
        res_bag = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(bag_img),
            "location": "Lab 202 Entrance",
            "routeSegmentId": "e21",
            "isSimulatedFeed": True,
        }).json()
        self.assertIn("floor-object-bag", [d["category"] for d in res_bag["detections"]])
        self.assertTrue(res_bag["warnOnly"])
        self.assertFalse(res_bag["adminReported"])

        # 8. Closed Door / Wall closure (Warn-Only — MUST NOT report to Admin!)
        door_img = make_corridor_base()
        ddoor = ImageDraw.Draw(door_img)
        ddoor.rectangle([(90, 40), (390, 272)], fill=(51, 65, 85))
        ddoor.rectangle([(110, 54), (370, 265)], fill=(217, 185, 155))
        ddoor.rectangle([(331, 156), (347, 166)], fill=(100, 116, 139))
        res_door = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(door_img),
            "location": "Faculty Office Door",
            "routeSegmentId": "e23",
            "isSimulatedFeed": True,
        }).json()
        self.assertIn("wall-door", [d["category"] for d in res_door["detections"]])
        self.assertTrue(res_door["warnOnly"])
        self.assertFalse(res_door["adminReported"])
        self.assertEqual(len(res_door["environmentalChanges"]), 0)

        # Confirm ONLY pit-hole, rock-debris, and water-spill exist in Admin DB
        all_obs = self.http.get(f"{self.base_url}/api/observations").json()["observations"]
        for obs in all_obs:
            self.assertIn(obs["obstacle_type"], ("pit-hole", "rock-debris", "water-spill"))

        # 9. COCO-SSD Neural Detection Fusion (bicycle in path -> warns user, no report)
        res_coco = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(make_corridor_base()),
            "location": "Side Path",
            "routeSegmentId": "e2",
            "neuralDetections": [{"class": "bicycle", "score": 0.84, "bbox": [0.3, 0.45, 0.4, 0.45]}],
            "isSimulatedFeed": False,
        }).json()
        self.assertIn("vehicle-bicycle", [d["category"] for d in res_coco["detections"]])
        self.assertIn("COCO-SSD", res_coco["engine"])
        self.assertFalse(res_coco["adminReported"])

    def test_04_user_report_isolation_and_blind_memory_lifecycle(self):
        sample_img = encode_img_data_url(make_corridor_base())

        # Wheelchair user report MUST be rejected (HTTP 403)!
        wc_reject = self.http.post(f"{self.base_url}/api/observations", json={
            "navMode": "wheelchair",
            "obstacleType": "pit-hole",
            "location": "Main Gate",
            "routeSegmentId": "e1",
            "reportedBy": "Wheelchair User",
            "source": "User Report",
        })
        self.assertEqual(wc_reject.status_code, 403)

        # Vertical pole / person report MUST be rejected (HTTP 400)!
        pole_reject = self.http.post(f"{self.base_url}/api/observations", json={
            "navMode": "blind",
            "obstacleType": "pole-pillar",
            "location": "North Corridor",
            "routeSegmentId": "e5",
            "reportedBy": "Blind Navigator User",
            "source": "User Report",
        })
        self.assertEqual(pole_reject.status_code, 400)

        # Valid Blind report on e10 (pit-hole) -> immediately stored in Blind memory & blocks Blind e10, Wheelchair stays open!
        rep_res = self.http.post(f"{self.base_url}/api/observations", json={
            "navMode": "blind",
            "obstacleType": "pit-hole",
            "description": "Deep pavement pit at Library ramp entry.",
            "imageDataUrl": sample_img,
            "location": "Library Entry",
            "routeSegmentId": "e10",
            "reportedBy": "Blind Navigator User",
            "source": "User Report",
        })
        self.assertEqual(rep_res.status_code, 201)
        obs = rep_res.json()["observation"]
        obs_id = obs["observation_id"]
        self.assertEqual(obs["verification_status"], "Pending Verification")
        self.assertEqual(obs["affects_wheelchair"], 0)
        self.assertEqual(obs["affects_blind"], 1)
        self.assertEqual(obs["route_blocked"], 1)

        # Confirm Blind route is ALREADY blocked in memory while Pending Verification, AND Wheelchair is unaffected!
        r_blind_pending = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=library&mode=blind&stepFree=true&maxSlope=15&minWidth=70").json()
        r_wc_open = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=library&mode=wheelchair&stepFree=true").json()
        self.assertFalse(r_blind_pending["found"])
        self.assertTrue(r_wc_open["found"])

        # Admin Approves Blind Report -> verified Blind hazard stays blocked, Wheelchair STILL unaffected!
        app_res = self.http.patch(f"{self.base_url}/api/observations/{obs_id}", json={
            "action": "approve",
            "verifiedBy": "Campus Admin",
        }).json()
        self.assertEqual(app_res["observation"]["verification_status"], "Verified")
        self.assertEqual(app_res["observation"]["route_blocked"], 1)

        r_blind_verified = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=library&mode=blind&stepFree=true&maxSlope=15&minWidth=70").json()
        r_wc_still_open = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=library&mode=wheelchair&stepFree=true").json()
        self.assertFalse(r_blind_verified["found"])
        self.assertTrue(r_wc_still_open["found"])

        # Clear observation logs disappearance check without reopening Blind route automatically
        clear_img = make_corridor_base()
        res_clear = self.http.post(f"{self.base_url}/api/vision/analyze", json={
            "imageDataUrl": encode_img_data_url(clear_img),
            "location": "Library Entry",
            "routeSegmentId": "e10",
            "isSimulatedFeed": True,
        }).json()
        self.assertTrue(res_clear["pathClear"])
        disappear_obs = [c for c in res_clear["environmentalChanges"] if c["change_type"] == "disappeared_obstacle"]
        self.assertEqual(len(disappear_obs), 1)

        # Admin marks observation Resolved -> restores Blind route and removes from Blind memory!
        res_resolve = self.http.patch(f"{self.base_url}/api/observations/{obs_id}", json={
            "action": "resolve",
            "verifiedBy": "Campus Admin",
        }).json()
        self.assertEqual(res_resolve["observation"]["verification_status"], "Resolved")

        r_blind_restored = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=library&mode=blind&stepFree=true&maxSlope=15&minWidth=70").json()
        self.assertTrue(r_blind_restored["found"])

    def test_05_reject_unblocks_blind_admin_blocks_wheelchair_and_assistance(self):
        obs_res = self.http.post(f"{self.base_url}/api/observations", json={
            "navMode": "blind",
            "obstacleType": "water-spill",
            "description": "Sun glare misclassification test",
            "location": "North Corridor",
            "routeSegmentId": "e5",
            "reportedBy": "VisionRoute AI Camera",
            "source": "AI Detection",
            "confidence": 0.49,
        }).json()["observation"]

        # While pending, Blind route main-gate -> gf-lift detours around e5 (> 71m, e5 absent), Wheelchair still uses e5 (71m)!
        b_pending = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=gf-lift&mode=blind&stepFree=true&maxSlope=15&minWidth=70").json()
        wc_unaffected = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=gf-lift&mode=wheelchair&stepFree=true").json()
        self.assertNotIn("e5", [e["id"] for e in b_pending["edges"]])
        self.assertGreater(b_pending["totalDistance"], 71)
        self.assertIn("e5", [e["id"] for e in wc_unaffected["edges"]])
        self.assertEqual(wc_unaffected["totalDistance"], 71)

        rej = self.http.patch(f"{self.base_url}/api/observations/{obs_res['observation_id']}", json={
            "action": "reject",
            "verifiedBy": "Campus Admin",
        }).json()["observation"]
        self.assertEqual(rej["verification_status"], "Rejected")

        # Blind route unblocked after Reject -> e5 restored (71m)!
        b_unblocked = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=gf-lift&mode=blind&stepFree=true&maxSlope=15&minWidth=70").json()
        self.assertTrue(b_unblocked["found"])
        self.assertIn("e5", [e["id"] for e in b_unblocked["edges"]])
        self.assertEqual(b_unblocked["totalDistance"], 71)

        # Admin explicitly blocks e12 on Wheelchair Map -> ONLY Wheelchair reroutes (138m), Blind still 113m!
        self.http.post(f"{self.base_url}/api/barriers", json={
            "edgeId": "e12",
            "reason": "out-of-service",
            "reportedBy": "Campus Admin",
            "scope": "wheelchair",
        })
        wc_rerouted = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=seminar-hall&mode=wheelchair&stepFree=true&maxSlope=8&minWidth=75").json()
        b_isolated = self.http.get(f"{self.base_url}/api/route?source=main-gate&destination=seminar-hall&mode=blind&stepFree=true&maxSlope=15&minWidth=70").json()
        self.assertEqual(wc_rerouted["totalDistance"], 138)
        self.assertEqual(b_isolated["totalDistance"], 113)

        assist = self.http.post(f"{self.base_url}/api/assistance", json={
            "module": "blind",
            "location": "Central Lobby (Floor 0)",
            "routeSegmentId": "e5",
            "reason": "Testing emergency assistance trigger",
        })
        self.assertEqual(assist.status_code, 201)
        req_id = assist.json()["request"]["request_id"]
        list_res = self.http.get(f"{self.base_url}/api/assistance").json()["requests"]
        self.assertTrue(any(r["request_id"] == req_id for r in list_res))


if __name__ == "__main__":
    unittest.main(verbosity=2)
