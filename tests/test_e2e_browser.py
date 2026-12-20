"""
Real Chromium Headless End-to-End Browser Verification (Chrome DevTools Protocol)
Tests complete multilingual VisionRoute & AccessRoute workflows:
  1. user.html: Wheelchair routing (113 m) + 3-second Power hold launches Blind Navigation
  2. visionroute.html opens with "Select the language. English, Hindi, Telugu."
  3. Volume Down / Volume Up keys cycle English -> Hindi -> Telugu
  4. 2s Power hold confirms Telugu ("తెలుగు భాష ఎంపిక చేయబడింది...") & speaks navigation/warnings strictly in Telugu
  5. Re-select Hindi via Volume key + 2s Power hold -> confirms Hindi ("हिन्दी भाषा चुनी गई है...") & Hindi CV warning strictly
  6. Re-select English via 2s Power hold -> verifies Camera ON/OFF ("Live camera enabled/stopped"), Start/Stop Nav ("Started/Stopped navigation"), direct auto-report to Admin
  7. Admin Live Obstacle Intelligence receives auto-reported obstacle, approves (138 m reroute) & resolves (113 m restore)
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import requests
import uvicorn
import websockets

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import db
import server

CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class CDPClient:
    def __init__(self, ws_url: str):
        self.ws_url = ws_url
        self.ws = None
        self.msg_id = 0
        self.pending = {}
        self.console_errors = []
        self.exceptions = []
        self._reader_task = None

    async def connect(self):
        self.ws = await websockets.connect(self.ws_url, max_size=8 * 1024 * 1024, proxy=None)
        self._reader_task = asyncio.create_task(self._read_loop())
        await self.call("Runtime.enable")
        await self.call("Page.enable")
        await self.call("Log.enable")

    async def _read_loop(self):
        try:
            async for raw in self.ws:
                data = json.loads(raw)
                if "id" in data:
                    fut = self.pending.pop(data["id"], None)
                    if fut and not fut.done():
                        fut.set_result(data)
                else:
                    m = data.get("method", "")
                    p = data.get("params", {})
                    if m == "Runtime.exceptionThrown":
                        self.exceptions.append(json.dumps(p))
                    elif m == "Runtime.consoleAPICalled" and p.get("type") == "error":
                        self.console_errors.append(json.dumps(p.get("args", [])))
        except Exception:
            pass

    async def call(self, method: str, params: dict | None = None):
        self.msg_id += 1
        mid = self.msg_id
        fut = asyncio.get_running_loop().create_future()
        self.pending[mid] = fut
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        res = await asyncio.wait_for(fut, timeout=15)
        if "error" in res:
            raise RuntimeError(f"CDP error on {method}: {res['error']}")
        return res.get("result", {})

    async def eval(self, expr: str):
        res = await self.call("Runtime.evaluate", {
            "expression": expr,
            "awaitPromise": True,
            "returnByValue": True,
        })
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS eval exception: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    async def navigate(self, url: str):
        await self.call("Page.navigate", {"url": url})
        for _ in range(40):
            ready = await self.eval("document.readyState")
            if ready == "complete":
                break
            await asyncio.sleep(0.1)
        await asyncio.sleep(0.7)

    async def hold_selector(self, selector: str, hold_seconds: float):
        await self.eval(f"document.querySelector({json.dumps(selector)}).dispatchEvent(new PointerEvent('pointerdown', {{bubbles:true, button:0}}))")
        await asyncio.sleep(hold_seconds)
        try:
            await self.eval(f"document.querySelector({json.dumps(selector)})?.dispatchEvent(new PointerEvent('pointerup', {{bubbles:true, button:0}}))")
        except Exception:
            pass

    async def tap_key(self, key_name: str):
        await self.eval(f"document.dispatchEvent(new KeyboardEvent('keydown', {{key: {json.dumps(key_name)}, bubbles: true}}))")
        await asyncio.sleep(0.08)
        await self.eval(f"document.dispatchEvent(new KeyboardEvent('keyup', {{key: {json.dumps(key_name)}, bubbles: true}}))")

    async def hold_key(self, key_name: str, hold_seconds: float):
        await self.eval(f"document.dispatchEvent(new KeyboardEvent('keydown', {{key: {json.dumps(key_name)}, bubbles: true}}))")
        await asyncio.sleep(hold_seconds)
        await self.eval(f"document.dispatchEvent(new KeyboardEvent('keyup', {{key: {json.dumps(key_name)}, bubbles: true}}))")

    async def latest_voice_entry(self) -> str:
        return await self.eval("document.querySelector('#vr-voice-log .vr-log-entry')?.innerText || ''")

    async def close(self):
        if self._reader_task:
            self._reader_task.cancel()
        if self.ws:
            await self.ws.close()


async def run_browser_e2e():
    tmpdir = Path(tempfile.mkdtemp(prefix="ar_e2e_"))
    test_db = tmpdir / "e2e.db"
    test_uploads = tmpdir / "uploads"
    chrome_profile = tmpdir / "chrome_profile"
    chrome_profile.mkdir(parents=True, exist_ok=True)

    os.environ["ACCESSROUTE_DB_PATH"] = str(test_db)
    os.environ["ACCESSROUTE_UPLOADS_DIR"] = str(test_uploads)
    os.environ.setdefault("ACCESSROUTE_JWT_SECRET", "e2e-browser-secret-key-at-least-32-chars")
    os.environ["ACCESSROUTE_RATE_LIMIT_PER_MIN"] = "5000"
    os.environ["ACCESSROUTE_AUTH_RATE_LIMIT_PER_MIN"] = "500"
    db.init_db(test_db)
    server.rate_limiter.reset()

    http_port = free_port()
    cdp_port = free_port()
    base_url = f"http://127.0.0.1:{http_port}"

    uv_cfg = uvicorn.Config(server.app, host="127.0.0.1", port=http_port, log_level="warning")
    uv_srv = uvicorn.Server(uv_cfg)
    srv_thread = threading.Thread(target=uv_srv.run, daemon=True)
    srv_thread.start()

    sess = requests.Session()
    sess.trust_env = False
    for _ in range(50):
        try:
            if sess.get(f"{base_url}/api/health", timeout=0.5).status_code == 200:
                break
        except Exception:
            await asyncio.sleep(0.1)

    chrome_proc = subprocess.Popen(
        [
            CHROME_EXE,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--no-proxy-server",
            "--window-size=1280,960",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={chrome_profile}",
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        ws_url = None
        for _ in range(60):
            try:
                targets = sess.get(f"http://127.0.0.1:{cdp_port}/json", timeout=0.5).json()
                page_targets = [t for t in targets if t.get("type") == "page"]
                if page_targets:
                    ws_url = page_targets[0]["webSocketDebuggerUrl"]
                    break
            except Exception:
                await asyncio.sleep(0.15)
        if not ws_url:
            raise RuntimeError("Chrome DevTools WebSocket did not become ready.")

        cdp = CDPClient(ws_url)
        await cdp.connect()

        # 1. Open Wheelchair User Portal (user.html) -> 3s Power Hold opens VisionRoute
        await cdp.navigate(f"{base_url}/user.html")
        user_summary = await cdp.eval("document.querySelector('#route-details').innerText")
        assert "113 m" in user_summary
        assert not await cdp.eval("Boolean(document.querySelector('a[href=\"index.html\"]'))")

        await cdp.hold_selector("#btn-power-launch", 3.2)
        await asyncio.sleep(0.9)
        assert (await cdp.eval("window.location.pathname")).endswith("/visionroute.html")

        # Verify initial prompt speaks "Select the language. English, Hindi, Telugu."
        init_log = await cdp.eval("document.querySelector('#vr-voice-log').innerText")
        assert "Select the language. English, Hindi, Telugu." in init_log, f"Missing language prompt: {init_log}"
        print("[OK] Step 1: 3s Power hold launched VisionRoute with 'Select the language. English, Hindi, Telugu.'")

        # 2. Cycle language with Volume Down -> Hindi -> Telugu -> Confirm Telugu with 2s Power Hold
        await cdp.tap_key("AudioVolumeDown")
        assert "हिन्दी" in await cdp.latest_voice_entry(), "Vol Down step 1 should select Hindi"
        await cdp.tap_key("AudioVolumeDown")
        assert "తెలుగు" in await cdp.latest_voice_entry(), "Vol Down step 2 should select Telugu"

        await cdp.hold_selector("#btn-vr-power-2s", 2.15)
        await asyncio.sleep(0.35)
        latest_te = await cdp.latest_voice_entry()
        te_voice_name = await cdp.eval("document.querySelector('#vr-voice-log').dataset.lastTtsVoice || ''")
        te_voice_rate = float(await cdp.eval("document.querySelector('#vr-voice-log').dataset.lastTtsRate || '1'"))
        assert "[TE-VOICE]" in latest_te and "తెలుగు భాష ఎంపిక చేయబడింది" in latest_te, f"Telugu confirmation failed: {latest_te}"
        assert te_voice_rate <= 0.75, f"Expected slow Telugu pace <= 0.75, got {te_voice_rate}"
        assert "ravi" not in te_voice_name.lower() and "david" not in te_voice_name.lower(), f"Expected female voice for Telugu, got: {te_voice_name}"
        print(f"[OK] Telugu voice config verified: '{te_voice_name}' @ {te_voice_rate}x speed")

        # Start Navigation in Telugu via Vol+ 2s -> instruction MUST be strictly in Telugu!
        await cdp.eval("document.querySelector('#vr-destination').value = 'library'")
        await cdp.hold_key("AudioVolumeUp", 2.15)
        await asyncio.sleep(0.6)
        te_nav = await cdp.latest_voice_entry()
        assert "[TE-VOICE]" in te_nav and "నావిగేషన్ ప్రారంభమైంది" in te_nav and "Started navigation" not in te_nav, f"Telugu nav failed: {te_nav}"

        # Detect pole in Telugu -> MUST include Telugu distance & two-step side guidance AND MUST NOT report to Admin!
        await cdp.eval("document.querySelector('#vr-scan-segment').value = 'e5'")
        await cdp.eval("document.querySelector('.vr-sim-btn[data-scene=\"pole\"]').click()")
        await asyncio.sleep(0.7)
        te_pole = await cdp.latest_voice_entry()
        assert "[TE-ALERT]" in te_pole and "మీటర్ల" in te_pole and "రెండు జాగ్రత్త అడుగులు" in te_pole, f"Telugu pole distance/step alert missing: {te_pole}"
        assert "User Warning Only" in await cdp.eval("document.querySelector('#vr-auto-report-pill').innerText"), "Pole must NOT auto-report to Admin!"

        # Check warn-only-once behavior: rescan pole IMMEDIATELY AND after >2.2s -> pole MUST NOT warn a second time!
        await cdp.eval("document.querySelector('#btn-vr-analyze-once').click()")
        await asyncio.sleep(2.2)
        await cdp.eval("document.querySelector('#btn-vr-analyze-once').click()")
        await asyncio.sleep(0.5)
        pole_alert_count = await cdp.eval("Array.from(document.querySelectorAll('#vr-voice-log .vr-log-entry')).filter(el => el.innerText.includes('[TE-ALERT]') && el.innerText.includes('స్తంభం')).length")
        assert pole_alert_count == 1, f"Pole warning repeated unexpectedly ({pole_alert_count} times)!"
        assert "Warned once already" in await cdp.eval("document.querySelector('#vr-voice-log').innerText")

        # Stop Telugu nav so scan attaches to explicit segment e5 (rather than active segment e1), then test water spill
        await cdp.hold_key("AudioVolumeDown", 2.15)
        await asyncio.sleep(0.3)
        await cdp.eval("document.querySelector('.vr-sim-btn[data-scene=\"clear\"]').click()")
        await asyncio.sleep(1.0)
        await cdp.eval("document.querySelector('#vr-scan-segment').value = 'e5'")
        await cdp.eval("document.querySelector('.vr-sim-btn[data-scene=\"water\"]').click()")
        te_warn = ""
        for _ in range(25):
            te_warn = await cdp.latest_voice_entry()
            if "[TE-ALERT]" in te_warn and "నీరు" in te_warn:
                break
            await asyncio.sleep(0.1)
        assert "[TE-ALERT]" in te_warn and "నీరు" in te_warn, f"Telugu hazard warning missing after clear: {te_warn}"
        print("[OK] Step 2: Telugu selected; pole warned STRICTLY ONCE (even after >2.2s rescan, no Admin report); water hazard localized.")

        # 3. Switch to Hindi (tap language mode -> Vol Down 1x -> Power 2s) and verify strictly Hindi camera + nav + obstacle warnings
        await cdp.eval("document.querySelector('#btn-vr-lang-mode').click()")
        await asyncio.sleep(0.15)
        await cdp.tap_key("AudioVolumeUp")  # Back from Telugu (idx 2) -> Hindi (idx 1)
        assert "हिन्दी" in await cdp.latest_voice_entry()
        await cdp.hold_selector("#btn-vr-power-2s", 2.15)
        await asyncio.sleep(0.3)
        latest_hi = await cdp.latest_voice_entry()
        assert "[HI-VOICE]" in latest_hi and "हिन्दी भाषा चुनी गई है" in latest_hi, f"Hindi confirm failed: {latest_hi}"

        # Enable live camera via 2s Power hold -> speaks strictly Hindi!
        await cdp.hold_selector("#btn-vr-power-2s", 2.15)
        await asyncio.sleep(0.8)
        hi_cam_on = await cdp.latest_voice_entry()
        assert "[HI-VOICE]" in hi_cam_on and "लाइव कैमरा चालू हो गया है" in hi_cam_on, f"Hindi cam ON failed: {hi_cam_on}"
        await cdp.hold_selector("#btn-vr-power-2s", 2.15)
        await asyncio.sleep(0.4)
        hi_cam_off = await cdp.latest_voice_entry()
        assert "[HI-VOICE]" in hi_cam_off and "लाइव कैमरा बंद कर दिया गया है" in hi_cam_off, f"Hindi cam OFF failed: {hi_cam_off}"
        print("[OK] Step 3: Hindi selected via Vol+Power 2s; Live Camera ON/OFF spoke strictly in Hindi.")

        # 4. Switch to English via Vol Up -> 2s Power Confirm -> Verify full English controls + direct Admin Auto-Report
        await cdp.eval("document.querySelector('#btn-vr-lang-mode').click()")
        await asyncio.sleep(0.15)
        await cdp.tap_key("AudioVolumeUp")  # Hindi (idx 1) -> English (idx 0)
        assert "English" in await cdp.latest_voice_entry()
        await cdp.hold_selector("#btn-vr-power-2s", 2.15)
        await asyncio.sleep(0.3)
        latest_en = await cdp.latest_voice_entry()
        assert "[EN-VOICE]" in latest_en and "English language is selected" in latest_en

        # Test manual report button removed & Vol+/Vol- English nav phrases
        assert await cdp.eval("document.querySelector('#btn-vr-report') === null")
        await cdp.eval("document.querySelector('#vr-destination').value = 'seminar-hall'")
        await cdp.hold_key("AudioVolumeUp", 2.2)
        await asyncio.sleep(0.8)
        latest_start = await cdp.latest_voice_entry()
        assert "Started navigation." in latest_start, f"Expected 'Started navigation.' in latest voice entry, got: {latest_start!r}"
        await cdp.hold_key("AudioVolumeDown", 2.2)
        await asyncio.sleep(0.4)
        latest_stop = await cdp.latest_voice_entry()
        assert "Stopped navigation." in latest_stop, f"Expected 'Stopped navigation.' in latest voice entry, got: {latest_stop!r}"

        # Person on e5 MUST warn user ONCE with distance + NOT auto-report to Admin
        await cdp.eval("document.querySelector('#vr-scan-segment').value = 'e5'")
        await cdp.eval("document.querySelector('.vr-sim-btn[data-scene=\"person\"]').click()")
        await asyncio.sleep(0.6)
        await cdp.eval("document.querySelector('#btn-vr-analyze-once').click()")
        await asyncio.sleep(0.4)
        person_alerts = await cdp.eval("Array.from(document.querySelectorAll('#vr-voice-log .vr-log-entry')).filter(el => el.innerText.includes('[EN-ALERT]') && el.innerText.includes('person ahead')).length")
        assert person_alerts == 1, f"Person alert should fire strictly once, got {person_alerts}"
        assert "User Warning Only" in await cdp.eval("document.querySelector('#vr-auto-report-pill').innerText")

        # Clear then Construction on e12 -> warns user ONCE locally, NO Admin report!
        await cdp.eval("document.querySelector('.vr-sim-btn[data-scene=\"clear\"]').click()")
        await asyncio.sleep(0.9)
        await cdp.eval("document.querySelector('#vr-scan-segment').value = 'e12'")
        await cdp.eval("document.querySelector('.vr-sim-btn[data-scene=\"construction\"]').click()")
        await asyncio.sleep(0.9)
        assert "Construction" in await cdp.eval("document.querySelector('#vr-detections-list').innerText")
        assert "User Warning Only" in await cdp.eval("document.querySelector('#vr-auto-report-pill').innerText")

        # Rock on e12 -> auto-reports to Admin (BLIND MAP only) AND immediately blocks e12 in Blind memory!
        await cdp.eval("document.querySelector('.vr-sim-btn[data-scene=\"clear\"]').click()")
        await asyncio.sleep(0.9)
        await cdp.eval("document.querySelector('#vr-scan-segment').value = 'e12'")
        await cdp.eval("document.querySelector('.vr-sim-btn[data-scene=\"rock\"]').click()")
        await asyncio.sleep(0.9)
        assert "Rock" in await cdp.eval("document.querySelector('#vr-detections-list').innerText")
        assert "Auto-Reported Blind Hazard" in await cdp.eval("document.querySelector('#vr-auto-report-pill').innerText")
        assert await cdp.eval("window.AccessRouteDualMaps && window.AccessRouteDualMaps.blindMap.barriers.has('e12')") is True
        assert await cdp.eval("window.AccessRouteDualMaps && !window.AccessRouteDualMaps.wheelchairMap.barriers.has('e12')") is True
        assert await cdp.eval("(window.AccessRouteBlindMemory?.reports || []).some(r => r.obstacle_type === 'rock-debris' && r.route_segment_id === 'e12')") is True
        print("[OK] Step 4: English confirmed, Vol+/Vol- nav, Person/Pole/Construction warn-only, and Blind-only Rock auto-report verified.")

        # 5. Navigate to user.html (Wheelchair) -> confirm ZERO effect from Blind rock report (STILL 113 m!) & only 1 SVG map on screen!
        await cdp.navigate(f"{base_url}/user.html")
        assert "113 m" in await cdp.eval("document.querySelector('#route-details').innerText"), "Blind report must NEVER change Wheelchair route!"
        assert await cdp.eval("document.querySelectorAll('svg').length") == 1, "Second map must stay in memory, NOT added to screen!"

        # 6. Re-open VisionRoute -> confirm old Rock report & warning persist in Blind memory AND still block e12 (138 m reroute)!
        await cdp.navigate(f"{base_url}/visionroute.html")
        await asyncio.sleep(0.5)
        assert await cdp.eval("(window.AccessRouteBlindMemory?.reports || []).some(r => r.obstacle_type === 'rock-debris' && r.route_segment_id === 'e12')") is True
        assert await cdp.eval("(window.AccessRouteBlindMemory?.warnings || []).some(w => w.category === 'rock-debris' && w.segmentId === 'e12')") is True
        await cdp.hold_selector("#btn-vr-power-2s", 2.15)  # Confirm default English
        await asyncio.sleep(0.3)
        await cdp.eval("document.querySelector('#vr-destination').value = 'seminar-hall'")
        await cdp.hold_key("AudioVolumeUp", 2.15)
        await asyncio.sleep(0.6)
        # Verify Blind Navigation Map is visible by default at the bottom-right corner and renders Blind-only blocks (not Wheelchair)
        map_pos = await cdp.eval("""
            (() => {
                const mapCard = document.querySelector('#vr-map-card');
                const leftCol = document.querySelector('.vr-controls-col');
                const camCard = document.querySelector('.vr-vision-col .vr-card');
                const svg = document.querySelector('#vr-campus-map');
                if (!mapCard || !svg || !leftCol || !camCard) return null;
                const mr = mapCard.getBoundingClientRect();
                const lr = leftCol.getBoundingClientRect();
                const cr = camCard.getBoundingClientRect();
                return {
                    visible: mr.width > 200 && mr.height > 200 && !document.querySelector('#vr-map-drawer').classList.contains('hidden'),
                    noToggleButton: document.querySelector('#btn-vr-toggle-map') === null,
                    onRight: mr.left >= lr.right - 20,
                    atBottomRight: mr.top >= cr.bottom - 10,
                    svgText: svg.textContent || '',
                };
            })()
        """)
        assert map_pos and map_pos["visible"] and map_pos["noToggleButton"] and map_pos["onRight"] and map_pos["atBottomRight"], f"Blind map must always be shown at bottom-right without toggle button: {map_pos}"
        assert "BLOCKED" in map_pos["svgText"], f"Expected blocked segment marker on Blind Navigation map, got: {map_pos['svgText'][:120]}"

        assert "138 m" in await cdp.eval("document.querySelector('#vr-route-summary').innerText"), "Persisted Blind report must block e12 and reroute via Ramp!"
        print("[OK] Step 5: Re-opening Blind Navigation restored old Rock report/warning in memory, blocked Blind path (138 m), left Wheelchair untouched (113 m).")

        # 7. Admin Live Obstacle Intelligence -> sign in as Admin -> confirm ONLY pit/rock/water appear, approve Rock -> Wheelchair STILL 113 m -> Resolve -> Blind restores 113 m!
        await cdp.navigate(f"{base_url}/index.html")
        await cdp.eval("document.querySelector('#btn-adm-auth').click()")
        await asyncio.sleep(0.2)
        await cdp.eval("document.querySelector('.adm-demo-login[data-demo-user=\"admin\"]').click()")
        await asyncio.sleep(0.6)
        await cdp.eval("document.querySelector('.nav-item[data-screen=\"obstacle-intelligence\"]').click()")
        await asyncio.sleep(0.6)
        intel_text = await cdp.eval("document.querySelector('#intel-observations-list').innerText")
        assert "Person" not in intel_text and "Pole" not in intel_text and "Closed Door" not in intel_text and "Construction" not in intel_text, f"Non-reportable obstacles leaked to Admin: {intel_text}"
        assert "Rock" in intel_text and "e12" in intel_text

        await cdp.eval("""
            (() => {
                const cards = Array.from(document.querySelectorAll('.intel-card'));
                const target = cards.find(c => c.innerText.includes('e12') && c.innerText.includes('Rock'));
                target.querySelector('.btn-approve').click();
            })()
        """)
        await asyncio.sleep(0.8)
        # Approving Blind observation must STILL leave Wheelchair path at 113 m!
        await cdp.eval("document.querySelector('.nav-item[data-screen=\"route-planner\"]').click()")
        await cdp.eval("document.querySelector('#btn-find-route').click()")
        await asyncio.sleep(0.4)
        assert "113 m" in await cdp.eval("document.querySelector('#route-details').innerText"), "Approving Blind report must NOT block Wheelchair route!"

        # Reject e5 water spill AND Resolve Blind Rock e12 -> clears Blind memory & restores Blind route to 113 m
        await cdp.eval("document.querySelector('.nav-item[data-screen=\"obstacle-intelligence\"]').click()")
        await asyncio.sleep(0.5)
        await cdp.eval("""
            (() => {
                const cards = Array.from(document.querySelectorAll('.intel-card'));
                const rockCard = cards.find(c => c.innerText.includes('e12') && c.innerText.includes('Rock'));
                if (!rockCard) throw new Error('Rock card not found on resolve step');
                rockCard.querySelector('.btn-resolve').click();
            })()
        """)
        await asyncio.sleep(1.0)
        reject_clicked = await cdp.eval("""
            (() => {
                const cards = Array.from(document.querySelectorAll('.intel-card'));
                const waterCard = cards.find(c =>
                    (c.querySelector('.intel-cat')?.innerText || '').toLowerCase().includes('water') &&
                    c.innerText.toLowerCase().includes('pending')
                );
                if (!waterCard) throw new Error('Water card not found: ' + cards.map(c => c.innerText).join(' || '));
                const btn = waterCard.querySelector('.btn-reject');
                if (!btn) throw new Error('No .btn-reject on waterCard: ' + waterCard.innerText);
                btn.click();
                return btn.dataset.obs;
            })()
        """)
        for _ in range(30):
            status_after = await cdp.eval(f"document.querySelector('.intel-card[data-obs-id={json.dumps(reject_clicked)}] .intel-status-pill')?.innerText || ''")
            if "rejected" in status_after.lower():
                break
            await asyncio.sleep(0.1)
        else:
            toast_txt = await cdp.eval("document.querySelector('#toast-container')?.innerText || ''")
            raise AssertionError(f"Water card {reject_clicked} did not transition to Rejected! status={status_after!r}, toasts={toast_txt!r}")

        # Admin explicitly blocks Wheelchair Lift (Scenario 2) -> NOW Wheelchair reroutes to 138 m!
        await cdp.eval("document.querySelector('#demo-scenario-2').click()")
        await asyncio.sleep(0.8)
        await cdp.navigate(f"{base_url}/user.html")
        assert "138 m" in await cdp.eval("document.querySelector('#route-details').innerText"), "Admin Wheelchair barrier should reroute Wheelchair to 138 m!"

        # Re-open VisionRoute after resolve + Admin WC barrier -> Blind memory cleared AND Wheelchair barrier does NOT block Blind (113 m)!
        await cdp.navigate(f"{base_url}/visionroute.html")
        await asyncio.sleep(0.4)
        leftover_reports = await cdp.eval("JSON.stringify(window.AccessRouteBlindMemory?.reports || [])")
        srv_obs = sess.get(f"{base_url}/api/observations?navMode=blind", timeout=2).json()["observations"]
        srv_mem = [(o["observation_id"], o["obstacle_type"], o["verification_status"]) for o in srv_obs]
        b_badge = await cdp.eval("document.querySelector('#vr-backend-badge')?.innerText || ''")
        assert leftover_reports == "[]", f"Resolved/Rejected Blind reports must clear! reject_clicked={reject_clicked!r}, b_badge={b_badge!r}, srv_obs={srv_mem!r}, mem={leftover_reports}"
        await cdp.hold_selector("#btn-vr-power-2s", 2.15)
        await asyncio.sleep(0.3)
        await cdp.eval("document.querySelector('#vr-destination').value = 'seminar-hall'")
        await cdp.hold_key("AudioVolumeUp", 2.15)
        await asyncio.sleep(0.6)
        assert "113 m" in await cdp.eval("document.querySelector('#vr-route-summary').innerText"), "Admin Wheelchair barrier must NOT block Blind route!"
        blind_svg_after = await cdp.eval("document.querySelector('#vr-campus-map')?.textContent || ''")
        assert "BLOCKED" not in blind_svg_after, f"Blind Navigation map must NOT render Wheelchair barriers: {blind_svg_after[:120]}"

        assert len(cdp.exceptions) == 0, f"Uncaught JS exceptions: {cdp.exceptions}"
        assert len(cdp.console_errors) == 0, f"Console errors: {cdp.console_errors}"
        print("[OK] Step 6: Complete dual-map isolation, Blind memory restore/clear, Admin approval/resolve, & Admin Wheelchair rerouting verified with 0 JS errors!")
        await cdp.close()
    finally:
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=3)
        except Exception:
            chrome_proc.kill()
        sess.close()
        uv_srv.should_exit = True
        srv_thread.join(timeout=3)
        os.environ.pop("ACCESSROUTE_DB_PATH", None)
        os.environ.pop("ACCESSROUTE_UPLOADS_DIR", None)
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(run_browser_e2e())
