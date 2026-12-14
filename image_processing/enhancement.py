"""Contrast enhancement, thresholding, and morphological operations for DIP."""
import cv2
import numpy as np


def enhance_contrast(gray: np.ndarray, method: str = "clahe") -> np.ndarray:
    """Improve contrast between printed text and packaging background.

    Methods:
      - 'clahe': Contrast Limited Adaptive Histogram Equalization (default, handles shadows)
      - 'hist': Global Histogram Equalization
      - 'none': Return grayscale unchanged
    """
    if method == "none":
        return gray.copy()
    if method == "hist":
        return cv2.equalizeHist(gray)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return clahe.apply(gray)


def apply_threshold(gray: np.ndarray, method: str = "otsu") -> np.ndarray:
    """Convert grayscale image into a clean binary image for OCR.

    Methods:
      - 'otsu': Global Otsu thresholding (best for clean/even lighting)
      - 'adaptive': Adaptive Gaussian thresholding (best for shadows/uneven lighting)
      - 'global': Fixed global threshold at 127
      - 'none': Skip binarization (keeps enhanced grayscale when binarization hurts small text)
    """
    if method == "none":
        return gray.copy()
    if method == "adaptive":
        return cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 10
        )
    if method == "global":
        _, binary = cv2.threshold(gray, 127, 255, cv2.THRESH_BINARY)
        return binary
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return binary


def apply_morphology(image: np.ndarray, operation: str = "none", kernel_size: int = 2) -> np.ndarray:
    """Apply gentle morphological operations to clean noise or reconnect broken strokes.

    Operations: 'none', 'open', 'close', 'erode', 'dilate'.
    """
    if operation == "none":
        return image.copy()
    k = max(1, int(kernel_size))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    if operation == "open":
        return cv2.morphologyEx(image, cv2.MORPH_OPEN, kernel)
    if operation == "close":
        return cv2.morphologyEx(image, cv2.MORPH_CLOSE, kernel)
    if operation == "erode":
        return cv2.erode(image, kernel, iterations=1)
    if operation == "dilate":
        return cv2.dilate(image, kernel, iterations=1)
    return image.copy()
