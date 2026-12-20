"""
AccessRoute VisionRoute Computer Vision & Environmental Change Detection Engine
Uses NumPy + SciPy + Pillow deterministic computer vision algorithms on real
camera frames, optionally fused with browser TensorFlow.js COCO-SSD detections.

SAFETY POLICY:
- Uses calibrated confidence thresholds and explicit uncertainty labels for
  hard-to-detect surface hazards (water spills, pits/holes, unclear visibility).
- Never estimates exact metric distance or issues blind left/right turn directives
  from monocular imagery alone.
- All AI detections enter SQLite as 'Pending Verification' observations only.
"""

from __future__ import annotations

import base64
import io
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image
from scipy import ndimage

import db

UPLOADS_DIR = Path(__file__).resolve().parent / "uploads"

CATEGORY_META: Dict[str, Dict[str, Any]] = {
    "person": {
        "label": "Person Ahead",
        "urgency": "high",
        "min_conf": 0.50,
        "voice": "There is a person approaching or directly ahead. Please slow down.",
    },
    "vehicle-bicycle": {
        "label": "Vehicle / Bicycle",
        "urgency": "critical",
        "min_conf": 0.50,
        "voice": "Warning! A bicycle or vehicle is detected ahead. Please stop immediately.",
    },
    "pole-pillar": {
        "label": "Pole / Pillar",
        "urgency": "high",
        "min_conf": 0.54,
        "voice": "Warning! A vertical pole or pillar is in your forward path. Please pause.",
    },
    "wall-door": {
        "label": "Wall / Closed Door",
        "urgency": "high",
        "min_conf": 0.55,
        "voice": "Wall or closed door detected directly ahead. Please stop and check with your cane.",
    },
    "construction": {
        "label": "Construction Material / Barrier",
        "urgency": "critical",
        "min_conf": 0.50,
        "voice": "A construction barrier or safety cone is blocking this pathway. Please stop.",
    },
    "floor-object-bag": {
        "label": "Bag / Floor Object",
        "urgency": "high",
        "min_conf": 0.52,
        "voice": "Caution! An object or bag is detected on the floor ahead. Please stop and check carefully.",
    },
    "pit-hole": {
        "label": "Possible Pit / Hole (Uncertain)",
        "urgency": "critical",
        "min_conf": 0.45,
        "voice": "Possible uneven surface, pit, or dark drop-off ahead. Stop and probe carefully.",
    },
    "rock-debris": {
        "label": "Rock / Stones on Floor",
        "urgency": "critical",
        "min_conf": 0.48,
        "voice": "Warning! A rock or stony debris is on the floor ahead. Please stop and step carefully.",
    },
    "stairs-steps": {
        "label": "Stairs / Steps",
        "urgency": "critical",
        "min_conf": 0.52,
        "voice": "Stairs or steps detected ahead. Please stop and locate the handrail.",
    },
    "water-spill": {
        "label": "Possible Water / Liquid Spill (Uncertain)",
        "urgency": "critical",
        "min_conf": 0.45,
        "voice": "Possible water spill detected ahead. Please stop and assess carefully.",
    },
    "blocked-pathway": {
        "label": "Blocked / Obstructed Pathway",
        "urgency": "critical",
        "min_conf": 0.52,
        "voice": "Warning! This pathway appears blocked ahead. Please stop and wait or request assistance.",
    },
}

# Only floor pit, rock, and liquid spills create Blind Navigation Admin reports;
# vertical poles, people, doors, bags, stairs, etc. warn the user locally ONLY.
REPORTABLE_CATEGORIES = {"pit-hole", "rock-debris", "water-spill"}
WARN_ONLY_CATEGORIES = set(CATEGORY_META.keys()) - REPORTABLE_CATEGORIES

# Mapping from COCO-SSD labels (when browser TF.js runs) to AccessRoute hazard categories
COCO_TO_HAZARD: Dict[str, str] = {
    "person": "person",
    "bicycle": "vehicle-bicycle",
    "motorcycle": "vehicle-bicycle",
    "car": "vehicle-bicycle",
    "bus": "vehicle-bicycle",
    "truck": "vehicle-bicycle",
    "backpack": "floor-object-bag",
    "handbag": "floor-object-bag",
    "suitcase": "floor-object-bag",
    "bottle": "floor-object-bag",
    "chair": "floor-object-bag",
    "bench": "blocked-pathway",
    "potted plant": "pole-pillar",
    "fire hydrant": "pole-pillar",
    "parking meter": "pole-pillar",
    "stop sign": "pole-pillar",
    "traffic light": "pole-pillar",
    "umbrella": "floor-object-bag",
    "dog": "floor-object-bag",
}


def decode_image_b64(image_b64: str) -> Image.Image:
    if "," in image_b64:
        image_b64 = image_b64.split(",", 1)[1]
    raw = base64.b64decode(image_b64)
    return Image.open(io.BytesIO(raw)).convert("RGB")


def save_image_file(img: Image.Image, prefix: str = "obs", upload_dir: Optional[Path] = None) -> str:
    target_dir = upload_dir or UPLOADS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{prefix}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}.jpg"
    fpath = target_dir / fname
    img_copy = img.copy()
    img_copy.thumbnail((640, 480))
    img_copy.save(fpath, format="JPEG", quality=82)
    return f"/uploads/{fname}"


def _rgb_to_hsv_np(arr: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Fast vectorized RGB [0..255] -> HSV (H in 0..360, S in 0..1, V in 0..1)."""
    rgb = arr.astype(np.float32) / 255.0
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    df = mx - mn

    h = np.zeros_like(mx)
    mask_nonzero = df > 1e-6
    r_m = mask_nonzero & (mx == r)
    g_m = mask_nonzero & (mx == g)
    b_m = mask_nonzero & (mx == b)

    h[r_m] = (60.0 * ((g[r_m] - b[r_m]) / df[r_m]) + 360.0) % 360.0
    h[g_m] = (60.0 * ((b[g_m] - r[g_m]) / df[g_m]) + 120.0) % 360.0
    h[b_m] = (60.0 * ((r[b_m] - g[b_m]) / df[b_m]) + 240.0) % 360.0

    s = np.where(mx > 1e-6, df / np.maximum(mx, 1e-6), 0.0)
    v = mx
    return h, s, v


def _region_path_relevance(bbox_norm: Tuple[float, float, float, float]) -> Dict[str, Any]:
    """
    bbox_norm = (x, y, w, h) normalized [0..1].
    Forward Walking Corridor ROI spans central horizontal [0.18..0.82], lower vertical [0.40..0.98].
    """
    x, y, w, h = bbox_norm
    cx = x + w / 2.0
    bottom = y + h
    x1, y1, x2, y2 = x, y, x + w, bottom

    ix1, iy1 = max(x1, 0.18), max(y1, 0.40)
    ix2, iy2 = min(x2, 0.82), min(y2, 0.98)
    inter_area = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    box_area = max(1e-5, w * h)
    corridor_overlap = inter_area / box_area

    center_aligned = 0.20 <= cx <= 0.80
    in_path = (corridor_overlap > 0.25) or (center_aligned and bottom >= 0.45)

    if bottom >= 0.78 or box_area >= 0.22:
        proximity = "near_path"
    elif bottom >= 0.56 or box_area >= 0.08:
        proximity = "mid_path"
    else:
        proximity = "ahead_far"

    zone = "center" if 0.34 <= cx <= 0.66 else ("left-margin" if cx < 0.34 else "right-margin")

    # Approximate monocular scale/ground-plane heuristic in meters (not hardware metric depth)
    floor_ratio = max(0.05, min(1.0, (bottom - 0.38) / 0.60))
    size_factor = max(0.15, min(1.0, max(h, w) / 0.70))
    raw_dist = (4.2 * (1.0 - 0.72 * floor_ratio)) * (1.15 - 0.35 * size_factor)
    approx_distance_m = round(max(0.5, min(4.5, raw_dist)) * 2.0) / 2.0
    is_nearby = bool(in_path and approx_distance_m <= 2.5)

    return {
        "in_walking_path": bool(in_path),
        "proximity": proximity,
        "zone": zone,
        "corridor_overlap": round(float(corridor_overlap), 3),
        "approx_distance_m": float(approx_distance_m),
        "is_nearby": is_nearby,
    }


def _estimate_avoidance_side(top: Dict[str, Any], all_detections: List[Dict[str, Any]]) -> str:
    """
    Determines whether left or right side of frame has visibly freer lateral clearance
    to pass beside a nearby obstacle or pole. Returns 'left', 'right', or 'none'.
    """
    cat = top.get("category", "")
    # Never instruct blind lateral stepping around stairs or full-width blockages
    if cat in ("stairs-steps", "blocked-pathway"):
        return "none"
    bx, _by, bw, _bh = top.get("bbox", [0.25, 0.3, 0.5, 0.4])
    if bw > 0.76:
        return "none"

    left_margin = float(bx)
    right_margin = max(0.0, 1.0 - float(bx + bw))
    if left_margin < 0.14 and right_margin < 0.14:
        return "none"

    # Check if secondary detections block left or right lane
    left_blocked = any(
        d is not top and d.get("bbox", [0.5])[0] < 0.36
        for d in all_detections
    )
    right_blocked = any(
        d is not top and (d.get("bbox", [0.5])[0] + d.get("bbox", [0, 0, 0.2])[2]) > 0.64
        for d in all_detections
    )
    if left_blocked and right_blocked:
        return "none"
    if left_blocked and right_margin >= 0.14:
        return "right"
    if right_blocked and left_margin >= 0.14:
        return "left"

    if left_margin > right_margin + 0.04:
        return "left"
    if right_margin >= 0.14:
        return "right"
    return "left" if left_margin >= 0.14 else "none"


def _detect_construction(h: np.ndarray, s: np.ndarray, v: np.ndarray) -> List[Dict[str, Any]]:
    """Detect safety-orange / amber construction barriers & cones via HSV morphology."""
    H_img, W_img = h.shape
    mask = ((h >= 6.0) & (h <= 38.0) & (s >= 0.48) & (v >= 0.35))
    mask = ndimage.binary_closing(mask, structure=np.ones((5, 5)))
    mask = ndimage.binary_opening(mask, structure=np.ones((3, 3)))
    labeled, n_comp = ndimage.label(mask)
    detections: List[Dict[str, Any]] = []
    img_area = float(H_img * W_img)
    for idx in range(1, n_comp + 1):
        ys, xs = np.where(labeled == idx)
        area = len(xs) / img_area
        if area < 0.025:
            continue
        x0, x1 = xs.min() / W_img, (xs.max() + 1) / W_img
        y0, y1 = ys.min() / H_img, (ys.max() + 1) / H_img
        if y1 < 0.35:
            continue
        conf = min(0.89, 0.52 + area * 1.9)
        rel = _region_path_relevance((x0, y0, x1 - x0, y1 - y0))
        detections.append({
            "category": "construction",
            "label": CATEGORY_META["construction"]["label"],
            "confidence": round(conf, 3),
            "bbox": [round(x0, 3), round(y0, 3), round(x1 - x0, 3), round(y1 - y0, 3)],
            "detector": "python_hsv_construction",
            "uncertain": False,
            **rel,
        })
    return detections


def _detect_stairs(gray: np.ndarray, gy: np.ndarray, gx: np.ndarray) -> List[Dict[str, Any]]:
    """
    Detect periodic parallel horizontal step edges across central walking zone.
    Stairs produce stacked horizontal edge rows stronger than vertical edges.
    """
    H, W = gray.shape
    y_start, y_end = int(H * 0.25), int(H * 0.92)
    x_start, x_end = int(W * 0.20), int(W * 0.80)
    roi_gy = np.abs(gy[y_start:y_end, x_start:x_end])
    roi_gx = np.abs(gx[y_start:y_end, x_start:x_end])

    row_energy = roi_gy.mean(axis=1)
    mean_v_energy = float(roi_gx.mean()) + 1e-6
    h_to_v_ratio = float(row_energy.mean()) / mean_v_energy

    if h_to_v_ratio < 1.25 or float(row_energy.max()) < 16.0:
        return []

    thresh = max(14.0, float(np.percentile(row_energy, 75)))
    peaks, _ = _find_1d_peaks(row_energy, height=thresh, distance=max(5, H // 45))
    if len(peaks) < 4:
        return []

    spacings = np.diff(peaks)
    if len(spacings) < 3:
        return []
    spacing_cv = float(np.std(spacings)) / max(1.0, float(np.mean(spacings)))
    if spacing_cv > 0.55:
        return []

    y0 = (y_start + int(peaks[0])) / H
    y1 = min(0.95, (y_start + int(peaks[-1]) + 8) / H)
    conf = min(0.86, 0.48 + 0.05 * min(len(peaks), 8) + (0.12 if h_to_v_ratio > 1.8 else 0.04))
    bbox = (0.20, y0, 0.60, max(0.15, y1 - y0))
    rel = _region_path_relevance(bbox)
    return [{
        "category": "stairs-steps",
        "label": CATEGORY_META["stairs-steps"]["label"],
        "confidence": round(conf, 3),
        "bbox": [round(v, 3) for v in bbox],
        "detector": "python_horizontal_step_periodicity",
        "uncertain": False,
        "detail": f"{len(peaks)} parallel horizontal step lines detected (CV={spacing_cv:.2f})",
        **rel,
    }]


def _find_1d_peaks(arr: np.ndarray, height: float, distance: int) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Lightweight peak finder using NumPy without requiring newer scipy versions."""
    candidates = [
        i for i in range(1, len(arr) - 1)
        if arr[i] >= height and arr[i] >= arr[i - 1] and arr[i] > arr[i + 1]
    ]
    selected: List[int] = []
    for idx in sorted(candidates, key=lambda i: arr[i], reverse=True):
        if all(abs(idx - s) >= distance for s in selected):
            selected.append(idx)
    selected.sort()
    return np.array(selected, dtype=int), {}


def _detect_water_spill(gray: np.ndarray, s: np.ndarray, v: np.ndarray, gy: np.ndarray, gx: np.ndarray) -> List[Dict[str, Any]]:
    """
    Detect possible specular puddle / wet sheen reflections in the lower floor zone.
    ALWAYS marks detection as uncertain ('Possible water or liquid spill').
    """
    H, W = gray.shape
    y0_px = int(H * 0.50)
    floor_v = v[y0_px:, :]
    floor_s = s[y0_px:, :]
    floor_grad = np.hypot(gx[y0_px:, :], gy[y0_px:, :])
    local_grad = ndimage.uniform_filter(floor_grad, size=7)
    floor_median = float(np.median(floor_v))

    # Glossy wet patch: visibly brighter OR reflection highlight with smoother interior texture
    spec_mask = (
        ((floor_v > max(0.76, floor_median + 0.18)) & (floor_s < 0.28) & (local_grad < 22.0))
        | ((floor_v > 0.88) & (floor_s < 0.22) & (local_grad < 28.0))
    )
    spec_mask = ndimage.binary_closing(spec_mask, structure=np.ones((5, 7)))
    spec_mask = ndimage.binary_opening(spec_mask, structure=np.ones((3, 5)))
    labeled, n_comp = ndimage.label(spec_mask)
    detections: List[Dict[str, Any]] = []
    floor_area = float((H - y0_px) * W)

    for idx in range(1, n_comp + 1):
        ys, xs = np.where(labeled == idx)
        area = len(xs) / floor_area
        if area < 0.018 or area > 0.55:
            continue
        bx0, bx1 = xs.min() / W, (xs.max() + 1) / W
        by0 = (y0_px + ys.min()) / H
        by1 = (y0_px + ys.max() + 1) / H
        aspect = (bx1 - bx0) / max(0.01, by1 - by0)
        if aspect < 0.45:
            continue
        conf = min(0.71, 0.46 + area * 1.4)
        bbox = (bx0, by0, bx1 - bx0, by1 - by0)
        rel = _region_path_relevance(bbox)
        if not rel["in_walking_path"]:
            continue
        detections.append({
            "category": "water-spill",
            "label": CATEGORY_META["water-spill"]["label"],
            "confidence": round(conf, 3),
            "bbox": [round(val, 3) for val in bbox],
            "detector": "python_specular_sheen_heuristic",
            "uncertain": True,
            "detail": "Surface reflection/sheen detected on floor; visually ambiguous between spill, glare, or tile polish.",
            **rel,
        })
    return detections


def _detect_pit_hole(gray: np.ndarray, gy: np.ndarray, gx: np.ndarray) -> List[Dict[str, Any]]:
    """
    Detect localized very dark depression regions inside a brighter floor ROI.
    Marked explicitly as visually uncertain (could also be heavy shadow or black mat).
    """
    H, W = gray.shape
    y0_px = int(H * 0.52)
    roi = gray[y0_px:, :]
    floor_med = float(np.median(roi))
    if floor_med < 58.0:
        return []

    dark_mask = roi < min(50.0, floor_med * 0.36)
    dark_mask = ndimage.binary_closing(dark_mask, structure=np.ones((5, 5)))
    dark_mask = ndimage.binary_opening(dark_mask, structure=np.ones((4, 4)))
    labeled, n_comp = ndimage.label(dark_mask)
    detections: List[Dict[str, Any]] = []
    roi_area = float((H - y0_px) * W)

    for idx in range(1, n_comp + 1):
        ys, xs = np.where(labeled == idx)
        area = len(xs) / roi_area
        if area < 0.02 or area > 0.38:
            continue
        bx0, bx1 = xs.min() / W, (xs.max() + 1) / W
        by0 = (y0_px + ys.min()) / H
        by1 = (y0_px + ys.max() + 1) / H
        # Exclude edge-touching shadows spanning bottom full width
        if (bx1 - bx0) > 0.85:
            continue
        conf = min(0.68, 0.45 + (floor_med - float(roi[ys, xs].mean())) / 260.0)
        bbox = (bx0, by0, bx1 - bx0, by1 - by0)
        rel = _region_path_relevance(bbox)
        if not rel["in_walking_path"]:
            continue
        detections.append({
            "category": "pit-hole",
            "label": CATEGORY_META["pit-hole"]["label"],
            "confidence": round(conf, 3),
            "bbox": [round(val, 3) for val in bbox],
            "detector": "python_dark_cavity_heuristic",
            "uncertain": True,
            "detail": "Localized dark floor patch detected; verify with white cane before stepping.",
            **rel,
        })
    return detections


def _detect_rock(
    arr: np.ndarray,
    gray: np.ndarray,
    s: np.ndarray,
    v: np.ndarray,
    gx: np.ndarray,
    gy: np.ndarray,
) -> List[Dict[str, Any]]:
    """
    Detects jagged / faceted rocky stones or stony debris resting on the lower walking floor.
    Distinguishes low-saturation textured rocks from smooth bright spills, uniform dark pits,
    and brightly saturated luggage/cones.
    """
    H, W = gray.shape
    baseline_l = arr[int(H * 0.80):, :int(W * 0.18)].reshape(-1, 3)
    baseline_r = arr[int(H * 0.80):, int(W * 0.82):].reshape(-1, 3)
    floor_rgb = np.median(np.vstack([baseline_l, baseline_r]).astype(np.float32), axis=0)

    y0_px, y1_px = int(H * 0.48), int(H * 0.96)
    x0_px, x1_px = int(W * 0.12), int(W * 0.88)
    roi_rgb = arr[y0_px:y1_px, x0_px:x1_px].astype(np.float32)
    roi_gray = gray[y0_px:y1_px, x0_px:x1_px]
    roi_s = s[y0_px:y1_px, x0_px:x1_px]
    roi_v = v[y0_px:y1_px, x0_px:x1_px]
    roi_grad = np.hypot(gx[y0_px:y1_px, x0_px:x1_px], gy[y0_px:y1_px, x0_px:x1_px])

    color_dist = np.linalg.norm(roi_rgb - floor_rgb, axis=2)
    cand_mask = (color_dist > 28.0) & (roi_s < 0.44) & (roi_gray >= 42.0) & (roi_v < 0.78)
    cand_mask = ndimage.binary_closing(cand_mask, structure=np.ones((5, 5)))
    cand_mask = ndimage.binary_opening(cand_mask, structure=np.ones((4, 4)))

    labeled, n_comp = ndimage.label(cand_mask)
    roi_h, roi_w = cand_mask.shape
    roi_area = float(roi_h * roi_w)
    detections: List[Dict[str, Any]] = []

    for idx in range(1, n_comp + 1):
        comp = labeled == idx
        ys, xs = np.where(comp)
        area = len(xs) / roi_area
        if area < 0.015 or area > 0.34:
            continue

        bx0 = (x0_px + xs.min()) / float(W)
        bx1 = (x0_px + xs.max() + 1) / float(W)
        by0 = (y0_px + ys.min()) / float(H)
        by1 = (y0_px + ys.max() + 1) / float(H)
        bw, bh = bx1 - bx0, by1 - by0
        if bw > 0.58 or by1 < 0.54:
            continue

        mean_sat = float(roi_s[ys, xs].mean())
        mean_luma = float(roi_gray[ys, xs].mean())
        mean_dist = float(color_dist[ys, xs].mean())
        if mean_sat > 0.40 or mean_luma < 48.0 or mean_luma > 205.0 or mean_dist < 30.0:
            continue

        # Require rocky internal surface texture / facet variation (not smooth uniform mat or flat tile)
        interior = ndimage.binary_erosion(comp, structure=np.ones((3, 3)))
        if int(interior.sum()) >= 25:
            gray_std = float(roi_gray[interior].std())
            grad_mean = float(roi_grad[interior].mean())
        else:
            gray_std = float(roi_gray[comp].std())
            grad_mean = float(roi_grad[comp].mean())

        if gray_std < 7.0 and grad_mean < 6.5:
            continue

        bbox = (bx0, by0, bw, bh)
        rel = _region_path_relevance(bbox)
        if not rel["in_walking_path"]:
            continue

        conf = min(0.84, 0.52 + min(0.18, area * 1.4) + min(0.14, gray_std / 80.0))
        detections.append({
            "category": "rock-debris",
            "label": CATEGORY_META["rock-debris"]["label"],
            "confidence": round(conf, 3),
            "bbox": [round(val, 3) for val in bbox],
            "detector": "python_textured_rock_detector",
            "uncertain": False,
            "detail": f"Faceted floor rock/stone detected (texture std={gray_std:.1f}, mean dist={mean_dist:.0f}).",
            **rel,
        })
    return detections


def _detect_pillars_and_floor_objects(arr: np.ndarray, gray: np.ndarray, gx: np.ndarray, gy: np.ndarray) -> List[Dict[str, Any]]:
    """
    Detects tall vertical structural columns (poles/pillars), central upright pedestrian
    silhouettes (fallback when COCO-SSD neural weights are offline), and distinct
    floor-level foreground objects (bags, boxes) in the walking path.
    """
    H, W = gray.shape
    detections: List[Dict[str, Any]] = []

    # 1. Foreground separation against side floor/wall background strip
    baseline_l = arr[int(H * 0.82):, :int(W * 0.20)].reshape(-1, 3)
    baseline_r = arr[int(H * 0.82):, int(W * 0.80):].reshape(-1, 3)
    floor_sample = np.vstack([baseline_l, baseline_r]).astype(np.float32)
    floor_rgb = np.median(floor_sample, axis=0)

    # Check mid-corridor upright silhouettes (x: 0.22..0.78, y: 0.16..0.92)
    corridor_arr = arr[int(H * 0.16):int(H * 0.92), int(W * 0.22):int(W * 0.78)].astype(np.float32)
    wall_sample = np.vstack([
        arr[int(H * 0.16):int(H * 0.48), :int(W * 0.14)].reshape(-1, 3),
        arr[int(H * 0.16):int(H * 0.48), int(W * 0.86):].reshape(-1, 3),
    ]).astype(np.float32)
    wall_rgb = np.median(wall_sample, axis=0)
    dist_floor = np.linalg.norm(corridor_arr - floor_rgb, axis=2)
    dist_wall = np.linalg.norm(corridor_arr - wall_rgb, axis=2)
    fg_upright = (np.minimum(dist_floor, dist_wall) > 48.0)
    fg_upright = ndimage.binary_closing(fg_upright, structure=np.ones((6, 5)))
    fg_upright = ndimage.binary_opening(fg_upright, structure=np.ones((4, 4)))
    lbl_up, n_up = ndimage.label(fg_upright)
    c_h, c_w = fg_upright.shape
    for idx in range(1, n_up + 1):
        ys, xs = np.where(lbl_up == idx)
        area_frac = len(xs) / float(c_h * c_w)
        if area_frac < 0.04 or area_frac > 0.55:
            continue
        bx0 = 0.22 + (xs.min() / c_w) * 0.56
        bx1 = 0.22 + ((xs.max() + 1) / c_w) * 0.56
        by0 = 0.16 + (ys.min() / c_h) * 0.76
        by1 = 0.16 + ((ys.max() + 1) / c_h) * 0.76
        bw = bx1 - bx0
        bh = by1 - by0
        # Pedestrian/person silhouette morphology: compact human torso/legs aspect (exclude very narrow full-height poles)
        if by0 < 0.45 and by1 > 0.65 and 0.10 <= bw <= 0.42 and 1.35 <= (bh / max(0.01, bw)) <= 6.0:
            # Exclude high-visibility orange construction blobs handled separately
            sub = arr[int(by0 * H):int(by1 * H), int(bx0 * W):int(bx1 * W)]
            r_mean, g_mean, b_mean = sub[..., 0].mean(), sub[..., 1].mean(), sub[..., 2].mean()
            if r_mean > 175 and g_mean > 85 and b_mean < 90:
                continue
            bbox = (bx0, by0, bw, bh)
            rel = _region_path_relevance(bbox)
            conf = min(0.71, 0.54 + area_frac * 0.55)
            detections.append({
                "category": "person",
                "label": CATEGORY_META["person"]["label"] + " (CV silhouette)",
                "confidence": round(conf, 3),
                "bbox": [round(val, 3) for val in bbox],
                "detector": "python_upright_silhouette",
                "uncertain": False,
                **rel,
            })

    # 2. Vertical Pole / Pillar detection via vertical gradient profile across upper-mid height
    mid_gx = np.abs(gx[int(H * 0.15):int(H * 0.85), :])
    col_v_energy = mid_gx.mean(axis=0)
    col_h_energy = np.abs(gy[int(H * 0.15):int(H * 0.85), :]).mean(axis=0) + 1e-6
    strong_cols = (col_v_energy > max(20.0, float(np.percentile(col_v_energy, 88)))) & (col_v_energy / col_h_energy > 1.7)
    labeled_c, n_cols = ndimage.label(strong_cols)
    edge_centers = [int(np.where(labeled_c == i)[0].mean()) for i in range(1, n_cols + 1)]
    used_pairs = set()
    has_person = any(d["category"] == "person" for d in detections)
    if not has_person:
        for i in range(len(edge_centers) - 1):
            if i in used_pairs:
                continue
            span_w = (edge_centers[i + 1] - edge_centers[i]) / float(W)
            if 0.03 <= span_w <= 0.22:
                cx_left = edge_centers[i] / float(W)
                bbox = (max(0.0, cx_left - 0.01), 0.12, span_w + 0.02, 0.74)
                rel = _region_path_relevance(bbox)
                if rel["in_walking_path"]:
                    detections.append({
                        "category": "pole-pillar",
                        "label": CATEGORY_META["pole-pillar"]["label"],
                        "confidence": 0.62,
                        "bbox": [round(val, 3) for val in bbox],
                        "detector": "python_vertical_pillar_edges",
                        "uncertain": False,
                        **rel,
                    })
                    used_pairs.add(i + 1)

    # 3. Floor Object / Bag detection relative to baseline floor strip color
    floor_roi = arr[int(H * 0.48):int(H * 0.94), int(W * 0.15):int(W * 0.85)].astype(np.float32)
    color_dist = np.linalg.norm(floor_roi - floor_rgb, axis=2)
    grad_roi = np.hypot(
        gx[int(H * 0.48):int(H * 0.94), int(W * 0.15):int(W * 0.85)],
        gy[int(H * 0.48):int(H * 0.94), int(W * 0.15):int(W * 0.85)],
    )
    fg = (color_dist > 54.0) & (ndimage.uniform_filter(grad_roi, size=5) > 7.5)
    fg = ndimage.binary_closing(fg, structure=np.ones((5, 5)))
    fg = ndimage.binary_opening(fg, structure=np.ones((4, 4)))
    labeled_fg, n_fg = ndimage.label(fg)
    roi_h, roi_w = fg.shape
    roi_area = float(roi_h * roi_w)

    for idx in range(1, n_fg + 1):
        ys, xs = np.where(labeled_fg == idx)
        area = len(xs) / roi_area
        if area < 0.025 or area > 0.35:
            continue
        bx0 = 0.15 + (xs.min() / roi_w) * 0.70
        bx1 = 0.15 + ((xs.max() + 1) / roi_w) * 0.70
        by0 = 0.48 + (ys.min() / roi_h) * 0.46
        by1 = 0.48 + ((ys.max() + 1) / roi_h) * 0.46
        if (bx1 - bx0) > 0.58:
            continue
        # Only report floor-object if mostly resting on lower floor band (not upper part of upright person)
        if has_person and by0 < 0.58:
            continue
        conf = min(0.76, 0.53 + area * 0.9)
        bbox = (bx0, by0, bx1 - bx0, by1 - by0)
        rel = _region_path_relevance(bbox)
        detections.append({
            "category": "floor-object-bag",
            "label": CATEGORY_META["floor-object-bag"]["label"],
            "confidence": round(conf, 3),
            "bbox": [round(val, 3) for val in bbox],
            "detector": "python_floor_foreground_blob",
            "uncertain": False,
            **rel,
        })

    return detections


def _detect_wall_door_or_blocked(gray: np.ndarray, gx: np.ndarray, gy: np.ndarray) -> List[Dict[str, Any]]:
    """
    Check central mid-to-near corridor for flat close wall/closed door surface
    (very low visual depth gradient across upper-central band surrounded by door-frame lines).
    """
    H, W = gray.shape
    center_patch = gray[int(H * 0.18):int(H * 0.68), int(W * 0.25):int(W * 0.75)]
    center_grad = np.hypot(
        gx[int(H * 0.18):int(H * 0.68), int(W * 0.25):int(W * 0.75)],
        gy[int(H * 0.18):int(H * 0.68), int(W * 0.25):int(W * 0.75)],
    )
    mean_grad = float(center_grad.mean())
    std_luma = float(center_patch.std())
    mean_luma = float(center_patch.mean())

    # Look for strong doorway frame lines around center_patch edges
    left_frame = float(np.abs(gx[int(H * 0.15):int(H * 0.78), int(W * 0.18):int(W * 0.30)]).mean())
    right_frame = float(np.abs(gx[int(H * 0.15):int(H * 0.78), int(W * 0.70):int(W * 0.82)]).mean())
    top_frame = float(np.abs(gy[int(H * 0.10):int(H * 0.25), int(W * 0.25):int(W * 0.75)]).mean())

    if mean_luma > 42.0 and std_luma < 20.0 and mean_grad < 8.5 and (left_frame > 10.0 or right_frame > 10.0 or top_frame > 10.0):
        bbox = (0.20, 0.14, 0.60, 0.65)
        rel = _region_path_relevance(bbox)
        return [{
            "category": "wall-door",
            "label": CATEGORY_META["wall-door"]["label"],
            "confidence": 0.63,
            "bbox": [0.20, 0.14, 0.60, 0.65],
            "detector": "python_door_wall_closure",
            "uncertain": False,
            "detail": "Uniform vertical planar surface / doorway frame closing forward view.",
            **rel,
        }]
    return []


def analyze_frame(
    *,
    image_b64: str,
    location: str = "Unknown Campus Location",
    route_segment_id: Optional[str] = None,
    neural_detections: Optional[List[Dict[str, Any]]] = None,
    is_simulated_feed: bool = False,
    save_snapshot: bool = True,
    upload_dir: Optional[Path] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Analyzes a single video/camera frame, fuses optional neural detections (COCO-SSD)
    with deterministic Python CV detectors, checks path relevance & uncertainty,
    runs Environmental Change Detection against SQLite, and returns structured warnings.
    """
    t0 = time.perf_counter()
    img = decode_image_b64(image_b64)
    # Resize consistently for fast real-time CV processing
    proc = img.resize((320, 240), Image.Resampling.BILINEAR)
    arr = np.asarray(proc, dtype=np.uint8)
    gray = np.dot(arr[..., :3], [0.299, 0.587, 0.114]).astype(np.float32)

    mean_brightness = float(gray.mean())
    lap = ndimage.laplace(gray)
    sharpness = float(lap.var())

    # Illumination / camera obstruction safety check
    if mean_brightness < 20.0 or float(gray.std()) < 8.0:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "status": "unclear",
            "engine": "Python SciPy/NumPy CV" + (" [SIMULATED TEST FEED]" if is_simulated_feed else ""),
            "isSimulated": bool(is_simulated_feed),
            "processingMs": elapsed_ms,
            "meanBrightness": round(mean_brightness, 1),
            "sharpness": round(sharpness, 1),
            "pathClear": False,
            "unclearPath": True,
            "adminReported": False,
            "warnOnly": True,
            "detections": [],
            "primaryWarning": {
                "category": "blocked-pathway",
                "urgency": "critical",
                "confidence": 0.90,
                "voice": "The path ahead is unclear or visibility is too low. Please stop and request assistance.",
                "uncertain": True,
            },
            "environmentalChanges": [],
            "safetyDisclaimer": "Monocular vision cannot determine safe walking clearance in low visibility. Stop immediately.",
        }

    gx = ndimage.sobel(gray, axis=1, mode="nearest") / 4.0
    gy = ndimage.sobel(gray, axis=0, mode="nearest") / 4.0
    h, s, v = _rgb_to_hsv_np(arr)

    raw_detections: List[Dict[str, Any]] = []

    # 1. Include & normalize any COCO-SSD browser detections if provided
    if neural_detections:
        for ndet in neural_detections:
            coco_cls = str(ndet.get("class", "")).lower().strip()
            score = float(ndet.get("score", 0.0))
            mapped = COCO_TO_HAZARD.get(coco_cls)
            if not mapped:
                continue
            bbox = ndet.get("bbox", [0.25, 0.25, 0.5, 0.5])  # expected normalized [x,y,w,h]
            rel = _region_path_relevance(tuple(float(v) for v in bbox))
            raw_detections.append({
                "category": mapped,
                "label": f"{CATEGORY_META[mapped]['label']} ({coco_cls})",
                "confidence": round(score, 3),
                "bbox": [round(float(val), 3) for val in bbox],
                "detector": "tfjs_coco_ssd",
                "uncertain": False,
                **rel,
            })

    # 2. Deterministic Python CV detectors
    raw_detections.extend(_detect_construction(h, s, v))
    raw_detections.extend(_detect_stairs(gray, gy, gx))
    raw_detections.extend(_detect_water_spill(gray, s, v, gy, gx))
    raw_detections.extend(_detect_pit_hole(gray, gy, gx))
    raw_detections.extend(_detect_rock(arr, gray, s, v, gx, gy))
    raw_detections.extend(_detect_wall_door_or_blocked(gray, gx, gy))
    raw_detections.extend(_detect_pillars_and_floor_objects(arr, gray, gx, gy))

    # 3. Filter by confidence threshold and suppress noisy duplicates of the same category
    filtered: List[Dict[str, Any]] = []
    best_by_cat: Dict[str, Dict[str, Any]] = {}
    for det in raw_detections:
        cat = det["category"]
        meta = CATEGORY_META.get(cat, CATEGORY_META["blocked-pathway"])
        if det["confidence"] < meta["min_conf"]:
            continue
        det["urgency"] = meta["urgency"]
        det["voice"] = meta["voice"]
        # Suppress floor-object-bag false positive if overlapping construction or person
        prev = best_by_cat.get(cat)
        if prev is None or det["confidence"] > prev["confidence"]:
            best_by_cat[cat] = det

    # If stairs or construction clearly matched, suppress lower-conf pillar/bag/rock overlaps
    if "stairs-steps" in best_by_cat and "pole-pillar" in best_by_cat and best_by_cat["pole-pillar"]["confidence"] < 0.7:
        best_by_cat.pop("pole-pillar", None)
    if "stairs-steps" in best_by_cat and "rock-debris" in best_by_cat:
        best_by_cat.pop("rock-debris", None)
    if "construction" in best_by_cat:
        best_by_cat.pop("floor-object-bag", None)
        best_by_cat.pop("rock-debris", None)

    def _x_overlaps(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
        ax, _, aw, _ = a.get("bbox", [0, 0, 0, 0])
        bx, _, bw, _ = b.get("bbox", [0, 0, 0, 0])
        overlap = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
        return overlap >= 0.35 * max(1e-4, min(aw, bw))

    # Suppress lower-half dark trousers/shadows/bases from triggering pit/bag/rock over a detected person, pole, or door
    for anchor_cat in ("person", "pole-pillar", "wall-door"):
        if anchor_cat in best_by_cat:
            anchor = best_by_cat[anchor_cat]
            for sub_cat in ("floor-object-bag", "pit-hole", "rock-debris"):
                if sub_cat in best_by_cat and _x_overlaps(anchor, best_by_cat[sub_cat]):
                    best_by_cat.pop(sub_cat, None)

    # Low-saturation floor rock claims precedence over generic floor-object-bag
    if "rock-debris" in best_by_cat and "floor-object-bag" in best_by_cat:
        if _x_overlaps(best_by_cat["rock-debris"], best_by_cat["floor-object-bag"]):
            best_by_cat.pop("floor-object-bag", None)

    filtered = sorted(
        best_by_cat.values(),
        key=lambda d: (1 if d["in_walking_path"] else 0, d["confidence"]),
        reverse=True,
    )

    path_hazards = [d for d in filtered if d["in_walking_path"]]
    primary_warning = None
    env_changes: List[Dict[str, Any]] = []
    image_ref: Optional[str] = None
    admin_reported = False

    if path_hazards:
        top = path_hazards[0]
        avoid_side = _estimate_avoidance_side(top, filtered)
        top["avoid_side"] = avoid_side
        reportable = top["category"] in REPORTABLE_CATEGORIES
        warn_only = not reportable
        top["warn_only"] = warn_only

        primary_warning = {
            "category": top["category"],
            "label": top["label"],
            "confidence": top["confidence"],
            "urgency": top["urgency"],
            "voice": top["voice"],
            "uncertain": bool(top.get("uncertain", False)),
            "proximity": top["proximity"],
            "approx_distance_m": top.get("approx_distance_m"),
            "is_nearby": bool(top.get("is_nearby", False)),
            "avoid_side": avoid_side,
            "warn_only": warn_only,
            "reportable": reportable,
        }

        # Blind Navigation ONLY reports pit, rock, or floor fluid hazards to Admin & Blind Map
        if save_snapshot and reportable:
            admin_reported = True
            image_ref = save_image_file(img, prefix="ai", upload_dir=upload_dir)
            obs = db.create_or_merge_observation(
                obstacle_type=top["category"],
                description=(
                    f"{'[SIMULATED TEST] ' if is_simulated_feed else ''}"
                    f"Blind Camera CV detected {top['label']} (~{top.get('approx_distance_m', '?')}m away, "
                    f"confidence {int(top['confidence']*100)}%, {top['proximity']}). "
                    f"Blocking Blind Navigator path until verified/resolved; Wheelchair path unaffected."
                ),
                image_reference=image_ref,
                location=location,
                route_segment_id=route_segment_id,
                confidence=top["confidence"],
                reported_by="VisionRoute AI Camera" + (" (Test Sim)" if is_simulated_feed else ""),
                source="AI Detection",
                nav_mode="blind",
                model_used=top["detector"],
                change_type="new_obstacle",
                notes="Blind-only report: blocks Blind Navigator map in memory & SQLite until approved/rejected/resolved. Never touches Wheelchair map.",
                db_path=db_path,
            )
            env_changes.append(obs)
    else:
        # Clear forward walking corridor: run environmental disappearance check if monitoring a blocked segment
        if route_segment_id:
            clear_check = db.record_clear_path_change_check(
                route_segment_id=route_segment_id,
                location=location,
                confidence=0.72,
                model_used="python_scipy_cv",
                db_path=db_path,
            )
            if clear_check:
                env_changes.append(clear_check)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    engine_label = "COCO-SSD + Python SciPy/NumPy CV" if neural_detections else "Python SciPy/NumPy CV"
    if is_simulated_feed:
        engine_label += " [PROTOTYPE TEST SIMULATOR]"

    return {
        "status": "hazard_detected" if primary_warning else "clear",
        "engine": engine_label,
        "isSimulated": bool(is_simulated_feed),
        "processingMs": elapsed_ms,
        "meanBrightness": round(mean_brightness, 1),
        "sharpness": round(sharpness, 1),
        "pathClear": primary_warning is None,
        "unclearPath": False,
        "adminReported": admin_reported,
        "warnOnly": bool(primary_warning and primary_warning.get("warn_only")),
        "detections": filtered,
        "primaryWarning": primary_warning,
        "imageReference": image_ref,
        "environmentalChanges": env_changes,
        "safetyDisclaimer": "Assistive camera prototype only — distance and lateral clearance are approximate monocular estimates and cannot replace a white cane.",
    }
