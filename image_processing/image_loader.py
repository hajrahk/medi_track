"""Image validation, safe storage, and OpenCV I/O helpers."""
from pathlib import Path
import uuid

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError

from config import Config


def allowed_extension(filename: str) -> bool:
    if not filename or "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in Config.ALLOWED_IMAGE_EXTENSIONS


def validate_and_save_upload(file_storage, dest_dir: Path | None = None) -> tuple[Path, str]:
    """Validate an uploaded Werkzeug FileStorage and save it with a unique filename.

    Checks:
      1. Non-empty filename with allowed extension (jpg, jpeg, png).
      2. Valid image data verified via Pillow (blocks disguised/corrupt files).
      3. Preserves the original uploaded file untouched.

    Returns (saved_path, unique_filename).
    """
    if file_storage is None or not file_storage.filename:
        raise ValueError("No image file was provided.")

    if not allowed_extension(file_storage.filename):
        raise ValueError("Unsupported file type. Please upload a JPG, JPEG, or PNG image.")

    raw_bytes = file_storage.read()
    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")

    if len(raw_bytes) > Config.MAX_CONTENT_LENGTH:
        raise ValueError("Uploaded image exceeds the maximum allowed size.")

    # Verify actual image content with Pillow
    from io import BytesIO
    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            img.verify()
            fmt = (img.format or "").upper()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Invalid or corrupted image file.") from exc

    if fmt not in {"JPEG", "PNG"}:
        raise ValueError("File content is not a valid JPEG or PNG image.")

    ext = "png" if fmt == "PNG" else "jpg"
    unique_name = f"{uuid.uuid4().hex}.{ext}"

    target_dir = Path(dest_dir) if dest_dir else Path(Config.UPLOAD_ORIGINAL_DIR)
    target_dir.mkdir(parents=True, exist_ok=True)
    saved_path = target_dir / unique_name
    saved_path.write_bytes(raw_bytes)
    return saved_path, unique_name


def load_cv_image(image_path: str | Path) -> np.ndarray:
    """Load an image into an OpenCV BGR array safely (supports Unicode Windows paths)."""
    path = Path(image_path)
    if not path.is_file():
        raise FileNotFoundError(f"Image file not found: {path}")
    data = np.fromfile(str(path), dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"OpenCV could not decode image: {path.name}")
    return img


def save_cv_image(image: np.ndarray, dest_path: str | Path) -> Path:
    """Save an OpenCV image array safely (supports Unicode Windows paths)."""
    path = Path(dest_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ext = path.suffix.lower() or ".png"
    ok, buf = cv2.imencode(ext, image)
    if not ok:
        raise RuntimeError(f"Failed to encode image to {path.name}")
    buf.tofile(str(path))
    return path
