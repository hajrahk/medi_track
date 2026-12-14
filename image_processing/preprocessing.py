"""Core OpenCV preprocessing pipeline + multi-variant ROI crop generator for OCR."""
from pathlib import Path

import cv2
import numpy as np

from config import Config
from image_processing.enhancement import apply_morphology, apply_threshold, enhance_contrast
from image_processing.image_loader import load_cv_image, save_cv_image
from image_processing.segmentation import propose_text_regions

PROFILES = {
    "auto": {
        "label": "Balanced (Recommended)",
        "denoise": "gaussian",
        "contrast": "clahe",
        "threshold": "otsu",
        "morphology": "none",
    },
    "low_light": {
        "label": "Low Light / Shadows",
        "denoise": "median",
        "contrast": "clahe",
        "threshold": "adaptive",
        "morphology": "open",
    },
    "clean_label": {
        "label": "Clean / High-Res Label (Gentle)",
        "denoise": "none",
        "contrast": "clahe",
        "threshold": "none",
        "morphology": "none",
    },
}


def resize_image(image: np.ndarray, min_width: int = 1200, max_width: int = 1800) -> np.ndarray:
    """Resize image to a suitable OCR width while strictly preserving aspect ratio."""
    h, w = image.shape[:2]
    if w < min_width:
        scale = min_width / float(w)
        return cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)
    if w > max_width:
        scale = max_width / float(w)
        return cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return image.copy()


def to_grayscale(bgr_image: np.ndarray) -> np.ndarray:
    """Convert BGR image to single-channel grayscale."""
    if len(bgr_image.shape) == 2:
        return bgr_image.copy()
    return cv2.cvtColor(bgr_image, cv2.COLOR_BGR2GRAY)


def remove_noise(gray: np.ndarray, method: str = "gaussian") -> np.ndarray:
    """Apply gentle noise removal without destroying small printed characters."""
    if method == "none":
        return gray.copy()
    if method == "median":
        return cv2.medianBlur(gray, 3)
    return cv2.GaussianBlur(gray, (3, 3), 0)


def compute_image_metrics(gray: np.ndarray) -> dict:
    """Compute basic brightness, contrast (std), and sharpness (Laplacian variance)."""
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(np.mean(gray))
    contrast = float(np.std(gray))
    return {
        "brightness": round(brightness, 1),
        "contrast": round(contrast, 1),
        "sharpness": round(sharpness, 1),
    }


def generate_roi_variants(crop_bgr: np.ndarray, prefer_inverted: bool = False) -> dict[str, np.ndarray]:
    """Generate multiple OCR preprocessing variants for a cropped region.

    Variants:
      A. original_crop       - Unmodified color crop (preserves original details)
      B. enlarged_gray       - Aspect-ratio upscaled grayscale crop
      C. clahe               - CLAHE contrast-enhanced grayscale crop
      D. adaptive_thresh     - Adaptive Gaussian thresholded crop
      E. otsu_thresh         - Otsu binary thresholded crop
      F. inverted_gray       - Inverted CLAHE grayscale (for light-on-dark stamped text)
      G. morphological       - Gentle morphological closing on binary crop
    """
    h, w = crop_bgr.shape[:2]
    # Upscale small crops so thin dot-matrix / stamped characters are >= 45px tall
    scale = 1.0
    if w < 650:
        scale = min(3.0, 700.0 / max(1, w))
    elif h < 120:
        scale = min(2.5, 160.0 / max(1, h))

    gray_raw = to_grayscale(crop_bgr)
    enlarged_gray = (
        cv2.resize(gray_raw, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)
        if scale > 1.05
        else gray_raw.copy()
    )

    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(enlarged_gray)
    inverted_gray = cv2.bitwise_not(clahe)

    # Pick polarity for binary variants when light-on-dark is detected
    bin_base = inverted_gray if prefer_inverted else clahe
    otsu_thresh = apply_threshold(bin_base, method="otsu")
    adaptive_thresh = apply_threshold(bin_base, method="adaptive")
    morphological = apply_morphology(otsu_thresh, operation="close", kernel_size=2)

    return {
        "original_crop": crop_bgr.copy(),
        "enlarged_gray": enlarged_gray,
        "clahe": clahe,
        "adaptive_thresh": adaptive_thresh,
        "otsu_thresh": otsu_thresh,
        "inverted_gray": inverted_gray,
        "morphological": morphological,
    }


def run_preprocessing_pipeline(
    original_path: str | Path,
    processed_dir: Path | None = None,
    profile: str = "auto",
    custom_options: dict | None = None,
) -> dict:
    """Run the full DIP pipeline and save intermediate, debug, and final preview images.

    Preserves the original image untouched and writes processed variants to `processed_dir`.
    """
    orig_path = Path(original_path)
    out_dir = Path(processed_dir) if processed_dir else Path(Config.UPLOAD_PROCESSED_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)

    opts = dict(PROFILES.get(profile, PROFILES["auto"]))
    if custom_options:
        opts.update({k: v for k, v in custom_options.items() if v is not None})

    bgr = load_cv_image(orig_path)
    orig_h, orig_w = bgr.shape[:2]

    # Step 1: Resize
    resized = resize_image(bgr)
    res_h, res_w = resized.shape[:2]

    # Step 2: Grayscale
    gray = to_grayscale(resized)
    metrics_before = compute_image_metrics(gray)

    # Step 3: Noise removal
    denoised = remove_noise(gray, method=opts["denoise"])

    # Step 4: Contrast enhancement
    enhanced = enhance_contrast(denoised, method=opts["contrast"])
    metrics_after = compute_image_metrics(enhanced)

    # Step 5: Thresholding
    thresholded = apply_threshold(enhanced, method=opts["threshold"])

    # Step 6: Morphological operations
    final_processed = apply_morphology(thresholded, operation=opts["morphology"])

    # Step 7: Inverted preview (for light-on-dark packaging inspection)
    inverted = cv2.bitwise_not(enhanced)

    # Step 8: Region proposals (Top-Hat + Black-Hat text regions)
    segmented_bgr, regions = propose_text_regions(resized)

    stem = orig_path.stem
    gray_name = f"{stem}_gray.png"
    enhanced_name = f"{stem}_enhanced.png"
    threshold_name = f"{stem}_threshold.png"
    inverted_name = f"{stem}_inverted.png"
    processed_name = f"{stem}_processed.png"
    segmented_name = f"{stem}_segmented.png"

    save_cv_image(gray, out_dir / gray_name)
    save_cv_image(enhanced, out_dir / enhanced_name)
    save_cv_image(thresholded, out_dir / threshold_name)
    save_cv_image(inverted, out_dir / inverted_name)
    save_cv_image(final_processed, out_dir / processed_name)
    save_cv_image(segmented_bgr, out_dir / segmented_name)

    applied_steps = [
        f"Resize ({orig_w}x{orig_h} -> {res_w}x{res_h})",
        "Grayscale Conversion",
        f"Noise Removal ({opts['denoise']})",
        f"Contrast Enhancement ({opts['contrast']})",
        f"Thresholding ({opts['threshold']})",
        f"Morphology ({opts['morphology']})",
        f"ROI Detection ({len(regions)} regions)",
    ]

    return {
        "profile": profile,
        "options": opts,
        "original_dimensions": f"{orig_w} x {orig_h}",
        "processed_dimensions": f"{res_w} x {res_h}",
        "metrics_before": metrics_before,
        "metrics_after": metrics_after,
        "region_count": len(regions),
        "regions": regions,
        "applied_steps": applied_steps,
        "gray_filename": gray_name,
        "enhanced_filename": enhanced_name,
        "threshold_filename": threshold_name,
        "inverted_filename": inverted_name,
        "processed_filename": processed_name,
        "segmented_filename": segmented_name,
        "processed_path": str(out_dir / processed_name),
    }
