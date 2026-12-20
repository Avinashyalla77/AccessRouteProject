"""
Phase-2 Comprehensive Browser E2E, Mobile 360px Layout & Accessibility Check (R1 - R5)
Uses real headless Chromium over Chrome DevTools Protocol (CDP) against live Starlette server.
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
import time
from pathlib import Path

import requests
import uvicorn
import websockets

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("ACCESSROUTE_JWT_SECRET", "phase2-e2e-jwt-secret-key-at-least-32-chars")

import db  # noqa: E402
import server  # noqa: E402


CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]
CHROME_EXE = next((p for p in CHROME_CANDIDATES if Path(p).exists()), None)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class CDPClient:
    def __init__(self, ws_url: str):
        self.ws_url = ws_url
        self.ws = None
        self.msg_id = 0
        self.pending: dict[int, asyncio.Future] = {}
        self.exceptions: list[str] = []
        self.console_errors: list[str] = []
        self._reader_task = None

    async def connect(self):
        self.ws = await websockets.connect(self.ws_url, max_size=8 * 1024 * 1024, proxy=None)
        self._reader_task = asyncio.create_task(self._read_loop())
        await self.call("Runtime.enable")
        await self.call("Page.enable")
        await self.call("Log.enable")
        await self.call("Emulation.enable") if False else None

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
            if await self.eval("document.readyState") == "complete":
                break
            await asyncio.sleep(0.1)
        await asyncio.sleep(0.6)

    async def set_viewport(self, width: int, height: int, mobile: bool = False):
        await self.call("Emulation.setDeviceMetricsOverride", {
            "width": width,
            "height": height,
            "deviceScaleFactor": 2 if mobile else 1,
            "mobile": mobile,
        })
        await asyncio.sleep(0.25)

    async def close(self):
        if self._reader_task:
            self._reader_task.cancel()
        if self.ws:
            await self.ws.close()


ACCESSIBILITY_AUDIT_JS = """
(() => {
    const issues = [];
    if (!document.documentElement.lang) issues.push('Missing <html lang>');
    if (!document.title || !document.title.trim()) issues.push('Missing document title');
    if (document.querySelectorAll('h1').length < 1) issues.push('Missing <h1> landmark');
    const btns = Array.from(document.querySelectorAll('button, a[href]'));
    for (const el of btns) {
        if (el.offsetParent === null) continue;
        const name = (el.getAttribute('aria-label') || el.innerText || el.title || '').trim();
        if (!name) issues.push('Unnamed visible button/link: ' + el.outerHTML.slice(0, 80));
    }
    const inputs = Array.from(document.querySelectorAll('input, select, textarea'));
    for (const inp of inputs) {
        if (inp.type === 'hidden' || inp.offsetParent === null) continue;
        const hasFor = inp.id && document.querySelector('label[for="' + inp.id + '"]');
        const hasWrapLabel = inp.closest('label');
        const hasAria = inp.getAttribute('aria-label') || inp.getAttribute('aria-labelledby');
        if (!hasFor && !hasWrapLabel && !hasAria) {
            issues.push('Control missing accessible label: ' + inp.outerHTML.slice(0, 80));
        }
    }
    const imgs = Array.from(document.querySelectorAll('img'));
    for (const img of imgs) {
        if (!img.hasAttribute('alt')) issues.push('<img> missing alt attribute');
    }
    const score = Math.max(0, 100 - issues.length * 10);
    return { score, issues };
})()
"""


async def run_phase2_e2e():
    if not CHROME_EXE:
        raise RuntimeError("Chrome/Edge executable not found for headless CDP test")

    tmpdir = Path(tempfile.mkdtemp(prefix="ar_p2_e2e_"))
    test_db = tmpdir / "p2_e2e.db"
    test_uploads = tmpdir / "uploads"
    chrome_profile = tmpdir / "chrome_profile"
    chrome_profile.mkdir(parents=True, exist_ok=True)

    os.environ["ACCESSROUTE_DB_PATH"] = str(test_db)
    os.environ["ACCESSROUTE_UPLOADS_DIR"] = str(test_uploads)
    prev_rate_env = os.environ.get("ACCESSROUTE_RATE_LIMIT_PER_MIN")
    prev_auth_env = os.environ.get("ACCESSROUTE_AUTH_RATE_LIMIT_PER_MIN")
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
            "--window-size=1280,900",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={chrome_profile}",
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
                pages = [t for t in targets if t.get("type") == "page"]
                if pages:
                    ws_url = pages[0]["webSocketDebuggerUrl"]
                    break
            except Exception:
                await asyncio.sleep(0.15)
        assert ws_url, "CDP target did not initialize"

        cdp = CDPClient(ws_url)
        await cdp.connect()

        # 1. First-run 5-step onboarding on user.html & replay
        await cdp.navigate(f"{base_url}/user.html")
        ob_visible = await cdp.eval("!document.querySelector('#onboarding-overlay').classList.contains('hidden')")
        assert ob_visible, "First-run onboarding should open automatically"
        dots = await cdp.eval("document.querySelectorAll('#ob-dots .ob-dot').length")
        assert 1 <= dots <= 5, f"Onboarding must have <= 5 steps, found {dots}"
        for _ in range(dots):
            await cdp.eval("document.querySelector('#btn-ob-next').click()")
            await asyncio.sleep(0.1)
        ob_closed = await cdp.eval("document.querySelector('#onboarding-overlay').classList.contains('hidden')")
        assert ob_closed, "Onboarding should close after final step"

        # Replay onboarding button works
        await cdp.eval("document.querySelector('#btn-replay-tutorial').click()")
        await asyncio.sleep(0.15)
        assert await cdp.eval("!document.querySelector('#onboarding-overlay').classList.contains('hidden')")
        await cdp.eval("document.querySelector('#btn-ob-skip').click()")
        await asyncio.sleep(0.1)
        print("[OK] 1. First-run 5-step onboarding & replay verified.")

        # 2. R5: Telugu & Hindi UI Switch + Spoken Output
        await cdp.eval("document.querySelector('.lang-pill-btn[data-lang=\"te\"]').click()")
        await asyncio.sleep(0.25)
        assert await cdp.eval("document.documentElement.lang") == "te"
        te_find_btn = await cdp.eval("document.querySelector('#btn-find-route').innerText")
        assert "కనుగొనండి" in te_find_btn, f"Expected Telugu button text, got: {te_find_btn}"
        await cdp.eval("document.querySelector('#btn-speak-route').click()")
        await asyncio.sleep(0.25)
        assert await cdp.eval("window.__lastSpokenLang") == "te-IN"
        assert "దశ" in await cdp.eval("window.__lastSpokenText"), "Expected Telugu TTS output"

        await cdp.eval("document.querySelector('.lang-pill-btn[data-lang=\"hi\"]').click()")
        await asyncio.sleep(0.25)
        assert await cdp.eval("document.documentElement.lang") == "hi"
        hi_find_btn = await cdp.eval("document.querySelector('#btn-find-route').innerText")
        assert "खोजें" in hi_find_btn, f"Expected Hindi button text, got: {hi_find_btn}"
        await cdp.eval("document.querySelector('#btn-speak-route').click()")
        await asyncio.sleep(0.2)
        assert await cdp.eval("window.__lastSpokenLang") == "hi-IN"

        await cdp.eval("document.querySelector('.lang-pill-btn[data-lang=\"en\"]').click()")
        await asyncio.sleep(0.2)
        print("[OK] 2. Telugu (te-IN) and Hindi (hi-IN) UI & TTS verified.")

        # 3. R1: 1:12 Standard (8.3%) avoids 12% steep shortcut -> 54 m
        await cdp.eval("document.querySelector('.profile-btn[data-profile=\"std112\"]').click()")
        await cdp.eval("document.querySelector('#source').value = 'side-entrance'")
        await cdp.eval("document.querySelector('#destination').value = 'auditorium-foyer'")
        await cdp.eval("document.querySelector('#btn-find-route').click()")
        await asyncio.sleep(0.25)
        txt_112 = await cdp.eval("document.querySelector('#route-details').innerText")
        assert "54 m" in txt_112, f"Expected 54 m 1:12 ramp route, got: {txt_112}"
        print("[OK] 3. 1:12 (8.3%) slope enforcement verified (54 m kerb+ramp vs steep 12%).")

        # 4. R5: 360px Mobile Viewport Zero Horizontal Overflow + Accessibility >= 90
        await cdp.set_viewport(360, 740, mobile=True)
        await asyncio.sleep(0.3)
        user_scroll = await cdp.eval("document.documentElement.scrollWidth")
        assert user_scroll <= 360, f"user.html overflows 360px mobile viewport: scrollWidth={user_scroll}"
        user_a11y = await cdp.eval(ACCESSIBILITY_AUDIT_JS)
        assert user_a11y["score"] >= 90, f"user.html accessibility score < 90: {user_a11y}"
        print(f"[OK] 4. user.html 360px viewport check (scrollWidth={user_scroll}) & a11y score={user_a11y['score']}/100.")

        # Reset desktop viewport for barrier report & admin verification flow
        await cdp.set_viewport(1280, 900, mobile=False)

        # 5. R2: Sign in as Wheelchair User -> report e12 with photo -> <5s reroute to 138 m
        await cdp.eval("document.querySelector('#btn-auth-toggle').click()")
        await asyncio.sleep(0.15)
        await cdp.eval("document.querySelector('.demo-role-login[data-demo-user=\"wheelchair\"]').click()")
        await asyncio.sleep(0.5)
        await cdp.eval("document.querySelector('#source').value = 'main-gate'")
        await cdp.eval("document.querySelector('#destination').value = 'seminar-hall'")
        await cdp.eval("document.querySelector('#btn-find-route').click()")
        await asyncio.sleep(0.2)
        assert "113 m" in await cdp.eval("document.querySelector('#route-details').innerText")

        await cdp.eval("document.querySelector('#btn-open-wc-report').click()")
        await asyncio.sleep(0.15)
        await cdp.eval("document.querySelector('#wc-report-segment').value = 'e12'")
        await cdp.eval("document.querySelector('#btn-wc-sample-photo').click()")
        await asyncio.sleep(0.15)
        t0 = time.perf_counter()
        await cdp.eval("document.querySelector('#btn-wc-report-submit').click()")
        for _ in range(50):
            det = await cdp.eval("document.querySelector('#route-details').innerText")
            if "138 m" in det:
                break
            await asyncio.sleep(0.1)
        reroute_s = time.perf_counter() - t0
        assert "138 m" in await cdp.eval("document.querySelector('#route-details').innerText")
        assert reroute_s < 5.0
        print(f"[OK] 5. Photo barrier report triggered automatic reroute in {reroute_s:.2f}s (< 5s).")

        # 6. R3 + R4 + 360px on index.html: Staff login -> Verify barrier + 10-item Audit -> 403 on Admin Logs -> Admin login -> Logs!
        await cdp.navigate(f"{base_url}/index.html")
        await cdp.eval("document.querySelector('#btn-adm-auth').click()")
        await asyncio.sleep(0.15)
        await cdp.eval("document.querySelector('.adm-demo-login[data-demo-user=\"staff\"]').click()")
        await asyncio.sleep(0.6)

        # Staff notification visible on dashboard
        notifs_txt = await cdp.eval("document.querySelector('#dash-staff-notifs').innerText")
        assert "Academic" in notifs_txt or "e12" in notifs_txt or "out-of-service" in notifs_txt.lower(), f"Expected WS notification card: {notifs_txt}"

        # Staff verifies wheelchair barrier on Obstacle & Staff Queue
        await cdp.eval("document.querySelector('.nav-item[data-screen=\"obstacle-intelligence\"]').click()")
        await asyncio.sleep(0.4)
        await cdp.eval("document.querySelector('#wc-barriers-verify-list [data-wc-action=\"verify\"]').click()")
        await asyncio.sleep(0.4)
        assert "VERIFIED" in await cdp.eval("document.querySelector('#wc-barriers-verify-list').innerText")

        # 5-building Sugamya Bharat Audit UI
        await cdp.eval("document.querySelector('.nav-item[data-screen=\"building-audit\"]').click()")
        await asyncio.sleep(0.4)
        b_cnt = await cdp.eval("document.querySelectorAll('#audit-buildings-grid .audit-bldg-card').length")
        item_cnt = await cdp.eval("document.querySelectorAll('#audit-checklist-tbody tr').length")
        assert b_cnt == 5 and item_cnt == 10, f"Expected 5 buildings x 10 checklist items, got {b_cnt} x {item_cnt}"

        # Staff denied Admin Audit Log (403 banner shown!)
        await cdp.eval("document.querySelector('.nav-item[data-screen=\"security-audit\"]').click()")
        await asyncio.sleep(0.4)
        banner_txt = await cdp.eval("document.querySelector('#security-403-banner').innerText")
        assert "403" in banner_txt, f"Expected HTTP 403 notice for staff role, got: {banner_txt}"

        # Sign out Staff -> Sign in as Admin -> Audit Logs load cleanly
        await cdp.eval("document.querySelector('#btn-adm-auth').click()")
        await asyncio.sleep(0.25)
        await cdp.eval("document.querySelector('#btn-adm-auth').click()")
        await asyncio.sleep(0.15)
        await cdp.eval("document.querySelector('.adm-demo-login[data-demo-user=\"admin\"]').click()")
        await asyncio.sleep(0.6)
        await cdp.eval("document.querySelector('.nav-item[data-screen=\"security-audit\"]').click()")
        await asyncio.sleep(0.4)
        rows_cnt = await cdp.eval("document.querySelectorAll('#audit-logs-tbody tr').length")
        assert rows_cnt >= 2, f"Expected real audit log rows for Admin, got {rows_cnt}"

        # Check index.html at 360px phone viewport & accessibility score
        await cdp.set_viewport(360, 740, mobile=True)
        await asyncio.sleep(0.3)
        adm_scroll = await cdp.eval("document.documentElement.scrollWidth")
        assert adm_scroll <= 360, f"index.html overflows 360px mobile viewport: scrollWidth={adm_scroll}"
        adm_a11y = await cdp.eval(ACCESSIBILITY_AUDIT_JS)
        assert adm_a11y["score"] >= 90, f"index.html accessibility score < 90: {adm_a11y}"
        print(f"[OK] 6. Staff verify, 5x10 Sugamya audit, 403->Admin audit log, & 360px index.html (scrollWidth={adm_scroll}, a11y={adm_a11y['score']}/100) verified.")

        # Confirm zero runtime JS exceptions (ignore benign expected 403 console error from testing RBAC)
        assert len(cdp.exceptions) == 0, f"Uncaught JS exceptions: {cdp.exceptions}"
        await cdp.close()
    finally:
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=3)
        except Exception:
            chrome_proc.kill()
        sess.close()
        if prev_rate_env is None:
            os.environ.pop("ACCESSROUTE_RATE_LIMIT_PER_MIN", None)
        else:
            os.environ["ACCESSROUTE_RATE_LIMIT_PER_MIN"] = prev_rate_env
        if prev_auth_env is None:
            os.environ.pop("ACCESSROUTE_AUTH_RATE_LIMIT_PER_MIN", None)
        else:
            os.environ["ACCESSROUTE_AUTH_RATE_LIMIT_PER_MIN"] = prev_auth_env
        server.rate_limiter.reset()
        uv_srv.should_exit = True
        srv_thread.join(timeout=3)
        os.environ.pop("ACCESSROUTE_DB_PATH", None)
        os.environ.pop("ACCESSROUTE_UPLOADS_DIR", None)
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(run_phase2_e2e())
