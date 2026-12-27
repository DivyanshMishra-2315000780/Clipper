"""OpenCV face, speaker layout, chessboard/grid, and screen/diagram visual semantics helper.

Works seamlessly on CPU-only Windows PCs across both OpenCV 4.x and OpenCV 5.x.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

import cv2
import numpy as np


def _iou(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix1, iy1 = max(ax, bx), max(ay, by)
    ix2, iy2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    union = aw * ah + bw * bh - inter
    return inter / max(1, union)


def detect_faces_in_frame(frame_bgr: np.ndarray) -> List[Tuple[int, int, int, int]]:
    """Return primary speaker/participant face bounding boxes [(x, y, w, h), ...]."""
    if frame_bgr is None or frame_bgr.size == 0:
        return []

    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    cascade_cls = getattr(cv2, "CascadeClassifier", None)
    if cascade_cls is not None:
        try:
            cascade = cascade_cls(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
            if not cascade.empty():
                faces = cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(24, 24))
                if len(faces) > 0:
                    boxes = [(int(x), int(y), int(w), int(h)) for (x, y, w, h) in faces]
                    boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
                    return boxes[:4]
        except Exception:
            pass

    # CPU-fast OpenCV 5.x compatible skin + symmetry/edge face candidate detector
    h, w = frame_bgr.shape[:2]
    ycrcb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2YCrCb)
    mask = cv2.inRange(ycrcb, np.array([45, 134, 78], dtype=np.uint8), np.array([245, 173, 127], dtype=np.uint8))
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes: List[Tuple[int, int, int, int]] = []
    min_area = (w * h) * 0.010
    max_area = (w * h) * 0.35
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if min_area <= area <= max_area:
            x, y, bw, bh = cv2.boundingRect(cnt)
            ratio = bw / max(1, bh)
            if 0.5 <= ratio <= 1.5 and y < h * 0.80:
                boxes.append((int(x), int(y), int(bw), int(bh)))
    boxes.sort(key=lambda b: b[2] * b[3], reverse=True)

    deduped: List[Tuple[int, int, int, int]] = []
    for b in boxes:
        if all(_iou(b, ex) < 0.3 for ex in deduped):
            deduped.append(b)
    return deduped[:4]


def _find_peak_indices(proj: np.ndarray, min_dist: int = 10) -> List[int]:
    if proj.size < 20 or float(np.max(proj)) <= 0:
        return []
    thresh = float(np.mean(proj) + 0.75 * np.std(proj))
    peaks: List[int] = []
    last_i = -min_dist
    for i in range(1, len(proj) - 1):
        if proj[i] > thresh and proj[i] >= proj[i - 1] and proj[i] >= proj[i + 1]:
            if i - last_i >= min_dist:
                peaks.append(i)
                last_i = i
    return peaks


def _longest_uniform_chain(peaks: List[int], min_step: int = 12, max_step: int = 90) -> List[int]:
    best: List[int] = []
    n = len(peaks)
    for i in range(n - 1):
        step = peaks[i + 1] - peaks[i]
        if not (min_step <= step <= max_step):
            continue
        chain = [peaks[i], peaks[i + 1]]
        cur = peaks[i + 1]
        for k in range(i + 2, n):
            d = peaks[k] - cur
            if abs(d - step) <= max(4, int(step * 0.22)):
                chain.append(peaks[k])
                cur = peaks[k]
            elif d > step * 1.3:
                break
        if len(chain) > len(best):
            best = chain
    return best


def _detect_chessboard_grid(gray: np.ndarray, sobel_x: np.ndarray, sobel_y: np.ndarray) -> Optional[Dict[str, Any]]:
    """Locate 8x8 chessboard grid directly via periodic Sobel projections (handles dark UI streams)."""
    h, w = gray.shape[:2]
    min_step = max(10, int(min(w, h) * 0.04))
    max_step = max(30, int(min(w, h) * 0.16))

    # Scan full frame + left/center sub-windows (common Chess.com / Lichess stream layouts)
    x_windows = [(0, w), (0, int(w * 0.68)), (int(w * 0.15), int(w * 0.85))]
    for wx0, wx1 in x_windows:
        if wx1 - wx0 < 80:
            continue
        v_proj = np.mean(sobel_x[:, wx0:wx1], axis=0)
        v_peaks = _find_peak_indices(v_proj, min_dist=min_step)
        v_chain = _longest_uniform_chain(v_peaks, min_step=min_step, max_step=max_step)
        if len(v_chain) < 6:
            continue

        step_x = float(np.median(np.diff(v_chain)))
        bx0 = max(0, int(wx0 + v_chain[0] - (step_x * 0.8 if len(v_chain) <= 7 else 0)))
        bx1 = min(w, int(wx0 + v_chain[-1] + (step_x * 0.8 if len(v_chain) <= 7 else 0)))

        h_proj = np.mean(sobel_y[:, bx0:bx1], axis=1)
        h_peaks = _find_peak_indices(h_proj, min_dist=min_step)
        h_chain = _longest_uniform_chain(h_peaks, min_step=min_step, max_step=max_step)
        if len(h_chain) < 6:
            continue

        step_y = float(np.median(np.diff(h_chain)))
        if abs(step_x - step_y) > max(step_x, step_y) * 0.30:
            continue

        by0 = max(0, int(h_chain[0] - (step_y * 0.8 if len(h_chain) <= 7 else 0)))
        by1 = min(h, int(h_chain[-1] + (step_y * 0.8 if len(h_chain) <= 7 else 0)))
        bw, bh = bx1 - bx0, by1 - by0
        aspect = bw / max(1, bh)
        if 0.72 <= aspect <= 1.35 and (bw * bh) >= (w * h) * 0.10:
            conf = min(0.96, 0.58 + 0.035 * min(12, len(v_chain) + len(h_chain) - 8))
            return {
                "label": "chessboard_or_game",
                "confidence": round(conf, 2),
                "box": [round(bx0 / w, 3), round(by0 / h, 3), round(bw / w, 3), round(bh / h, 3)],
            }
    return None


def _count_grid_peaks(proj: np.ndarray, min_dist: int = 8) -> int:
    return len(_find_peak_indices(proj, min_dist=min_dist))


def detect_visual_objects(
    frame_bgr: np.ndarray,
    face_boxes_px: List[Tuple[int, int, int, int]],
) -> List[Dict[str, Any]]:
    """Detect structured boards/grids (e.g. chessboards) and tutorial/slide/game screen regions."""
    if frame_bgr is None or frame_bgr.size == 0:
        return []

    h, w = frame_bgr.shape[:2]
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 60, 160)
    sobel_x = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    sobel_y = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))

    detected: List[Dict[str, Any]] = []
    board = _detect_chessboard_grid(gray, sobel_x, sobel_y)
    if board:
        detected.append(board)

    # Find prominent rectangular / structured screen or diagram regions
    dilated = cv2.dilate(edges, np.ones((5, 5), np.uint8), iterations=1)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    total_area = float(w * h)

    for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[:12]:
        x, y, bw, bh = cv2.boundingRect(cnt)
        area = bw * bh
        frac = area / max(1.0, total_area)
        if frac < 0.10 or frac > 0.88:
            continue
        aspect = bw / max(1, bh)
        if not (0.70 <= aspect <= 2.40):
            continue
        if any(_iou((x, y, bw, bh), fb) > 0.55 for fb in face_boxes_px):
            continue
        if board:
            bx, by, bbw, bbh = [int(v * d) for v, d in zip(board["box"], (w, h, w, h))]
            if _iou((x, y, bw, bh), (bx, by, bbw, bbh)) > 0.45:
                continue

        edge_density = float(np.mean(edges[y : y + bh, x : x + bw]) / 255.0)
        if edge_density >= 0.035 and frac >= 0.14:
            box = [round(x / w, 3), round(y / h, 3), round(bw / w, 3), round(bh / h, 3)]
            detected.append({"label": "screen_or_diagram", "confidence": round(min(0.90, 0.50 + edge_density * 2.0), 2), "box": box})
            if len(detected) >= 2:
                break

    return detected


def analyze_frame_semantics(frame_bgr: np.ndarray) -> Dict[str, Any]:
    """Extract normalized face boxes, participant layout, object/board/screen regions, and visual type."""
    if frame_bgr is None or frame_bgr.size == 0:
        return {
            "face_boxes": [],
            "face_count": 0,
            "object_boxes": [],
            "layout_type": "no_face",
            "visual_type": "wide_shot",
        }

    h, w = frame_bgr.shape[:2]
    faces_px = detect_faces_in_frame(frame_bgr)
    face_boxes = [
        [round(fx / w, 3), round(fy / h, 3), round(fw / w, 3), round(fh / h, 3)]
        for (fx, fy, fw, fh) in faces_px
    ]
    # Sort faces left-to-right for stable speaker-position matching
    face_boxes.sort(key=lambda b: b[0] + b[2] / 2.0)

    objects = detect_visual_objects(frame_bgr, faces_px)
    face_count = len(face_boxes)

    if face_count >= 2:
        span_x = (face_boxes[-1][0] + face_boxes[-1][2] / 2.0) - (face_boxes[0][0] + face_boxes[0][2] / 2.0)
        layout_type = "two_person_split" if span_x > 0.25 else "multi_person"
    elif face_count == 1:
        layout_type = "single_speaker"
    else:
        layout_type = "no_face"

    has_board = any(o["label"] == "chessboard_or_game" for o in objects)
    has_screen = any(o["label"] == "screen_or_diagram" for o in objects)

    if has_board and face_count > 0:
        visual_type = "chessboard_and_players"
    elif has_board:
        visual_type = "chessboard_closeup"
    elif has_screen and face_count > 0:
        visual_type = "speaker_with_screen"
    elif has_screen:
        visual_type = "screen_tutorial"
    elif face_count >= 2:
        visual_type = "two_person_dialogue"
    elif face_count == 1:
        visual_type = "speaker_closeup"
    else:
        visual_type = "wide_shot"

    return {
        "face_boxes": face_boxes,
        "face_count": face_count,
        "object_boxes": objects,
        "layout_type": layout_type,
        "visual_type": visual_type,
    }
