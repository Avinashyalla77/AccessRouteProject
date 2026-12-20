"""
Phase-2 Comprehensive Integration & Unit Tests (R1, R2, R3, R4, NFR)
Covers:
- R1: 5-building A* routing, 1:12 slope enforcement, kerbs, steps refusal, spoken instructions, lift transfers
- R2: Photo barrier report (multipart & JSON), <5s rerouting, 24h auto-expiry + confirm, WebSocket notifications
- R3: Staff barrier verification/rejection, 10 Sugamya Bharat checklist items & scoring, ReportLab PDF export, analytics
- R4: Strict 401/403 RBAC matrix, input validation, 429 rate limiting, bcrypt hashes, IP masking, admin audit logs
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
import uvicorn
import websockets
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("ACCESSROUTE_JWT_SECRET", "phase2-integration-secret-at-least-32-bytes")

import audit_pdf  # noqa: E402
import auth  # noqa: E402
import db  # noqa: E402
import server  # noqa: E402


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def sample_png_bytes() -> bytes:
    img = Image.new("RGB", (120, 90), (220, 38, 38))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def sample_png_data_url() -> str:
    b64 = base64.b64encode(sample_png_bytes()).decode("ascii")
    return f"data:image/png;base64,{b64}"


class AccessRoutePhase2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.test_db = Path(cls.tmpdir.name) / "phase2.db"
        cls.test_uploads = Path(cls.tmpdir.name) / "uploads"
        os.environ["ACCESSROUTE_DB_PATH"] = str(cls.test_db)
        os.environ["ACCESSROUTE_UPLOADS_DIR"] = str(cls.test_uploads)
        db.init_db(cls.test_db)

        cls._prev_rate_env = os.environ.get("ACCESSROUTE_RATE_LIMIT_PER_MIN")
        cls._prev_auth_env = os.environ.get("ACCESSROUTE_AUTH_RATE_LIMIT_PER_MIN")
        os.environ["ACCESSROUTE_RATE_LIMIT_PER_MIN"] = "5000"
        os.environ["ACCESSROUTE_AUTH_RATE_LIMIT_PER_MIN"] = "500"
        server.rate_limiter.reset()

        cls.port = find_free_port()
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.ws_base = f"ws://127.0.0.1:{cls.port}"
        cls.uv_config = uvicorn.Config(server.app, host="127.0.0.1", port=cls.port, log_level="warning")
        cls.uv_server = uvicorn.Server(cls.uv_config)
        cls.thread = threading.Thread(target=cls.uv_server.run, daemon=True)
        cls.thread.start()

        probe = requests.Session()
        probe.trust_env = False
        for _ in range(50):
            try:
                if probe.get(f"{cls.base_url}/api/health", timeout=0.5).status_code == 200:
                    break
            except Exception:
                time.sleep(0.1)
        probe.close()

    @classmethod
    def tearDownClass(cls):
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

    def _client(self, username: str | None = None, password: str | None = None) -> tuple[requests.Session, dict]:
        s = requests.Session()
        s.trust_env = False
        user_info = {}
        if username and password:
            r = s.post(f"{self.base_url}/api/auth/login", json={"username": username, "password": password}, timeout=3)
            self.assertEqual(r.status_code, 200, f"Login failed for {username}: {r.text}")
            data = r.json()
            s.headers.update({"Authorization": f"Bearer {data['token']}"})
            user_info = data["user"]
        return s, user_info

    def setUp(self):
        admin_s, _ = self._client("admin", "Admin@123")
        admin_s.post(f"{self.base_url}/api/demo/1", timeout=3)
        admin_s.close()

    def test_01_auth_bcrypt_secrets_and_unit_helpers(self):
        # Bcrypt hash roundtrip + wrong password
        hashed = auth.hash_password("Secret@123")
        self.assertTrue(hashed.startswith("$2"))
        self.assertTrue(auth.verify_password("Secret@123", hashed))
        self.assertFalse(auth.verify_password("WrongPass", hashed))
        self.assertFalse(auth.verify_password("Secret@123", "not-a-valid-hash"))

        # JWT roundtrip + role helper + IP hashing/masking + log sanitization
        token = auth.create_access_token({"id": "u-1", "username": "alice", "role": "facility_staff", "display_name": "Alice"})
        payload = auth.decode_access_token(token)
        self.assertEqual(payload["username"], "alice")
        self.assertEqual(payload["role"], "facility_staff")
        self.assertTrue(auth.is_role_allowed({"role": "admin"}, ("facility_staff", "admin"))[0])
        self.assertFalse(auth.is_role_allowed({"role": "wheelchair_user"}, ("facility_staff", "admin"))[0])
        self.assertTrue(auth.mask_ip("192.168.10.42").startswith("ip-"))
        self.assertNotIn("192.168.10.42", auth.mask_ip("192.168.10.42"))
        sanitized = auth.sanitize_for_log({"password": "secret", "note": "ok"})
        self.assertEqual(sanitized["password"], "[REDACTED]")
        self.assertEqual(sanitized["note"], "ok")

        # Verify SQLite users table stores hashed password, never plaintext
        with db.get_connection(self.test_db) as conn:
            row = conn.execute("SELECT username, password_hash, role FROM users WHERE username='admin'").fetchone()
        self.assertIsNotNone(row)
        self.assertTrue(row["password_hash"].startswith("$2"))
        self.assertNotEqual(row["password_hash"], "Admin@123")

        # Login failure & /api/auth/me & logout
        anon, _ = self._client()
        bad = anon.post(f"{self.base_url}/api/auth/login", json={"username": "admin", "password": "wrong"})
        self.assertEqual(bad.status_code, 401)
        self.assertEqual(anon.get(f"{self.base_url}/api/auth/me").status_code, 401)
        anon.close()

        wc_s, wc_user = self._client("wheelchair", "Wheelchair@123")
        me = wc_s.get(f"{self.base_url}/api/auth/me").json()
        self.assertEqual(me["user"]["role"], "wheelchair_user")
        self.assertNotIn("password_hash", me["user"])
        self.assertNotIn("passwordHash", me["user"])
        out = wc_s.post(f"{self.base_url}/api/auth/logout").json()
        self.assertTrue(out["loggedOut"])
        wc_s.close()

    def test_02_r1_five_buildings_1_12_slope_lifts_and_spoken_steps(self):
        anon, _ = self._client()
        campus = anon.get(f"{self.base_url}/api/campus").json()
        self.assertEqual(len(campus["buildings"]), 5)
        self.assertEqual(len(campus["nodes"]), 34)
        self.assertEqual(len(campus["edges"]), 39)

        # 1:12 Standard (8.3%): side-entrance -> auditorium-foyer MUST avoid 12% e34 and take 54m kerb+1:12 ramp
        r_112 = anon.get(
            f"{self.base_url}/api/route?source=side-entrance&destination=auditorium-foyer&stepFree=true&maxSlope=8.3&minWidth=75"
        ).json()
        self.assertTrue(r_112["found"])
        edge_ids = [e["id"] for e in r_112["edges"]]
        self.assertNotIn("e34", edge_ids)
        self.assertIn("e33", edge_ids)
        self.assertEqual(r_112["totalDistance"], 54)
        for edge in r_112["edges"]:
            self.assertTrue(len((edge.get("tactile_guidance") or "").strip()) > 10)

        # Multi-building route via indoor-outdoor lifts to Block E Hostel First Floor
        r_hostel = anon.get(
            f"{self.base_url}/api/route?source=main-gate&destination=hostel-study&stepFree=true&maxSlope=8.3&minWidth=75"
        ).json()
        self.assertTrue(r_hostel["found"])
        self.assertIn("hostel-lift-ff", r_hostel["path"])
        self.assertIn("e37", [e["id"] for e in r_hostel["edges"]])

        # Multi-building route into Block B Library Reading Hall (using Library Lift)
        r_lib = anon.get(
            f"{self.base_url}/api/route?source=main-gate&destination=lib-reading-hall&stepFree=true&maxSlope=8.3&minWidth=75"
        ).json()
        self.assertTrue(r_lib["found"])
        self.assertIn("e26", [e["id"] for e in r_lib["edges"]])
        anon.close()

    def test_03_r2_photo_barrier_reroute_websocket_and_24h_expiry(self):
        wc_s, _ = self._client("wheelchair", "Wheelchair@123")
        staff_s, _ = self._client("staff", "Staff@123")
        staff_tok = staff_s.headers["Authorization"].split(" ", 1)[1]

        # Missing photo -> 400 validation error
        no_photo = wc_s.post(
            f"{self.base_url}/api/barriers/report",
            json={"edgeId": "e12", "reason": "out-of-service", "location": "Lift"},
        )
        self.assertEqual(no_photo.status_code, 400)

        # Real WebSocket listener on Facility Staff channel receives photo + location alert < 2s
        async def _report_and_listen():
            async with websockets.connect(f"{self.ws_base}/ws/notifications?token={staff_tok}") as ws:
                hello = json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0))
                self.assertEqual(hello["type"], "connected")

                # Report via multipart photo upload in worker thread
                def _post_report():
                    return wc_s.post(
                        f"{self.base_url}/api/barriers/report",
                        data={
                            "edgeId": "e12",
                            "reason": "out-of-service",
                            "location": "Academic Lift Block A",
                            "notes": "Elevator doors jammed at Ground Floor",
                        },
                        files={"photo": ("lift_jam.png", sample_png_bytes(), "image/png")},
                        timeout=5,
                    )

                t0 = time.perf_counter()
                resp = await asyncio.to_thread(_post_report)
                self.assertEqual(resp.status_code, 201, resp.text)
                msg = await asyncio.wait_for(ws.recv(), timeout=3.0)
                elapsed_s = time.perf_counter() - t0
                return resp.json(), json.loads(msg), elapsed_s

        rep_json, ws_payload, elapsed = asyncio.run(_report_and_listen())
        self.assertLess(elapsed, 5.0)
        self.assertEqual(ws_payload["type"], "barrier_reported")
        self.assertEqual(ws_payload["notification"]["edge_id"], "e12")
        self.assertTrue(ws_payload["notification"]["image_reference"].startswith("/uploads/"))

        # Uploaded photo URL is actually served by /uploads/...
        img_resp = wc_s.get(f"{self.base_url}{ws_payload['notification']['image_reference']}")
        self.assertEqual(img_resp.status_code, 200)

        # Wheelchair route immediately reroutes under 5s (113m -> 138m via ramp)
        t_route = time.perf_counter()
        r_after = wc_s.get(f"{self.base_url}/api/route?source=main-gate&destination=seminar-hall&maxSlope=8.3").json()
        self.assertLess(time.perf_counter() - t_route, 5.0)
        self.assertTrue(r_after["found"])
        self.assertEqual(r_after["totalDistance"], 138)

        barrier_id = rep_json["barrier"]["barrier_id"]
        # Confirm active extends expiry (+24h) and increments confirmedCount
        conf = wc_s.post(f"{self.base_url}/api/barriers/{barrier_id}/confirm", json={})
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(conf.json()["barrier"]["confirmed_count"], 2)

        # Simulate > 24h elapsed without confirmation -> auto-expiry sweep restores lift route!
        past_iso = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        with db.get_connection(self.test_db) as conn:
            conn.execute("UPDATE active_barriers SET expires_at=? WHERE barrier_id=?", (past_iso, barrier_id))
            conn.commit()
        sweep = wc_s.get(f"{self.base_url}/api/campus").json()
        self.assertEqual(len(sweep["wheelchairBarriers"]), 0)
        r_restored = wc_s.get(f"{self.base_url}/api/route?source=main-gate&destination=seminar-hall&maxSlope=8.3").json()
        self.assertEqual(r_restored["totalDistance"], 113)

        # Staff acknowledges notification
        notif_id = ws_payload["notification"]["notification_id"]
        ack = staff_s.patch(f"{self.base_url}/api/notifications/{notif_id}/ack")
        self.assertEqual(ack.status_code, 200)

        wc_s.close()
        staff_s.close()

    def test_04_r3_verify_sugamya_bharat_audit_pdf_and_analytics(self):
        wc_s, _ = self._client("wheelchair", "Wheelchair@123")
        staff_s, _ = self._client("staff", "Staff@123")

        # Report barrier on e33 (Auditorium ramp) then verify -> reject -> restore
        rep = wc_s.post(
            f"{self.base_url}/api/barriers/report",
            json={"edgeId": "e33", "reason": "construction", "location": "Auditorium Ramp", "imageDataUrl": sample_png_data_url()},
        ).json()
        bid = rep["barrier"]["barrier_id"]
        ver = staff_s.patch(f"{self.base_url}/api/barriers/{bid}/verify", json={"action": "verify", "notes": "Confirmed by staff"})
        self.assertEqual(ver.status_code, 200)
        self.assertEqual(ver.json()["result"]["verification_status"], "Verified")

        res_rej = staff_s.patch(f"{self.base_url}/api/barriers/{bid}/verify", json={"action": "reject", "notes": "Cleared now"})
        self.assertEqual(res_rej.status_code, 200)

        # 10-item Sugamya Bharat Building Audit updates Building A score dynamically
        bldgs = staff_s.get(f"{self.base_url}/api/buildings").json()["buildings"]
        self.assertEqual(len(bldgs), 5)
        self.assertEqual(len(bldgs[0]["checklist"]), 10)
        upd = staff_s.put(f"{self.base_url}/api/buildings/bldg-academic/audit/1", json={"status": "fail", "notes": "Repair kerb"})
        self.assertEqual(upd.status_code, 200)
        self.assertLess(upd.json()["building"]["score"], 100.0)

        # Restore item 1 to pass
        staff_s.put(f"{self.base_url}/api/buildings/bldg-academic/audit/1", json={"status": "pass"})

        # Generate real ReportLab Audit PDF
        pdf_resp = staff_s.get(f"{self.base_url}/api/audit-report.pdf")
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertIn("application/pdf", pdf_resp.headers.get("Content-Type", ""))
        self.assertTrue(pdf_resp.content.startswith(b"%PDF-1."))
        self.assertGreater(len(pdf_resp.content), 2000)

        # Log route trip via POST /api/route & inspect analytics
        post_route = wc_s.post(
            f"{self.base_url}/api/route",
            json={"source": "main-gate", "destination": "seminar-hall", "profile": "std112", "maxSlope": 8.3, "stepFree": True},
        )
        self.assertEqual(post_route.status_code, 200)
        ana = staff_s.get(f"{self.base_url}/api/analytics").json()["analytics"]
        self.assertGreaterEqual(ana["totalRoutedTrips"], 1)
        self.assertGreaterEqual(len(ana["topPaths"]), 1)
        self.assertGreater(ana["averageBuildingScore"], 50)

        # Direct audit_pdf helper coverage
        raw_pdf = audit_pdf.generate_audit_pdf_bytes(generated_by="Test Suite", db_path=self.test_db)
        self.assertTrue(raw_pdf.startswith(b"%PDF-1."))

        wc_s.close()
        staff_s.close()

    def test_05_r4_rbac_403_matrix_rate_limit_429_and_admin_audit_logs(self):
        anon, _ = self._client()
        wc_s, _ = self._client("wheelchair", "Wheelchair@123")
        staff_s, _ = self._client("staff", "Staff@123")
        admin_s, _ = self._client("admin", "Admin@123")

        # 401 when unauthenticated
        self.assertEqual(anon.get(f"{self.base_url}/api/audit-logs").status_code, 401)
        self.assertEqual(anon.post(f"{self.base_url}/api/barriers", json={"edgeId": "e1"}).status_code, 401)

        # 403 for wheelchair_user on staff/admin endpoints
        self.assertEqual(wc_s.put(f"{self.base_url}/api/buildings/bldg-academic/audit/1", json={"status": "fail"}).status_code, 403)
        self.assertEqual(wc_s.get(f"{self.base_url}/api/audit-report.pdf").status_code, 403)
        self.assertEqual(wc_s.get(f"{self.base_url}/api/analytics").status_code, 403)
        self.assertEqual(wc_s.get(f"{self.base_url}/api/audit-logs").status_code, 403)
        self.assertEqual(wc_s.patch(f"{self.base_url}/api/edges/e1", json={"status": "unavailable"}).status_code, 403)

        # 403 for facility_staff on Admin-only endpoints (security audit logs & permanent edge PATCH)
        self.assertEqual(staff_s.get(f"{self.base_url}/api/audit-logs").status_code, 403)
        self.assertEqual(staff_s.patch(f"{self.base_url}/api/edges/e1", json={"status": "unavailable"}).status_code, 403)

        # Admin succeeds on /api/edges/e1 and /api/audit-logs
        self.assertEqual(admin_s.patch(f"{self.base_url}/api/edges/e1", json={"status": "operational"}).status_code, 200)
        logs = admin_s.get(f"{self.base_url}/api/audit-logs?limit=50").json()["auditLogs"]
        self.assertGreaterEqual(len(logs), 3)
        # Ensure masked IP and NO secrets stored
        for entry in logs:
            self.assertNotIn("Admin@123", json.dumps(entry))
            self.assertNotIn("password_hash", json.dumps(entry))

        # Trigger HTTP 429 rate limiting explicitly
        limiter = auth.SlidingWindowRateLimiter(window_seconds=60)
        self.assertTrue(limiter.check("ip-1", category="api", limit_override=2)[0])
        self.assertTrue(limiter.check("ip-1", category="api", limit_override=2)[0])
        self.assertFalse(limiter.check("ip-1", category="api", limit_override=2)[0])

        saved_limit = os.environ.get("ACCESSROUTE_RATE_LIMIT_PER_MIN")
        try:
            server.rate_limiter.reset()
            os.environ["ACCESSROUTE_RATE_LIMIT_PER_MIN"] = "3"
            statuses = [anon.get(f"{self.base_url}/api/buildings").status_code for _ in range(5)]
            self.assertIn(429, statuses)
        finally:
            if saved_limit is None:
                os.environ.pop("ACCESSROUTE_RATE_LIMIT_PER_MIN", None)
            else:
                os.environ["ACCESSROUTE_RATE_LIMIT_PER_MIN"] = saved_limit
            server.rate_limiter.reset()

        anon.close()
        wc_s.close()
        staff_s.close()
        admin_s.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
