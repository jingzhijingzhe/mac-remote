"""Lightweight screen capture & JPEG frame generator for Mac mini remote preview."""

from __future__ import annotations

import io
import logging
import sys
import time
from typing import Optional

from PIL import Image, ImageDraw

logger = logging.getLogger("mac_remote.screen")

IS_MACOS = sys.platform == "darwin"

try:
    import mss

    HAS_MSS = True
except Exception:
    HAS_MSS = False


def capture_jpeg_frame(
    width: int = 960,
    quality: int = 58,
    mock_label: str = "Mac mini (Mock Preview)",
    mock_cursor: Optional[tuple[float, float]] = None,
) -> bytes:
    """Capture main display as a resized JPEG byte buffer."""
    width = max(320, min(1920, int(width)))
    quality = max(25, min(90, int(quality)))

    if IS_MACOS and HAS_MSS:
        try:
            with mss.mss() as sct:
                # Monitor 1 is the primary display in mss
                mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
                raw = sct.grab(mon)
                img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                if img.width > width:
                    ratio = width / float(img.width)
                    new_h = max(1, int(img.height * ratio))
                    img = img.resize((width, new_h), Image.Resampling.BILINEAR)
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=quality, optimize=False)
                return buf.getvalue()
        except Exception as exc:
            logger.warning("Screen capture failed (check Screen Recording permission): %s", exc)
            return _render_placeholder_jpeg(
                width,
                "需要授予 macOS「屏幕录制」权限\n系统设置 -> 隐私与安全性 -> 屏幕录制",
                mock_cursor,
            )

    return _render_placeholder_jpeg(width, mock_label, mock_cursor)


def _render_placeholder_jpeg(
    width: int,
    message: str,
    cursor: Optional[tuple[float, float]] = None,
) -> bytes:
    height = max(180, int(width * 9 / 16))
    img = Image.new("RGB", (width, height), (18, 20, 28))
    draw = ImageDraw.Draw(img)

    # Subtle grid
    step = max(40, width // 16)
    for x in range(0, width, step):
        draw.line([(x, 0), (x, height)], fill=(30, 34, 46), width=1)
    for y in range(0, height, step):
        draw.line([(0, y), (width, y)], fill=(30, 34, 46), width=1)

    ts = time.strftime("%H:%M:%S")
    draw.text((24, 24), f"{message}  [{ts}]", fill=(210, 215, 225))

    if cursor is not None:
        cx = int(max(0.0, min(1.0, cursor[0])) * width)
        cy = int(max(0.0, min(1.0, cursor[1])) * height)
        r = 8
        draw.ellipse([(cx - r, cy - r), (cx + r, cy + r)], fill=(10, 132, 255), outline=(255, 255, 255))

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=60)
    return buf.getvalue()
