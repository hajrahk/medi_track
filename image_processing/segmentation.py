"""Image segmentation: edge/contour detection and Top-Hat/Black-Hat ROI region proposals."""
import cv2
import numpy as np


def detect_text_regions(bgr_image: np.ndarray, gray_image: np.ndarray) -> tuple[np.ndarray, list[dict]]:
    """Detect candidate text/label regions using Canny edges and contours.

    Returns:
      - overlay_bgr: Copy of the BGR image with bounding boxes drawn around regions
      - regions: List of dicts {x, y, w, h, area} sorted top-to-bottom
    """
    h_img, w_img = gray_image.shape[:2]
    edges = cv2.Canny(gray_image, 60, 180)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 5))
    dilated = cv2.dilate(edges, kernel, iterations=1)

    contours, _ = cv2.findContours(dilated, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    min_area = max(150, int((w_img * h_img) * 0.0004))
    max_area = int((w_img * h_img) * 0.70)

    regions = []
    overlay = bgr_image.copy()
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        area = w * h
        if area < min_area or area > max_area:
            continue
        if w < 12 or h < 8:
            continue
        regions.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h), "area": int(area)})

    regions.sort(key=lambda r: (r["y"], r["x"]))
    for r in regions:
        cv2.rectangle(overlay, (r["x"], r["y"]), (r["x"] + r["w"], r["y"] + r["h"]), (21, 154, 145), 2)

    return overlay, regions


def _boxes_close(a: dict, b: dict, h_gap: int, v_gap: int) -> bool:
    """Return True if two bounding boxes are within (h_gap, v_gap) pixels of each other."""
    ax1, ay1, ax2, ay2 = a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"]
    bx1, by1, bx2, by2 = b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]
    return not (ax2 + h_gap < bx1 or bx2 + h_gap < ax1 or ay2 + v_gap < by1 or by2 + v_gap < ay1)


def _merge_boxes(boxes: list[dict], h_gap: int, v_gap: int) -> list[dict]:
    """Cluster nearby text-line boxes into cohesive multi-line ROIs (e.g. LOT + EXP block)."""
    if not boxes:
        return []
    merged = [dict(b) for b in boxes]
    changed = True
    while changed:
        changed = False
        out = []
        used = [False] * len(merged)
        for i in range(len(merged)):
            if used[i]:
                continue
            cur = dict(merged[i])
            used[i] = True
            for j in range(i + 1, len(merged)):
                if used[j]:
                    continue
                if cur.get("polarity") == merged[j].get("polarity") and _boxes_close(cur, merged[j], h_gap, v_gap):
                    x1 = min(cur["x"], merged[j]["x"])
                    y1 = min(cur["y"], merged[j]["y"])
                    x2 = max(cur["x"] + cur["w"], merged[j]["x"] + merged[j]["w"])
                    y2 = max(cur["y"] + cur["h"], merged[j]["y"] + merged[j]["h"])
                    cur["x"], cur["y"], cur["w"], cur["h"] = x1, y1, x2 - x1, y2 - y1
                    cur["area"] = cur["w"] * cur["h"]
                    used[j] = True
                    changed = True
            out.append(cur)
        merged = out
    return merged


def _is_barcode_like(gray_crop: np.ndarray) -> bool:
    """Heuristic check for dense vertical barcode stripes so we don't confuse barcodes with text."""
    if gray_crop.size == 0 or gray_crop.shape[0] < 16 or gray_crop.shape[1] < 40:
        return False
    gx = cv2.Sobel(gray_crop, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray_crop, cv2.CV_32F, 0, 1, ksize=3)
    mag_x = float(np.mean(np.abs(gx)))
    mag_y = float(np.mean(np.abs(gy)))
    # Barcodes have overwhelmingly strong vertical edges (high gx) and very weak horizontal edges (low gy)
    return mag_x > 25.0 and mag_y > 0 and (mag_x / (mag_y + 1e-5)) > 3.2


def propose_text_regions(bgr_image: np.ndarray, max_regions: int = 12) -> tuple[np.ndarray, list[dict]]:
    """Propose candidate text ROIs for BOTH light-on-dark and dark-on-light packaging text.

    Uses OpenCV Morphological Top-Hat (extracts bright text on dark background) and
    Black-Hat (extracts dark text on light background), followed by contour detection
    and proximity clustering. Makes NO assumptions about where text is located.
    """
    h_img, w_img = bgr_image.shape[:2]
    gray = cv2.cvtColor(bgr_image, cv2.COLOR_BGR2GRAY) if len(bgr_image.shape) == 3 else bgr_image.copy()

    # Scale kernels proportionally to image width (~1200px reference)
    s = max(0.5, w_img / 1200.0)
    hat_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(9, int(17 * s)), max(5, int(7 * s))))
    close_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(11, int(25 * s)), max(5, int(9 * s))))

    raw_boxes = []
    for polarity, op in (("light_on_dark", cv2.MORPH_TOPHAT), ("dark_on_light", cv2.MORPH_BLACKHAT)):
        feat = cv2.morphologyEx(gray, op, hat_k)
        _, bw = cv2.threshold(feat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        connected = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, close_k)
        contours, _ = cv2.findContours(connected, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

        min_w = max(35, int(55 * s))
        min_h = max(14, int(20 * s))
        max_area = int(w_img * h_img * 0.45)

        for cnt in contours:
            x, y, cw, ch = cv2.boundingRect(cnt)
            area = cw * ch
            if cw < min_w or ch < min_h or area > max_area:
                continue
            # Filter out dense barcode-only regions
            if _is_barcode_like(gray[y:y + ch, x:x + cw]):
                continue
            raw_boxes.append({
                "x": int(x), "y": int(y), "w": int(cw), "h": int(ch),
                "area": int(area), "polarity": polarity,
            })

    # Cluster nearby text lines (e.g., LOT line + EXP line directly below it)
    h_gap = max(25, int(60 * s))
    v_gap = max(16, int(35 * s))
    merged = _merge_boxes(raw_boxes, h_gap=h_gap, v_gap=v_gap)

    # Filter out overly huge merged regions and sort by balanced size/readability
    candidates = [
        b for b in merged
        if b["area"] <= int(w_img * h_img * 0.60) and b["w"] >= max(30, int(45 * s)) and b["h"] >= max(12, int(16 * s))
    ]
    if not candidates:
        # Fallback to Canny contour detection for very fine/thin printed labels
        _, fallback = detect_text_regions(bgr_image, gray)
        candidates = [
            {**r, "polarity": "dark_on_light"}
            for r in fallback
            if r["area"] <= int(w_img * h_img * 0.60)
        ]
    candidates.sort(key=lambda b: (b["y"], b["x"]))
    candidates = candidates[:max_regions]

    overlay = bgr_image.copy()
    for idx, r in enumerate(candidates, start=1):
        color = (0, 165, 255) if r["polarity"] == "light_on_dark" else (21, 154, 145)
        cv2.rectangle(overlay, (r["x"], r["y"]), (r["x"] + r["w"], r["y"] + r["h"]), color, 2)
        cv2.putText(
            overlay,
            f"R{idx}",
            (r["x"] + 2, max(16, r["y"] - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            color,
            2,
            cv2.LINE_AA,
        )

    return overlay, candidates


def crop_region(bgr_image: np.ndarray, box: dict, pad: int = 16) -> np.ndarray:
    """Safely crop a bounding box {x, y, w, h} with padding, clamped to image bounds."""
    h_img, w_img = bgr_image.shape[:2]
    x0 = max(0, int(box["x"]) - pad)
    y0 = max(0, int(box["y"]) - pad)
    x1 = min(w_img, int(box["x"]) + int(box["w"]) + pad)
    y1 = min(h_img, int(box["y"]) + int(box["h"]) + pad)
    if x1 <= x0 or y1 <= y0:
        return bgr_image.copy()
    return bgr_image[y0:y1, x0:x1].copy()
