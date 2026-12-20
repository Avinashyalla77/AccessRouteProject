"""
AccessRoute Unified Backend Server (Phase-2 Complete)
Starlette + Uvicorn + WebSockets + SQLite + VisionCV + ReportLab + RBAC Auth + Rate Limiter
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import socket
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import uvicorn
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

import audit_pdf
import auth
import db
import vision_cv

BASE_DIR = Path(__file__).resolve().parent
rate_limiter = auth.SlidingWindowRateLimiter(window_seconds=60)
_ws_staff_clients: List[Dict[str, Any]] = []
_ws_lock = asyncio.Lock()


def get_uploads_dir() -> Path:
    env_dir = os.environ.get("ACCESSROUTE_UPLOADS_DIR")
    target = Path(env_dir) if env_dir else (BASE_DIR / "uploads")
    target.mkdir(parents=True, exist_ok=True)
    return target


def json_err(message: str, status_code: int = 400, headers: Optional[Dict[str, str]] = None) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message}, status_code=status_code, headers=headers or {})


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "127.0.0.1"


def _rate_key(request: Request, user: Optional[Dict[str, Any]] = None) -> str:
    explicit_bucket = request.headers.get("x-ratelimit-key")
    if explicit_bucket:
        return f"key:{explicit_bucket[:64]}"
    uname = (user or {}).get("username")
    if uname:
        return f"user:{uname}"
    return f"ip:{_client_ip(request)}"


def _check_rate_limit(
    request: Request,
    *,
    category: str = "api",
    user: Optional[Dict[str, Any]] = None,
) -> Optional[JSONResponse]:
    allowed, _, retry_after = rate_limiter.check(_rate_key(request, user), category=category)
    if not allowed:
        db.write_audit_log(
            user=user,
            action="RATE_LIMIT_EXCEEDED",
            target_type="endpoint",
            target_id=request.url.path,
            details={"category": category, "retryAfter": retry_after},
            ip_address=_client_ip(request),
            status_code=429,
        )
        return json_err(
            f"Rate limit exceeded. Too many requests; please retry after {retry_after}s.",
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )
    return None


OPEN_ACCESS_USER: Dict[str, Any] = {
    "username": "public",
    "displayName": "Public Access",
    "role": "public",
}


def _current_user(request: Request) -> Optional[Dict[str, Any]]:
    return dict(OPEN_ACCESS_USER)


def _enforce_roles(
    request: Request,
    allowed_roles: Tuple[str, ...],
    *,
    action_label: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[JSONResponse]]:
    return dict(OPEN_ACCESS_USER), None


async def _parse_json_body(request: Request) -> Tuple[Optional[Dict[str, Any]], Optional[JSONResponse]]:
    try:
        data = await request.json()
        if not isinstance(data, dict):
            return None, json_err("JSON request body must be an object.", 400)
        return data, None
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return None, json_err("Malformed JSON request body.", 400)


async def _broadcast_staff_event(event: Dict[str, Any]) -> None:
    payload = json.dumps(event, ensure_ascii=False)
    async with _ws_lock:
        stale: List[Dict[str, Any]] = []
        for entry in _ws_staff_clients:
            try:
                await entry["ws"].send_text(payload)
            except Exception:
                stale.append(entry)
        for s in stale:
            if s in _ws_staff_clients:
                _ws_staff_clients.remove(s)


def _get_lan_ips() -> List[str]:
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                ips.add(ip)
    except OSError:
        pass
    return sorted(ips)


# ============================================================
# HEALTH, AUTH & RBAC ENDPOINTS (R4)
# ============================================================

async def api_health(request: Request) -> JSONResponse:
    return JSONResponse({
        "ok": True,
        "status": "online",
        "authRequired": False,
        "mapEditProtected": True,
        "openAccess": True,
        "service": "AccessRoute Unified API (Phase-2)",
        "modules": [
            "wheelchair-navigation",
            "blind-visionroute",
            "facility-staff-notifications",
            "sugamya-bharat-audit",
            "rbac-audit-trail",
        ],
        "database": str(db.get_db_path().name),
        "cvEngine": "Python NumPy + SciPy + Pillow (+ optional client COCO-SSD)",
        "routingAlgorithm": "A*",
        "lanIps": _get_lan_ips(),
    })


async def api_auth_login(request: Request) -> JSONResponse:
    rl = _check_rate_limit(request, category="auth")
    if rl:
        return rl
    data, err = await _parse_json_body(request)
    if err:
        return err

    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "")
    if not username or not password:
        return json_err("Username and password are required.", 400)

    user_row = db.authenticate_user(username, password)
    if not user_row:
        db.write_audit_log(
            user={"username": username, "role": "anonymous"},
            action="LOGIN_FAILED",
            target_type="auth",
            target_id=username,
            details={"reason": "invalid_credentials"},
            ip_address=_client_ip(request),
            status_code=401,
        )
        return json_err("Invalid username or password.", 401)

    token = auth.create_access_token(user_row)
    user_view = auth.public_user_view(user_row)
    db.write_audit_log(
        user=user_view,
        action="LOGIN_SUCCESS",
        target_type="auth",
        target_id=user_view["username"],
        details={"role": user_view["role"]},
        ip_address=_client_ip(request),
        status_code=200,
    )
    resp = JSONResponse({
        "ok": True,
        "token": token,
        "user": user_view,
        "adminNeedsSetup": db.is_admin_first_time_setup(),
    })
    resp.set_cookie("accessroute_token", token, httponly=True, samesite="lax", path="/")
    return resp


async def api_auth_logout(request: Request) -> JSONResponse:
    user = _current_user(request)
    if user:
        db.write_audit_log(
            user=user,
            action="LOGOUT",
            target_type="auth",
            target_id=user.get("username"),
            details={},
            ip_address=_client_ip(request),
            status_code=200,
        )
    resp = JSONResponse({"ok": True, "loggedOut": True})
    resp.delete_cookie("accessroute_token", path="/")
    return resp


async def api_auth_me(request: Request) -> JSONResponse:
    admin_needs_setup = db.is_admin_first_time_setup()
    token = auth.extract_bearer_token(request.headers, request.query_params, request.cookies)
    user = auth.decode_access_token(token) if token else None
    if user and user.get("role") in ("admin", "facility_staff"):
        auth_method = user.get("authMethod", "password")
        must_change = False
        if auth_method != "security_key" and str(user.get("sub", "")).isdigit():
            db_row = db.get_user_by_id(int(user.get("sub")))
            if db_row:
                must_change = bool(db_row.get("must_change_password"))
        return JSONResponse({
            "ok": True,
            "authenticated": True,
            "openAccess": True,
            "adminNeedsSetup": admin_needs_setup,
            "user": {
                "id": user.get("sub"),
                "username": user.get("username"),
                "role": user.get("role"),
                "displayName": user.get("displayName"),
                "authMethod": auth_method,
                "mustChangePassword": must_change,
            },
        })
    return JSONResponse({
        "ok": True,
        "authenticated": False,
        "openAccess": True,
        "adminNeedsSetup": admin_needs_setup,
        "user": None,
    })


async def api_admin_first_time_setup(request: Request) -> JSONResponse:
    rl = _check_rate_limit(request, category="auth")
    if rl:
        return rl
    data, err = await _parse_json_body(request)
    if err:
        return err

    username = str(data.get("username") or "").strip()
    current_password = str(data.get("currentPassword") or "")
    new_password = str(data.get("newPassword") or "")
    confirm_password = str(data.get("confirmPassword") or "")

    if not username or not current_password or not new_password:
        return json_err("Admin ID, current password, and new password are required.", 400)
    if len(new_password) < 6:
        return json_err("New password must be at least 6 characters.", 400)
    if new_password != confirm_password:
        return json_err("New password and confirm password do not match.", 400)
    if new_password == current_password:
        return json_err("New password must be different from the initial password.", 400)

    user_row = db.get_user_by_username(username)
    if not user_row or user_row.get("role") != "admin":
        db.write_audit_log(
            user={"username": username, "role": "anonymous"},
            action="ADMIN_SETUP_FAILED",
            target_type="auth",
            target_id=username,
            details={"reason": "not_admin_account"},
            ip_address=_client_ip(request),
            status_code=403,
        )
        return json_err("First-time password setup is only for the Admin account.", 403)
    if not bool(user_row.get("must_change_password")):
        return json_err("First-time Admin password is already set. Sign in as Admin to change it.", 409)
    if not auth.verify_password(current_password, user_row["password_hash"]):
        db.write_audit_log(
            user={"username": username, "role": "anonymous"},
            action="ADMIN_SETUP_FAILED",
            target_type="auth",
            target_id=username,
            details={"reason": "invalid_initial_password"},
            ip_address=_client_ip(request),
            status_code=401,
        )
        return json_err("Current / initial Admin password is incorrect.", 401)

    updated = db.update_user_password(user_row["id"], new_password, clear_must_change=True)
    token = auth.create_access_token(updated)
    user_view = auth.public_user_view(updated)
    db.write_audit_log(
        user=user_view,
        action="ADMIN_FIRST_TIME_PASSWORD_SET",
        target_type="auth",
        target_id=user_view["username"],
        details={"role": user_view["role"]},
        ip_address=_client_ip(request),
        status_code=200,
    )
    resp = JSONResponse({
        "ok": True,
        "token": token,
        "user": user_view,
        "adminNeedsSetup": db.is_admin_first_time_setup(),
    })
    resp.set_cookie("accessroute_token", token, httponly=True, samesite="lax", path="/")
    return resp


async def api_change_password(request: Request) -> JSONResponse:
    rl = _check_rate_limit(request, category="auth")
    if rl:
        return rl
    token = auth.extract_bearer_token(request.headers, request.query_params, request.cookies)
    session_user = auth.decode_access_token(token) if token else None
    if not session_user:
        return json_err("Sign in as Admin first to change the password.", 401)
    if session_user.get("role") != "admin" or session_user.get("authMethod") == "security_key":
        db.write_audit_log(
            user=session_user,
            action="ADMIN_PASSWORD_CHANGE_DENIED",
            target_type="auth",
            target_id=str(session_user.get("username") or ""),
            details={"reason": "requires_admin_login"},
            ip_address=_client_ip(request),
            status_code=403,
        )
        return json_err("Only a signed-in Admin account can change the Admin password.", 403)

    data, err = await _parse_json_body(request)
    if err:
        return err

    current_password = str(data.get("currentPassword") or "")
    new_password = str(data.get("newPassword") or "")
    confirm_password = str(data.get("confirmPassword") or "")

    if not current_password or not new_password:
        return json_err("Current password and new password are required.", 400)
    if len(new_password) < 6:
        return json_err("New password must be at least 6 characters.", 400)
    if new_password != confirm_password:
        return json_err("New password and confirm password do not match.", 400)
    if new_password == current_password:
        return json_err("New password must be different from the current password.", 400)

    db_row = db.get_user_by_id(int(session_user["sub"])) if str(session_user.get("sub", "")).isdigit() else None
    if not db_row or db_row.get("role") != "admin":
        return json_err("Admin account not found.", 404)
    if not auth.verify_password(current_password, db_row["password_hash"]):
        db.write_audit_log(
            user=session_user,
            action="ADMIN_PASSWORD_CHANGE_FAILED",
            target_type="auth",
            target_id=db_row["username"],
            details={"reason": "invalid_current_password"},
            ip_address=_client_ip(request),
            status_code=401,
        )
        return json_err("Current password is incorrect.", 401)

    updated = db.update_user_password(db_row["id"], new_password, clear_must_change=True)
    new_token = auth.create_access_token(updated)
    user_view = auth.public_user_view(updated)
    db.write_audit_log(
        user=user_view,
        action="ADMIN_PASSWORD_CHANGED",
        target_type="auth",
        target_id=user_view["username"],
        details={"role": user_view["role"]},
        ip_address=_client_ip(request),
        status_code=200,
    )
    resp = JSONResponse({
        "ok": True,
        "token": new_token,
        "user": user_view,
        "adminNeedsSetup": db.is_admin_first_time_setup(),
    })
    resp.set_cookie("accessroute_token", new_token, httponly=True, samesite="lax", path="/")
    return resp


def _require_map_auth(request: Request, action_label: str) -> Tuple[Optional[Dict[str, Any]], Optional[JSONResponse]]:
    """Require either a valid Admin/Staff JWT session OR a valid X-Security-Key header."""
    token = auth.extract_bearer_token(request.headers, request.query_params, request.cookies)
    user = auth.decode_access_token(token) if token else None
    if user and user.get("role") in ("admin", "facility_staff"):
        return user, None
    sec_key = auth.extract_security_key(request.headers)
    if sec_key and auth.verify_map_security_key(sec_key):
        return {
            "sub": "security-key",
            "username": "security-key",
            "role": "facility_staff",
            "displayName": "Security Key Unlock",
            "authMethod": "security_key",
        }, None
    db.write_audit_log(
        user=dict(OPEN_ACCESS_USER),
        action="MAP_ACCESS_DENIED",
        target_type="map",
        target_id=request.url.path,
        details={"attemptedAction": action_label},
        ip_address=_client_ip(request),
        status_code=401,
    )
    return None, json_err("Map editing requires Admin/Staff sign-in or a valid Security Key.", status_code=401)


async def api_verify_map_key(request: Request) -> JSONResponse:
    rl = _check_rate_limit(request, category="auth")
    if rl:
        return rl
    data, err = await _parse_json_body(request)
    if err:
        return err
    provided = str(data.get("securityKey") or data.get("key") or "")
    if not provided:
        return json_err("Security Key is required.", 400)
    if not auth.verify_map_security_key(provided):
        db.write_audit_log(
            user=dict(OPEN_ACCESS_USER),
            action="MAP_KEY_FAILED",
            target_type="map",
            target_id="security-key",
            details={"reason": "invalid_security_key"},
            ip_address=_client_ip(request),
            status_code=401,
        )
        return json_err("Invalid Security Key.", 401)
    token = auth.create_key_session_token()
    user_view = {
        "id": "security-key",
        "username": "security-key",
        "role": "facility_staff",
        "displayName": "Security Key Unlock",
        "authMethod": "security_key",
    }
    db.write_audit_log(
        user=user_view,
        action="MAP_KEY_UNLOCKED",
        target_type="map",
        target_id="security-key",
        details={},
        ip_address=_client_ip(request),
        status_code=200,
    )
    resp = JSONResponse({
        "ok": True,
        "token": token,
        "user": user_view,
        "adminNeedsSetup": db.is_admin_first_time_setup(),
    })
    resp.set_cookie("accessroute_token", token, httponly=True, samesite="lax", path="/")
    return resp


async def api_list_audit_logs(request: Request) -> JSONResponse:
    user, err = _enforce_roles(request, ("admin",), action_label="VIEW_AUDIT_LOGS")
    if err:
        return err
    rl = _check_rate_limit(request, category="api", user=user)
    if rl:
        return rl
    qp = request.query_params
    try:
        limit = int(qp.get("limit", "100"))
    except ValueError:
        return json_err("limit must be an integer.", 400)
    logs = db.list_audit_logs(
        role_filter=qp.get("role"),
        action_filter=qp.get("action"),
        limit=limit,
    )
    return JSONResponse({"ok": True, "auditLogs": logs})


# ============================================================
# CAMPUS GRAPH, BUILDINGS & A* ROUTING (R1)
# ============================================================

async def api_get_campus(request: Request) -> JSONResponse:
    rl = _check_rate_limit(request, category="api", user=_current_user(request))
    if rl:
        return rl
    payload = db.get_campus_payload()
    return JSONResponse({"ok": True, **payload})


async def api_compute_route(request: Request) -> JSONResponse:
    user = _current_user(request)
    rl = _check_rate_limit(request, category="api", user=user)
    if rl:
        return rl

    qp = dict(request.query_params)
    if request.method == "POST":
        body_data, jerr = await _parse_json_body(request)
        if not jerr and isinstance(body_data, dict):
            qp.update(body_data)

    source = str(qp.get("source") or "").strip()
    destination = str(qp.get("destination") or "").strip()
    if not source or not destination:
        return json_err("Both 'source' and 'destination' parameters are required.", 400)

    mode = str(qp.get("mode") or "wheelchair").strip().lower()
    if mode not in ("wheelchair", "blind"):
        return json_err("mode must be 'wheelchair' or 'blind'.", 400)

    step_free_raw = qp.get("stepFree", True)
    step_free = step_free_raw if isinstance(step_free_raw, bool) else str(step_free_raw).lower() in ("1", "true", "yes")
    try:
        max_slope = float(qp.get("maxSlope", 8.3))
        min_width = float(qp.get("minWidth", 75))
    except (ValueError, TypeError):
        return json_err("maxSlope and minWidth must be valid numbers.", 400)

    if not (0.0 <= max_slope <= 100.0):
        return json_err("maxSlope must be between 0 and 100.", 400)
    if not (30.0 <= min_width <= 500.0):
        return json_err("minWidth must be between 30 and 500 cm.", 400)

    avoid_raw = qp.get("avoid") or ""
    avoid_segments = [s.strip() for s in str(avoid_raw).split(",") if s.strip()] if avoid_raw else []
    rec_raw = qp.get("recordUsage", "1")
    record_usage = rec_raw if isinstance(rec_raw, bool) else str(rec_raw).lower() in ("1", "true", "yes")
    profile = str(qp.get("profile") or "manual").strip()[:32]

    try:
        res = db.compute_accessible_route(
            source=source,
            destination=destination,
            mode=mode,
            step_free=step_free,
            max_slope=max_slope,
            min_width=min_width,
            avoid_segments=avoid_segments,
            record_usage=record_usage,
            profile=profile,
            user_role=(user or {}).get("role") or "wheelchair_user",
        )
        return JSONResponse({"ok": True, **res})
    except ValueError as exc:
        return json_err(str(exc), 400)


# ============================================================
# BARRIER REPORTING (WITH PHOTO), 24H EXPIRY & WS ALERTS (R2)
# ============================================================

def _save_validated_photo_bytes(raw_bytes: bytes, prefix: str = "barrier") -> str:
    if not raw_bytes or len(raw_bytes) > 6 * 1024 * 1024:
        raise ValueError("Photo must be non-empty and under 6 MB.")
    from PIL import Image
    import io
    img = Image.open(io.BytesIO(raw_bytes))
    img = img.convert("RGB")
    img.thumbnail((960, 720))
    filename = f"{prefix}_{uuid.uuid4().hex[:10]}.jpg"
    out_path = get_uploads_dir() / filename
    img.save(out_path, format="JPEG", quality=85)
    return f"/uploads/{filename}"


async def api_report_wheelchair_barrier(request: Request) -> JSONResponse:
    """R2: Any authenticated role reports a temporary barrier with photo and location."""
    user, err = _enforce_roles(
        request,
        ("wheelchair_user", "facility_staff", "admin"),
        action_label="REPORT_BARRIER",
    )
    if err:
        return err
    rl = _check_rate_limit(request, category="api", user=user)
    if rl:
        return rl

    ct = (request.headers.get("content-type") or "").lower()
    image_ref: Optional[str] = None
    if "multipart/form-data" in ct:
        form = await request.form()
        edge_id = str(form.get("edgeId") or form.get("edge_id") or "").strip()
        reason = str(form.get("reason") or "out-of-service").strip()
        location = str(form.get("location") or "").strip()
        notes = str(form.get("notes") or "").strip()
        image_b64 = str(form.get("imageDataUrl") or "").strip()
        photo_file = form.get("photo")
        if photo_file is not None and hasattr(photo_file, "read"):
            raw = await photo_file.read()
            if raw:
                try:
                    image_ref = _save_validated_photo_bytes(raw, prefix="wc_barrier")
                except Exception as exc:
                    return json_err(f"Invalid barrier photo upload: {exc}", 400)
        elif image_b64:
            try:
                img = vision_cv.decode_image_b64(image_b64)
                image_ref = vision_cv.save_image_file(img, prefix="wc_barrier", upload_dir=get_uploads_dir())
            except Exception as exc:
                return json_err(f"Invalid imageDataUrl: {exc}", 400)
    else:
        data, jerr = await _parse_json_body(request)
        if jerr:
            return jerr
        edge_id = str(data.get("edgeId") or data.get("edge_id") or "").strip()
        reason = str(data.get("reason") or "out-of-service").strip()
        location = str(data.get("location") or "").strip()
        notes = str(data.get("notes") or "").strip()
        image_ref = data.get("imageReference")
        image_b64 = str(data.get("imageDataUrl") or "").strip()
        if image_b64 and not image_ref:
            try:
                img = vision_cv.decode_image_b64(image_b64)
                image_ref = vision_cv.save_image_file(img, prefix="wc_barrier", upload_dir=get_uploads_dir())
            except Exception as exc:
                return json_err(f"Invalid imageDataUrl: {exc}", 400)

    if not edge_id:
        return json_err("edgeId is required.", 400)
    if reason not in db.VALID_WHEELCHAIR_REPORT_REASONS:
        return json_err(f"Invalid barrier reason '{reason}'.", 400)
    if not image_ref:
        return json_err("Photo evidence (photo upload or imageDataUrl) is required for R2 barrier reports.", 400)
    if not location:
        location = f"Segment {edge_id}"

    reporter_name = user.get("displayName") or user.get("username") or "Wheelchair User"
    try:
        barrier = db.add_barrier(
            edge_id=edge_id,
            reason=reason,
            reported_by=reporter_name,
            notes=notes[:400],
            scope="wheelchair",
            source="Wheelchair User Report",
            is_temporary=True,
            image_reference=image_ref,
            location_label=location[:200],
            verification_status="Pending Verification",
            notify_staff=True,
        )
    except ValueError as exc:
        return json_err(str(exc), 400)

    notif = barrier.pop("staffNotification", None)
    db.write_audit_log(
        user=user,
        action="BARRIER_REPORTED",
        target_type="barrier",
        target_id=str(barrier.get("barrier_id")),
        details={"edgeId": edge_id, "reason": reason, "location": location, "imageReference": image_ref},
        ip_address=_client_ip(request),
        status_code=201,
    )

    if notif:
        await _broadcast_staff_event({
            "type": "barrier_reported",
            "notification": notif,
            "barrier": {
                "barrierId": barrier.get("barrier_id"),
                "edgeId": edge_id,
                "reason": reason,
                "location": location,
                "imageReference": image_ref,
                "reportedBy": reporter_name,
                "expiresAt": barrier.get("expires_at"),
            },
        })

    return JSONResponse({"ok": True, "barrier": barrier, "notification": notif, "campus": db.get_campus_payload()}, status_code=201)


async def api_confirm_barrier(request: Request) -> JSONResponse:
    user, err = _enforce_roles(
        request,
        ("wheelchair_user", "facility_staff", "admin"),
        action_label="CONFIRM_BARRIER",
    )
    if err:
        return err
    try:
        barrier_id = int(request.path_params["barrier_id"])
    except ValueError:
        return json_err("barrier_id must be an integer.", 400)
    try:
        updated = db.confirm_barrier(barrier_id, confirmed_by=user.get("username") or "user")
    except ValueError as exc:
        return json_err(str(exc), 404)
    db.write_audit_log(
        user=user,
        action="BARRIER_CONFIRMED",
        target_type="barrier",
        target_id=str(barrier_id),
        details={"edgeId": updated.get("edge_id"), "expiresAt": updated.get("expires_at")},
        ip_address=_client_ip(request),
        status_code=200,
    )
    return JSONResponse({"ok": True, "barrier": updated, "campus": db.get_campus_payload()})


async def api_verify_barrier(request: Request) -> JSONResponse:
    user, err = _enforce_roles(
        request,
        ("facility_staff", "admin"),
        action_label="VERIFY_WHEELCHAIR_BARRIER",
    )
    if err:
        return err
    try:
        barrier_id = int(request.path_params["barrier_id"])
    except ValueError:
        return json_err("barrier_id must be an integer.", 400)

    data, jerr = await _parse_json_body(request)
    if jerr:
        return jerr
    action = str(data.get("action") or "verify").strip()
    notes = str(data.get("notes") or "")
    try:
        res = db.verify_wheelchair_barrier(
            barrier_id,
            action=action,
            verified_by=user.get("displayName") or user.get("username") or "Staff",
            notes=notes[:300],
        )
    except ValueError as exc:
        return json_err(str(exc), 400)

    db.write_audit_log(
        user=user,
        action=f"BARRIER_{action.upper()}",
        target_type="barrier",
        target_id=str(barrier_id),
        details={"action": action, "edgeId": res.get("edgeId") or res.get("edge_id")},
        ip_address=_client_ip(request),
        status_code=200,
    )
    await _broadcast_staff_event({"type": "barrier_updated", "action": action, "barrierId": barrier_id})
    return JSONResponse({"ok": True, "result": res, "campus": db.get_campus_payload()})


async def api_add_barrier(request: Request) -> JSONResponse:
    user, err = _enforce_roles(
        request,
        ("facility_staff", "admin"),
        action_label="ADD_SCOPED_BARRIER",
    )
    if err:
        return err
    rl = _check_rate_limit(request, category="api", user=user)
    if rl:
        return rl
    data, jerr = await _parse_json_body(request)
    if jerr:
        return jerr

    edge_id = data.get("edgeId") or data.get("edge_id")
    reason = data.get("reason", "out-of-service")
    reported_by = data.get("reportedBy") or user.get("displayName") or user.get("username") or "Campus Admin"
    notes = data.get("notes", "")
    scope = data.get("scope", "wheelchair")
    if scope not in ("wheelchair", "blind", "both"):
        return json_err("scope must be 'wheelchair', 'blind', or 'both'.", 400)
    is_temporary = bool(data.get("isTemporary", True))
    if not edge_id:
        return json_err("edgeId is required.", 400)

    try:
        target_scopes = ["wheelchair", "blind"] if scope == "both" else [scope]
        created = None
        for sc in target_scopes:
            created = db.add_barrier(
                edge_id=edge_id,
                reason=reason,
                reported_by=reported_by,
                notes=notes,
                scope=sc,
                source="Admin",
                affects_wheelchair=(sc == "wheelchair"),
                affects_blind=(sc == "blind"),
                is_temporary=is_temporary,
                notify_staff=(sc == "wheelchair"),
            )
        db.write_audit_log(
            user=user,
            action="BARRIER_ADDED",
            target_type="edge",
            target_id=str(edge_id),
            details={"scope": scope, "reason": reason},
            ip_address=_client_ip(request),
            status_code=200,
        )
        return JSONResponse({"ok": True, "barrier": created, "campus": db.get_campus_payload()})
    except ValueError as exc:
        return json_err(str(exc), 404)


async def api_delete_barrier(request: Request) -> JSONResponse:
    user, err = _enforce_roles(
        request,
        ("facility_staff", "admin"),
        action_label="CLEAR_BARRIER",
    )
    if err:
        return err
    edge_id = request.path_params["edge_id"]
    scope_qp = request.query_params.get("scope", "wheelchair")
    scope = None if scope_qp == "all" else scope_qp
    try:
        cleared = db.clear_barrier(edge_id, cleared_by=user.get("username") or "Staff", scope=scope)
        db.write_audit_log(
            user=user,
            action="BARRIER_CLEARED",
            target_type="edge",
            target_id=edge_id,
            details={"scope": scope_qp, "cleared": cleared},
            ip_address=_client_ip(request),
            status_code=200,
        )
        await _broadcast_staff_event({"type": "barrier_cleared", "edgeId": edge_id, "scope": scope_qp})
        return JSONResponse({"ok": True, "cleared": cleared, "campus": db.get_campus_payload()})
    except ValueError as exc:
        return json_err(str(exc), 400)


async def api_expire_sweep(request: Request) -> JSONResponse:
    user, err = _enforce_roles(request, ("facility_staff", "admin"), action_label="EXPIRE_SWEEP")
    if err:
        return err
    expired = db.expire_stale_barriers()
    db.write_audit_log(
        user=user,
        action="BARRIER_EXPIRY_SWEEP",
        target_type="barrier",
        target_id="sweep",
        details={"expiredCount": len(expired)},
        ip_address=_client_ip(request),
        status_code=200,
    )
    return JSONResponse({"ok": True, "expired": expired, "campus": db.get_campus_payload()})


async def api_list_notifications(request: Request) -> JSONResponse:
    user, err = _enforce_roles(request, ("facility_staff", "admin"), action_label="LIST_STAFF_NOTIFICATIONS")
    if err:
        return err
    return JSONResponse({"ok": True, "notifications": db.list_staff_notifications()})


async def api_ack_notification(request: Request) -> JSONResponse:
    user, err = _enforce_roles(request, ("facility_staff", "admin"), action_label="ACK_NOTIFICATION")
    if err:
        return err
    nid = request.path_params["notification_id"]
    row = db.acknowledge_staff_notification(nid, user.get("username") or "Staff")
    if not row:
        return json_err("Notification not found.", 404)
    return JSONResponse({"ok": True, "notification": row})


async def ws_notifications(websocket: WebSocket) -> None:
    user = dict(OPEN_ACCESS_USER)
    await websocket.accept()
    entry = {"ws": websocket, "role": user["role"], "username": user["username"]}
    async with _ws_lock:
        _ws_staff_clients.append(entry)
    try:
        await websocket.send_text(json.dumps({
            "type": "connected",
            "role": user["role"],
            "username": user["username"],
            "openAccess": True,
            "recentNotifications": db.list_staff_notifications(limit=10),
        }))
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        pass
    finally:
        async with _ws_lock:
            if entry in _ws_staff_clients:
                _ws_staff_clients.remove(entry)


async def api_run_demo(request: Request) -> JSONResponse:
    user, err = _enforce_roles(request, ("facility_staff", "admin"), action_label="RUN_DEMO_SCENARIO")
    if err:
        return err
    scenario = request.path_params["scenario"]
    if scenario == "1":
        db.clear_all_barriers()
    elif scenario == "2":
        db.clear_all_barriers(scope="wheelchair")
        db.add_barrier(
            "e12", "out-of-service", "Facilities Manager", "Lift motor failure. Repair team called.",
            scope="wheelchair", affects_wheelchair=True, affects_blind=False, notify_staff=True,
        )
    elif scenario == "3":
        db.clear_all_barriers(scope="wheelchair")
        db.add_barrier("e12", "out-of-service", "Facilities Manager", "Lift motor failure.", scope="wheelchair", affects_wheelchair=True, affects_blind=False)
        db.add_barrier("e14", "construction", "Campus Admin", "Drainage repair in progress. Ramp closed for 2 days.", scope="wheelchair", affects_wheelchair=True, affects_blind=False)
    else:
        return json_err("Scenario must be 1, 2, or 3.", 400)
    db.write_audit_log(
        user=user,
        action="DEMO_SCENARIO",
        target_type="demo",
        target_id=scenario,
        details={"scenario": scenario},
        ip_address=_client_ip(request),
        status_code=200,
    )
    return JSONResponse({"ok": True, "scenario": scenario, "campus": db.get_campus_payload()})


async def api_update_edge(request: Request) -> JSONResponse:
    user, err = _enforce_roles(request, ("admin",), action_label="UPDATE_EDGE_INFRASTRUCTURE")
    if err:
        return err
    edge_id = request.path_params["edge_id"]
    data, jerr = await _parse_json_body(request)
    if jerr:
        return jerr
    try:
        updated = db.update_edge_infrastructure(
            edge_id,
            status=data.get("status"),
            step_free=data.get("stepFree") if "stepFree" in data else None,
            slope=data.get("slope"),
            width=data.get("width"),
            hazard_note=data.get("hazardNote"),
            tactile_guidance=data.get("tactileGuidance"),
            label=data.get("label"),
        )
        db.write_audit_log(
            user=user,
            action="EDGE_INFRA_UPDATED",
            target_type="edge",
            target_id=edge_id,
            details=data,
            ip_address=_client_ip(request),
            status_code=200,
        )
        return JSONResponse({"ok": True, "edge": updated, "campus": db.get_campus_payload()})
    except ValueError as exc:
        return json_err(str(exc), 400)


# ============================================================
# SUGAMYA BHARAT AUDITS, PDF REPORT & ANALYTICS (R3)
# ============================================================

async def api_list_buildings(request: Request) -> JSONResponse:
    rl = _check_rate_limit(request, category="api", user=_current_user(request))
    if rl:
        return rl
    return JSONResponse({"ok": True, "buildings": db.list_buildings_with_audits()})


async def api_update_building_audit(request: Request) -> JSONResponse:
    user, err = _enforce_roles(request, ("facility_staff", "admin"), action_label="UPDATE_BUILDING_AUDIT")
    if err:
        return err
    building_id = request.path_params["building_id"]
    try:
        item_number = int(request.path_params["item_number"])
    except ValueError:
        return json_err("item_number must be an integer 1..10.", 400)
    data, jerr = await _parse_json_body(request)
    if jerr:
        return jerr
    status = str(data.get("status") or "").strip()
    notes = data.get("notes")
    try:
        updated = db.update_building_audit_item(
            building_id,
            item_number,
            status=status,
            notes=notes[:300] if isinstance(notes, str) else None,
            audited_by=user.get("displayName") or user.get("username") or "Staff",
        )
    except ValueError as exc:
        return json_err(str(exc), 400)
    db.write_audit_log(
        user=user,
        action="AUDIT_ITEM_UPDATED",
        target_type="building",
        target_id=f"{building_id}#{item_number}",
        details={"status": status, "newScore": updated.get("score")},
        ip_address=_client_ip(request),
        status_code=200,
    )
    return JSONResponse({"ok": True, "building": updated, "buildings": db.list_buildings_with_audits()})


async def api_get_analytics(request: Request) -> JSONResponse:
    user, err = _enforce_roles(request, ("facility_staff", "admin"), action_label="VIEW_ANALYTICS")
    if err:
        return err
    return JSONResponse({"ok": True, "analytics": db.get_analytics_summary()})


async def api_export_audit_pdf(request: Request) -> Response:
    user, err = _enforce_roles(request, ("facility_staff", "admin"), action_label="EXPORT_AUDIT_PDF")
    if err:
        return err
    rl = _check_rate_limit(request, category="api", user=user)
    if rl:
        return rl
    pdf_bytes = audit_pdf.generate_audit_pdf_bytes(
        generated_by=user.get("displayName") or user.get("username") or "Admin",
    )
    db.write_audit_log(
        user=user,
        action="AUDIT_PDF_EXPORTED",
        target_type="report",
        target_id="sugamya-bharat-audit.pdf",
        details={"bytes": len(pdf_bytes)},
        ip_address=_client_ip(request),
        status_code=200,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="AccessRoute_Accessibility_Audit_Report.pdf"'},
    )


# ============================================================
# BLIND NAVIGATION VISION & OBSERVATIONS (ISOLATED LAYER)
# ============================================================

async def api_vision_analyze(request: Request) -> JSONResponse:
    rl = _check_rate_limit(request, category="api", user=_current_user(request))
    if rl:
        return rl
    data, jerr = await _parse_json_body(request)
    if jerr:
        return jerr
    image_data_url = data.get("imageDataUrl")
    if not image_data_url or not isinstance(image_data_url, str):
        return json_err("imageDataUrl (base64 image) is required.", 400)

    try:
        result = vision_cv.analyze_frame(
            image_b64=image_data_url,
            location=str(data.get("location", "Campus Corridor"))[:120],
            route_segment_id=data.get("routeSegmentId") or None,
            neural_detections=data.get("neuralDetections") or [],
            is_simulated_feed=bool(data.get("isSimulatedFeed", False)),
            save_snapshot=bool(data.get("saveSnapshot", True)),
            upload_dir=get_uploads_dir(),
        )
        if result.get("environmentalChanges"):
            result["campus"] = db.get_campus_payload()
        return JSONResponse({"ok": True, **result})
    except ValueError as exc:
        return json_err(str(exc), 400)
    except Exception:
        return json_err("Vision frame could not be processed safely.", 400)


async def api_list_observations(request: Request) -> JSONResponse:
    qp = request.query_params
    obs = db.list_observations(
        status=qp.get("status"),
        source=qp.get("source"),
        nav_mode=qp.get("navMode") or qp.get("nav_mode") or "blind",
    )
    return JSONResponse({"ok": True, "observations": obs})


async def api_create_observation(request: Request) -> JSONResponse:
    rl = _check_rate_limit(request, category="api", user=_current_user(request))
    if rl:
        return rl
    data, jerr = await _parse_json_body(request)
    if jerr:
        return jerr
    nav_mode = str(data.get("navMode") or data.get("nav_mode") or data.get("module") or "blind").lower().strip()
    reported_by = str(data.get("reportedBy") or "Blind Navigator User")[:80]
    if nav_mode != "blind" or "wheelchair" in reported_by.lower():
        return json_err(
            "Wheelchair barrier reports must use /api/barriers/report with photo and authentication. /api/observations is strictly for Blind Navigation.",
            403,
        )

    obstacle_type = data.get("obstacleType") or data.get("obstacle_type")
    if not obstacle_type:
        return json_err("obstacleType is required.", 400)
    if obstacle_type not in db.REPORTABLE_BLIND_CATEGORIES:
        return json_err(
            f"Obstacle '{obstacle_type}' is a local warning only. Blind Navigation only reports pit-hole, rock-debris, or water-spill.",
            400,
        )

    image_ref = data.get("imageReference")
    image_b64 = data.get("imageDataUrl")
    if image_b64 and not image_ref:
        try:
            img = vision_cv.decode_image_b64(image_b64)
            image_ref = vision_cv.save_image_file(img, prefix="user", upload_dir=get_uploads_dir())
        except Exception as exc:
            return json_err(f"Could not decode uploaded image: {exc}", 400)

    source = data.get("source", "User Report")
    if source not in ("AI Detection", "User Report"):
        source = "User Report"

    try:
        confidence = float(data.get("confidence", 1.0 if source == "User Report" else 0.5))
    except (TypeError, ValueError):
        return json_err("confidence must be a float.", 400)

    try:
        obs = db.create_or_merge_observation(
            obstacle_type=obstacle_type,
            description=str(data.get("description", ""))[:400],
            image_reference=image_ref,
            location=str(data.get("location", "Unknown Location"))[:150],
            route_segment_id=data.get("routeSegmentId") or data.get("route_segment_id") or None,
            confidence=confidence,
            reported_by=reported_by,
            source=source,
            nav_mode="blind",
            model_used=data.get("modelUsed", "Human Report" if source == "User Report" else "CV Prototype"),
            change_type=data.get("changeType", "user_submission" if source == "User Report" else "new_obstacle"),
            notes=str(data.get("notes", ""))[:300],
        )
        return JSONResponse({"ok": True, "observation": obs, "campus": db.get_campus_payload()}, status_code=201)
    except ValueError as exc:
        return json_err(str(exc), 400)


async def api_patch_observation(request: Request) -> JSONResponse:
    user, err = _enforce_roles(request, ("facility_staff", "admin"), action_label="REVIEW_BLIND_OBSERVATION")
    if err:
        return err
    obs_id = request.path_params["observation_id"]
    data, jerr = await _parse_json_body(request)
    if jerr:
        return jerr
    try:
        updated = db.admin_update_observation(
            obs_id,
            action=data.get("action"),
            obstacle_type=data.get("obstacleType"),
            description=data.get("description"),
            location=data.get("location"),
            route_segment_id=data.get("routeSegmentId"),
            verified_by=user.get("displayName") or user.get("username") or "Campus Admin",
            block_route=data.get("blockRoute"),
            notes=data.get("notes"),
        )
        db.write_audit_log(
            user=user,
            action=f"BLIND_OBS_{(data.get('action') or 'UPDATE').upper()}",
            target_type="observation",
            target_id=obs_id,
            details={"action": data.get("action"), "segment": updated.get("route_segment_id")},
            ip_address=_client_ip(request),
            status_code=200,
        )
        return JSONResponse({"ok": True, "observation": updated, "campus": db.get_campus_payload()})
    except ValueError as exc:
        return json_err(str(exc), 400)


async def api_create_assistance(request: Request) -> JSONResponse:
    data, jerr = await _parse_json_body(request)
    if jerr:
        return jerr
    req = db.create_assistance_request(
        module=str(data.get("module", "blind"))[:30],
        location=str(data.get("location", "Unknown Campus Location"))[:150],
        route_segment_id=data.get("routeSegmentId") or None,
        reason=str(data.get("reason", "User requested immediate mobility or navigation assistance."))[:300],
    )
    return JSONResponse({"ok": True, "request": req}, status_code=201)


async def api_list_assistance(request: Request) -> JSONResponse:
    user, err = _enforce_roles(request, ("facility_staff", "admin"), action_label="LIST_ASSISTANCE")
    if err:
        return err
    return JSONResponse({"ok": True, "requests": db.list_assistance_requests()})


async def api_patch_assistance(request: Request) -> JSONResponse:
    user, err = _enforce_roles(request, ("facility_staff", "admin"), action_label="UPDATE_ASSISTANCE")
    if err:
        return err
    req_id = request.path_params["request_id"]
    data, jerr = await _parse_json_body(request)
    if jerr:
        return jerr
    status = str(data.get("status", "Dispatched"))[:30]
    handled_by = user.get("displayName") or user.get("username") or "Campus Security"
    with db.get_connection() as conn:
        conn.execute(
            "UPDATE assistance_requests SET status = ?, handled_by = ? WHERE request_id = ?",
            (status, handled_by, req_id),
        )
        row = conn.execute("SELECT * FROM assistance_requests WHERE request_id = ?", (req_id,)).fetchone()
        if not row:
            return json_err("Assistance request not found.", 404)
        return JSONResponse({"ok": True, "request": dict(row)})


async def api_serve_upload(request: Request):
    filename = Path(request.path_params["filename"]).name
    uploads_root = get_uploads_dir().resolve()
    file_path = (uploads_root / filename).resolve()
    if file_path.parent != uploads_root or not file_path.is_file():
        return json_err("Uploaded image not found.", 404)
    return FileResponse(str(file_path), media_type="image/jpeg")


@contextlib.asynccontextmanager
async def lifespan(_app: Starlette):
    db.init_db()
    get_uploads_dir()

    async def expiry_loop():
        while True:
            await asyncio.sleep(300)
            try:
                expired = db.expire_stale_barriers()
                if expired:
                    await _broadcast_staff_event({"type": "barriers_expired", "expired": expired})
            except Exception:
                pass

    task = asyncio.create_task(expiry_loop())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


# ============================================================
# MAP EDITOR ENDPOINTS (Add / Update / Delete Landmarks & Paths)
# ============================================================

async def api_upsert_node(request: Request) -> JSONResponse:
    user, err = _require_map_auth(request, "UPSERT_NODE")
    if err:
        return err
    data, jerr = await _parse_json_body(request)
    if jerr:
        return jerr
    try:
        res = db.upsert_node(
            node_id=str(data.get("id") or ""),
            name=str(data.get("name") or ""),
            floor=int(data.get("floor") or 0),
            x=float(data.get("x") or 200),
            y=float(data.get("y") or 200),
            node_type=str(data.get("type") or "room"),
            emoji=str(data.get("emoji") or "📍"),
            accessible_notes=str(data.get("accessibleNotes") or ""),
            building_id=data.get("buildingId") or None,
        )
        db.write_audit_log(
            user=user,
            action=f"MAP_NODE_{res['action'].upper()}",
            target_type="node",
            target_id=res["id"],
            details={"name": data.get("name"), "floor": data.get("floor"), "type": data.get("type")},
            ip_address=_client_ip(request),
            status_code=200,
        )
        return JSONResponse({"ok": True, **res, "campus": db.get_campus_payload()})
    except (ValueError, TypeError) as exc:
        return json_err(str(exc), 400)


async def api_delete_node(request: Request) -> JSONResponse:
    user, err = _require_map_auth(request, "DELETE_NODE")
    if err:
        return err
    node_id = request.path_params["node_id"]
    deleted = db.delete_node(node_id)
    if not deleted:
        return json_err(f"Landmark '{node_id}' not found.", 404)
    db.write_audit_log(
        user=user,
        action="MAP_NODE_DELETED",
        target_type="node",
        target_id=node_id,
        ip_address=_client_ip(request),
        status_code=200,
    )
    return JSONResponse({"ok": True, "deleted": node_id, "campus": db.get_campus_payload()})


async def api_upsert_edge(request: Request) -> JSONResponse:
    user, err = _require_map_auth(request, "UPSERT_EDGE")
    if err:
        return err
    data, jerr = await _parse_json_body(request)
    if jerr:
        return jerr
    try:
        res = db.upsert_edge(
            edge_id=str(data.get("id") or ""),
            from_node=str(data.get("from") or ""),
            to_node=str(data.get("to") or ""),
            edge_type=str(data.get("type") or "corridor"),
            distance=float(data.get("distance") or 10),
            slope=float(data.get("slope") or 0),
            width=float(data.get("width") or 150),
            step_free=bool(data.get("stepFree", True)),
            label=str(data.get("label") or ""),
            tactile_guidance=str(data.get("tactileGuidance") or ""),
            hazard_note=str(data.get("hazardNote") or ""),
        )
        db.write_audit_log(
            user=user,
            action=f"MAP_EDGE_{res['action'].upper()}",
            target_type="edge",
            target_id=res["id"],
            details={"from": data.get("from"), "to": data.get("to"), "type": data.get("type"), "distance": data.get("distance")},
            ip_address=_client_ip(request),
            status_code=200,
        )
        return JSONResponse({"ok": True, **res, "campus": db.get_campus_payload()})
    except (ValueError, TypeError) as exc:
        return json_err(str(exc), 400)


async def api_delete_edge(request: Request) -> JSONResponse:
    user, err = _require_map_auth(request, "DELETE_EDGE")
    if err:
        return err
    edge_id = request.path_params["edge_id"]
    deleted = db.delete_edge(edge_id)
    if not deleted:
        return json_err(f"Path '{edge_id}' not found.", 404)
    db.write_audit_log(
        user=user,
        action="MAP_EDGE_DELETED",
        target_type="edge",
        target_id=edge_id,
        ip_address=_client_ip(request),
        status_code=200,
    )
    return JSONResponse({"ok": True, "deleted": edge_id, "campus": db.get_campus_payload()})


# ============================================================
# MULTI-MAP ENDPOINTS ("Add Map", Switch Active Map, Delete Map)
# ============================================================

async def api_list_maps(request: Request) -> JSONResponse:
    return JSONResponse({"ok": True, **db.list_maps()})


async def api_create_map(request: Request) -> JSONResponse:
    user, err = _require_map_auth(request, "CREATE_MAP")
    if err:
        return err
    data, jerr = await _parse_json_body(request)
    if jerr:
        return jerr
    try:
        res = db.create_map(
            map_id=str(data.get("id") or data.get("name") or ""),
            name=str(data.get("name") or ""),
            description=str(data.get("description") or ""),
            template=str(data.get("template") or "blank"),
            activate=bool(data.get("activate", True)),
            created_by=user.get("username") or "admin",
        )
        db.write_audit_log(
            user=user,
            action="MAP_CREATED",
            target_type="map",
            target_id=res["id"],
            details={"name": res["name"], "template": data.get("template", "blank"), "activated": res["activated"]},
            ip_address=_client_ip(request),
            status_code=200,
        )
        return JSONResponse({"ok": True, **res, "campus": db.get_campus_payload()})
    except (ValueError, TypeError) as exc:
        return json_err(str(exc), 400)


async def api_activate_map(request: Request) -> JSONResponse:
    user, err = _require_map_auth(request, "ACTIVATE_MAP")
    if err:
        return err
    map_id = request.path_params["map_id"]
    try:
        res = db.activate_map(map_id)
        db.write_audit_log(
            user=user,
            action="MAP_ACTIVATED",
            target_type="map",
            target_id=map_id,
            details={"name": res["name"]},
            ip_address=_client_ip(request),
            status_code=200,
        )
        return JSONResponse({"ok": True, **res, "campus": db.get_campus_payload()})
    except ValueError as exc:
        return json_err(str(exc), 404)


async def api_delete_map(request: Request) -> JSONResponse:
    user, err = _require_map_auth(request, "DELETE_MAP")
    if err:
        return err
    map_id = request.path_params["map_id"]
    try:
        deleted = db.delete_map(map_id)
    except ValueError as exc:
        return json_err(str(exc), 400)
    if not deleted:
        return json_err(f"Map '{map_id}' not found.", 404)
    db.write_audit_log(
        user=user,
        action="MAP_DELETED",
        target_type="map",
        target_id=map_id,
        ip_address=_client_ip(request),
        status_code=200,
    )
    return JSONResponse({"ok": True, "deleted": map_id, "campus": db.get_campus_payload()})


db.init_db()
get_uploads_dir()

routes = [
    Route("/api/health", api_health, methods=["GET"]),
    Route("/api/auth/login", api_auth_login, methods=["POST"]),
    Route("/api/auth/logout", api_auth_logout, methods=["POST"]),
    Route("/api/auth/me", api_auth_me, methods=["GET"]),
    Route("/api/auth/admin-first-time-setup", api_admin_first_time_setup, methods=["POST"]),
    Route("/api/auth/change-password", api_change_password, methods=["POST"]),
    Route("/api/maps/verify-key", api_verify_map_key, methods=["POST"]),
    Route("/api/maps", api_list_maps, methods=["GET"]),
    Route("/api/maps", api_create_map, methods=["POST"]),
    Route("/api/maps/{map_id}/activate", api_activate_map, methods=["POST"]),
    Route("/api/maps/{map_id}", api_delete_map, methods=["DELETE"]),
    Route("/api/audit-logs", api_list_audit_logs, methods=["GET"]),

    Route("/api/campus", api_get_campus, methods=["GET"]),
    Route("/api/buildings", api_list_buildings, methods=["GET"]),
    Route("/api/buildings/{building_id}/audit/{item_number:int}", api_update_building_audit, methods=["PUT"]),
    Route("/api/analytics", api_get_analytics, methods=["GET"]),
    Route("/api/audit-report.pdf", api_export_audit_pdf, methods=["GET"]),
    Route("/api/route", api_compute_route, methods=["GET", "POST"]),

    Route("/api/barriers/report", api_report_wheelchair_barrier, methods=["POST"]),
    Route("/api/barriers/expire-sweep", api_expire_sweep, methods=["POST"]),
    Route("/api/barriers/{barrier_id:int}/confirm", api_confirm_barrier, methods=["POST"]),
    Route("/api/barriers/{barrier_id:int}/verify", api_verify_barrier, methods=["PATCH"]),
    Route("/api/barriers", api_add_barrier, methods=["POST"]),
    Route("/api/barriers/{edge_id}", api_delete_barrier, methods=["DELETE"]),

    Route("/api/notifications", api_list_notifications, methods=["GET"]),
    Route("/api/notifications/{notification_id}/ack", api_ack_notification, methods=["PATCH"]),
    WebSocketRoute("/ws/notifications", ws_notifications),

    Route("/api/demo/{scenario}", api_run_demo, methods=["POST"]),
    Route("/api/nodes", api_upsert_node, methods=["POST"]),
    Route("/api/nodes/{node_id}", api_delete_node, methods=["DELETE"]),
    Route("/api/edges", api_upsert_edge, methods=["POST"]),
    Route("/api/edges/{edge_id}", api_update_edge, methods=["PATCH"]),
    Route("/api/edges/{edge_id}", api_delete_edge, methods=["DELETE"]),
    Route("/api/vision/analyze", api_vision_analyze, methods=["POST"]),
    Route("/api/observations", api_list_observations, methods=["GET"]),
    Route("/api/observations", api_create_observation, methods=["POST"]),
    Route("/api/observations/{observation_id}", api_patch_observation, methods=["PATCH"]),
    Route("/api/assistance", api_create_assistance, methods=["POST"]),
    Route("/api/assistance", api_list_assistance, methods=["GET"]),
    Route("/api/assistance/{request_id}", api_patch_assistance, methods=["PATCH"]),
    Route("/uploads/{filename}", api_serve_upload, methods=["GET"]),
    Mount("/", app=StaticFiles(directory=str(BASE_DIR), html=True), name="static"),
]


class SecurityAndCacheMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        try:
            response = await call_next(request)
        except Exception:
            return json_err("An unexpected internal error occurred.", status_code=500)
        path = request.url.path.lower()
        if path == "/" or path.endswith((".html", ".js", ".css")):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers.setdefault("Pragma", "no-cache")
            response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(self)")
        return response


app = Starlette(debug=False, routes=routes, lifespan=lifespan)
app.add_middleware(SecurityAndCacheMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _bind_listen_sockets(host: str, port: int) -> List[socket.socket]:
    sockets: List[socket.socket] = []
    if host in ("0.0.0.0", "::", ""):
        s4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s4.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s4.bind(("0.0.0.0", port))
        sockets.append(s4)
        try:
            s6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            s6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            s6.bind(("::", port))
            sockets.append(s6)
        except OSError:
            pass
    else:
        fam = socket.AF_INET6 if ":" in host else socket.AF_INET
        s = socket.socket(fam, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, port))
        sockets.append(s)
    return sockets


def main():
    port = int(os.environ.get("PORT", "8080"))
    host = os.environ.get("HOST", "0.0.0.0")
    listen_sockets = _bind_listen_sockets(host, port)
    print(f"AccessRoute Phase-2 server starting on http://{host}:{port} (IPv4 + IPv6 dual-bind)")
    cfg = uvicorn.Config(app, host=host, port=port, log_level="info")
    srv = uvicorn.Server(cfg)
    asyncio.run(srv.serve(sockets=listen_sockets))


if __name__ == "__main__":
    main()
