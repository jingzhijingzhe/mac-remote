"""macOS input, media, volume, and app controller with safe non-macOS mock fallback."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

logger = logging.getLogger("mac_remote.controller")

IS_MACOS = sys.platform == "darwin"

if IS_MACOS:
    try:
        import Quartz
        from Quartz import (
            CGAssociateMouseAndMouseCursorPosition,
            CGEventCreateKeyboardEvent,
            CGEventCreateMouseEvent,
            CGEventCreateScrollWheelEvent,
            CGEventGetLocation,
            CGEventKeyboardSetUnicodeString,
            CGEventPost,
            CGEventSetFlags,
            CGEventSetIntegerValueField,
            CGPointMake,
            CGWarpMouseCursorPosition,
            kCGEventFlagMaskAlternate,
            kCGEventFlagMaskCommand,
            kCGEventFlagMaskControl,
            kCGEventFlagMaskShift,
            kCGEventLeftMouseDown,
            kCGEventLeftMouseDragged,
            kCGEventLeftMouseUp,
            kCGEventMouseMoved,
            kCGEventRightMouseDown,
            kCGEventRightMouseUp,
            kCGHIDEventTap,
            kCGMouseButtonLeft,
            kCGMouseButtonRight,
            kCGMouseEventClickState,
            kCGScrollEventUnitPixel,
        )

        HAS_QUARTZ = True
    except Exception as exc:  # pragma: no cover - only on macOS without pyobjc
        logger.warning("Quartz unavailable: %s", exc)
        HAS_QUARTZ = False
else:
    HAS_QUARTZ = False

if IS_MACOS:
    try:
        from AppKit import NSApplicationActivationPolicyRegular, NSWorkspace

        HAS_APPKIT = True
    except Exception as exc:  # pragma: no cover
        logger.warning("AppKit unavailable: %s", exc)
        HAS_APPKIT = False
else:
    HAS_APPKIT = False


def check_accessibility_trusted() -> bool:
    """Return True if the current process has macOS Accessibility permission."""
    if not IS_MACOS:
        return True
    try:
        import ctypes

        app_services = ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
        )
        app_services.AXIsProcessTrusted.restype = ctypes.c_bool
        return bool(app_services.AXIsProcessTrusted())
    except Exception:
        return True


# macOS Virtual Keycodes (ANSI US layout)
KEYCODES: Dict[str, int] = {
    "a": 0,
    "s": 1,
    "d": 2,
    "f": 3,
    "h": 4,
    "g": 5,
    "z": 6,
    "x": 7,
    "c": 8,
    "v": 9,
    "b": 11,
    "q": 12,
    "w": 13,
    "e": 14,
    "r": 15,
    "y": 16,
    "t": 17,
    "1": 18,
    "2": 19,
    "3": 20,
    "4": 21,
    "6": 22,
    "5": 23,
    "=": 24,
    "9": 25,
    "7": 26,
    "-": 27,
    "8": 28,
    "0": 29,
    "]": 30,
    "o": 31,
    "u": 32,
    "[": 33,
    "i": 34,
    "p": 35,
    "enter": 36,
    "return": 36,
    "l": 37,
    "j": 38,
    "k": 40,
    "n": 45,
    "m": 46,
    "tab": 48,
    "space": 49,
    "backspace": 51,
    "delete": 51,
    "escape": 53,
    "esc": 53,
    "left": 123,
    "right": 124,
    "down": 125,
    "up": 126,
    "forward_delete": 117,
    "home": 115,
    "end": 119,
    "page_up": 116,
    "page_down": 121,
}

MANAGED_APPS: List[Dict[str, str]] = [
    {"id": "infuse", "name": "Infuse", "label": "Infuse", "desc": "本地 / NAS 海报墙播放"},
    {"id": "kodi", "name": "Kodi", "label": "Kodi", "desc": "家庭影院媒体中心"},
    {"id": "plex", "name": "Plex", "label": "Plex", "desc": "Plex 桌面客户端"},
    {"id": "plex_htpc", "name": "Plex HTPC", "label": "Plex HTPC", "desc": "Plex 电视全屏版"},
    {"id": "safari", "name": "Safari", "label": "Safari", "desc": "浏览器"},
    {"id": "chrome", "name": "Google Chrome", "label": "Chrome", "desc": "浏览器"},
    {"id": "finder", "name": "Finder", "label": "访达", "desc": "文件浏览"},
]


def _run_osascript(script: str, timeout: float = 2.0) -> str:
    if not IS_MACOS:
        return ""
    try:
        res = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return res.stdout.strip()
    except subprocess.TimeoutExpired:
        logger.warning("osascript timed out: %s", script[:80])
        return ""
    except Exception as exc:
        logger.warning("osascript failed: %s", exc)
        return ""


@dataclass
class MacController:
    """Controls macOS mouse, keyboard, volume, and media apps."""

    is_macos: bool = IS_MACOS
    has_quartz: bool = HAS_QUARTZ
    _dragging: bool = False
    _mock_x: float = 960.0
    _mock_y: float = 540.0
    _mock_volume: int = 45
    _mock_muted: bool = False
    _mock_front_app: str = "Infuse"
    _mock_running: List[str] = field(default_factory=lambda: ["Infuse", "Finder"])

    def _get_mouse_pos(self) -> tuple[float, float]:
        if self.has_quartz:
            event = Quartz.CGEventCreate(None)
            loc = CGEventGetLocation(event)
            return float(loc.x), float(loc.y)
        return self._mock_x, self._mock_y

    def _clamp_to_displays(self, x: float, y: float) -> tuple[float, float]:
        if not self.has_quartz:
            return max(0.0, min(3840.0, x)), max(0.0, min(2160.0, y))
        try:
            err, displays, count = Quartz.CGGetActiveDisplayList(16, None, None)
            if err == 0 and count > 0:
                min_x = min_y = float("inf")
                max_x = max_y = float("-inf")
                for d in displays[:count]:
                    b = Quartz.CGDisplayBounds(d)
                    min_x = min(min_x, b.origin.x)
                    min_y = min(min_y, b.origin.y)
                    max_x = max(max_x, b.origin.x + b.size.width - 1)
                    max_y = max(max_y, b.origin.y + b.size.height - 1)
                return max(min_x, min(max_x, x)), max(min_y, min(max_y, y))
        except Exception:
            pass
        return x, y

    def _get_main_display_bounds(self) -> tuple[float, float, float, float]:
        if self.has_quartz:
            try:
                b = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID())
                return float(b.origin.x), float(b.origin.y), float(b.size.width), float(b.size.height)
            except Exception:
                pass
        return 0.0, 0.0, 1920.0, 1080.0

    def get_normalized_cursor(self) -> tuple[float, float]:
        x, y = self._get_mouse_pos()
        ox, oy, w, h = self._get_main_display_bounds()
        rx = (x - ox) / max(1.0, w)
        ry = (y - oy) / max(1.0, h)
        return max(0.0, min(1.0, rx)), max(0.0, min(1.0, ry))

    def move_mouse_abs(self, rx: float, ry: float) -> None:
        rx = max(0.0, min(1.0, float(rx)))
        ry = max(0.0, min(1.0, float(ry)))
        ox, oy, w, h = self._get_main_display_bounds()
        nx = ox + rx * max(1.0, w - 1.0)
        ny = oy + ry * max(1.0, h - 1.0)
        if self.has_quartz:
            pt = CGPointMake(nx, ny)
            if not self._dragging:
                CGAssociateMouseAndMouseCursorPosition(True)
                CGWarpMouseCursorPosition(pt)
            event_type = kCGEventLeftMouseDragged if self._dragging else kCGEventMouseMoved
            ev = CGEventCreateMouseEvent(None, event_type, pt, kCGMouseButtonLeft)
            CGEventPost(kCGHIDEventTap, ev)
        else:
            self._mock_x, self._mock_y = nx, ny

    def click_abs(self, rx: float, ry: float, button: str = "left", count: int = 1) -> None:
        self.move_mouse_abs(rx, ry)
        time.sleep(0.015)
        self.click(button=button, count=count)

    def move_mouse(self, dx: float, dy: float) -> None:
        x, y = self._get_mouse_pos()
        nx, ny = self._clamp_to_displays(x + dx, y + dy)
        if self.has_quartz:
            pt = CGPointMake(nx, ny)
            if not self._dragging:
                CGAssociateMouseAndMouseCursorPosition(True)
                CGWarpMouseCursorPosition(pt)
            event_type = kCGEventLeftMouseDragged if self._dragging else kCGEventMouseMoved
            ev = CGEventCreateMouseEvent(None, event_type, pt, kCGMouseButtonLeft)
            CGEventPost(kCGHIDEventTap, ev)
        else:
            self._mock_x, self._mock_y = nx, ny

    def click(self, button: str = "left", count: int = 1) -> None:
        x, y = self._get_mouse_pos()
        if not self.has_quartz:
            logger.debug("mock click button=%s count=%d at (%.1f, %.1f)", button, count, x, y)
            return
        pt = CGPointMake(x, y)
        if button == "right":
            down_type, up_type, btn = kCGEventRightMouseDown, kCGEventRightMouseUp, kCGMouseButtonRight
        else:
            down_type, up_type, btn = kCGEventLeftMouseDown, kCGEventLeftMouseUp, kCGMouseButtonLeft

        for i in range(1, count + 1):
            down = CGEventCreateMouseEvent(None, down_type, pt, btn)
            CGEventSetIntegerValueField(down, kCGMouseEventClickState, i)
            CGEventPost(kCGHIDEventTap, down)

            up = CGEventCreateMouseEvent(None, up_type, pt, btn)
            CGEventSetIntegerValueField(up, kCGMouseEventClickState, i)
            CGEventPost(kCGHIDEventTap, up)
            if i < count:
                time.sleep(0.03)

    def mouse_down(self, button: str = "left") -> None:
        x, y = self._get_mouse_pos()
        self._dragging = button == "left"
        if not self.has_quartz:
            return
        pt = CGPointMake(x, y)
        ev_type = kCGEventRightMouseDown if button == "right" else kCGEventLeftMouseDown
        btn = kCGMouseButtonRight if button == "right" else kCGMouseButtonLeft
        CGEventPost(kCGHIDEventTap, CGEventCreateMouseEvent(None, ev_type, pt, btn))

    def mouse_up(self, button: str = "left") -> None:
        x, y = self._get_mouse_pos()
        self._dragging = False
        if not self.has_quartz:
            return
        pt = CGPointMake(x, y)
        ev_type = kCGEventRightMouseUp if button == "right" else kCGEventLeftMouseUp
        btn = kCGMouseButtonRight if button == "right" else kCGMouseButtonLeft
        CGEventPost(kCGHIDEventTap, CGEventCreateMouseEvent(None, ev_type, pt, btn))

    def scroll(self, dx: float, dy: float) -> None:
        if not self.has_quartz:
            logger.debug("mock scroll dx=%.1f dy=%.1f", dx, dy)
            return
        ev = CGEventCreateScrollWheelEvent(
            None,
            kCGScrollEventUnitPixel,
            2,
            int(round(dy)),
            int(round(dx)),
        )
        CGEventPost(kCGHIDEventTap, ev)

    def press_key(self, key: str, modifiers: Optional[List[str]] = None) -> bool:
        key_l = key.lower()
        code = KEYCODES.get(key_l)
        if code is None:
            logger.warning("Unknown key: %s", key)
            return False

        mods = [m.lower() for m in (modifiers or [])]
        if not self.has_quartz:
            logger.debug("mock key=%s modifiers=%s", key_l, mods)
            return True

        flags = 0
        if "cmd" in mods or "command" in mods:
            flags |= kCGEventFlagMaskCommand
        if "ctrl" in mods or "control" in mods:
            flags |= kCGEventFlagMaskControl
        if "alt" in mods or "option" in mods:
            flags |= kCGEventFlagMaskAlternate
        if "shift" in mods:
            flags |= kCGEventFlagMaskShift

        down = CGEventCreateKeyboardEvent(None, code, True)
        up = CGEventCreateKeyboardEvent(None, code, False)
        if flags:
            CGEventSetFlags(down, flags)
            CGEventSetFlags(up, flags)
        CGEventPost(kCGHIDEventTap, down)
        time.sleep(0.015)
        CGEventPost(kCGHIDEventTap, up)
        return True

    def type_text(self, text: str) -> None:
        if not text:
            return
        if not self.has_quartz:
            logger.debug("mock type_text: %s", text)
            return
        # Send Unicode chunks directly so Chinese/English/emoji all work cleanly
        for ch in text:
            if ch == "\n":
                self.press_key("enter")
                continue
            down = CGEventCreateKeyboardEvent(None, 0, True)
            CGEventKeyboardSetUnicodeString(down, len(ch), ch)
            CGEventPost(kCGHIDEventTap, down)
            up = CGEventCreateKeyboardEvent(None, 0, False)
            CGEventKeyboardSetUnicodeString(up, len(ch), ch)
            CGEventPost(kCGHIDEventTap, up)
            time.sleep(0.008)

    def get_volume(self) -> Dict[str, object]:
        if not self.is_macos:
            return {"volume": self._mock_volume, "muted": self._mock_muted}
        out = _run_osascript(
            "set v to output volume of (get volume settings)\n"
            "set m to output muted of (get volume settings)\n"
            'return (v as text) & "," & (m as text)'
        )
        try:
            vol_s, mute_s = out.split(",", 1)
            return {"volume": int(vol_s), "muted": mute_s.strip().lower() == "true"}
        except Exception:
            return {"volume": 50, "muted": False}

    def set_volume(self, level: int) -> Dict[str, object]:
        level = max(0, min(100, int(level)))
        if not self.is_macos:
            self._mock_volume = level
            if level > 0:
                self._mock_muted = False
            return {"volume": self._mock_volume, "muted": self._mock_muted}
        _run_osascript(f"set volume output volume {level} without output muted")
        return self.get_volume()

    def adjust_volume(self, delta: int) -> Dict[str, object]:
        cur = self.get_volume()
        return self.set_volume(int(cur["volume"]) + delta)

    def toggle_mute(self) -> Dict[str, object]:
        cur = self.get_volume()
        new_muted = not bool(cur["muted"])
        if not self.is_macos:
            self._mock_muted = new_muted
            return {"volume": self._mock_volume, "muted": self._mock_muted}
        state = "with" if new_muted else "without"
        _run_osascript(f"set volume {state} output muted")
        return self.get_volume()

    def get_frontmost_app(self) -> str:
        if not self.is_macos:
            return self._mock_front_app
        if HAS_APPKIT:
            try:
                app = NSWorkspace.sharedWorkspace().frontmostApplication()
                if app and app.localizedName():
                    return str(app.localizedName())
            except Exception as exc:
                logger.warning("NSWorkspace frontmostApplication failed: %s", exc)
        try:
            res = subprocess.run(
                ["lsappinfo", "info", "-only", "name", "-app", "front"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            out = res.stdout.strip()
            if "=" in out:
                return out.split("=", 1)[1].strip().strip('"')
        except Exception:
            pass
        return "macOS"

    def get_running_apps(self) -> List[str]:
        if not self.is_macos:
            return list(self._mock_running)
        if HAS_APPKIT:
            try:
                apps = NSWorkspace.sharedWorkspace().runningApplications()
                names: List[str] = []
                for a in apps:
                    if a.activationPolicy() == NSApplicationActivationPolicyRegular:
                        name = a.localizedName()
                        if name:
                            names.append(str(name))
                return names
            except Exception as exc:
                logger.warning("NSWorkspace runningApplications failed: %s", exc)
        return []

    def open_app(self, app_name: str) -> Dict[str, object]:
        if not self.is_macos:
            if app_name not in self._mock_running:
                self._mock_running.append(app_name)
            self._mock_front_app = app_name
            return {"ok": True, "app": app_name}
        subprocess.run(["open", "-a", app_name], capture_output=True, check=False)
        return {"ok": True, "app": app_name}

    def quit_app(self, app_name: str) -> Dict[str, object]:
        if not self.is_macos:
            if app_name in self._mock_running:
                self._mock_running.remove(app_name)
            if self._mock_front_app == app_name:
                self._mock_front_app = self._mock_running[0] if self._mock_running else "Finder"
            return {"ok": True, "app": app_name}
        if HAS_APPKIT:
            try:
                target = app_name.lower()
                terminated = False
                for a in NSWorkspace.sharedWorkspace().runningApplications():
                    name = str(a.localizedName() or "")
                    if name.lower() == target:
                        a.terminate()
                        terminated = True
                if terminated:
                    return {"ok": True, "app": app_name}
            except Exception as exc:
                logger.warning("NSWorkspace terminate failed: %s", exc)
        _run_osascript(f'tell application "{app_name}" to quit', timeout=2.0)
        return {"ok": True, "app": app_name}

    def quit_frontmost_app(self) -> Dict[str, object]:
        front = self.get_frontmost_app()
        if front.lower() == "finder":
            return {"ok": False, "reason": "Finder cannot be quit", "app": front}
        return self.quit_app(front)

    def get_status(self) -> Dict[str, object]:
        vol = self.get_volume()
        running = self.get_running_apps()
        running_lower = {r.lower() for r in running}
        apps_status = [
            {
                **app,
                "running": app["name"].lower() in running_lower,
            }
            for app in MANAGED_APPS
        ]
        return {
            "platform": sys.platform,
            "mock_mode": not self.has_quartz,
            "has_quartz": self.has_quartz,
            "accessibility_trusted": check_accessibility_trusted(),
            "executable_realpath": os.path.realpath(sys.executable),
            "frontmost_app": self.get_frontmost_app(),
            "volume": vol["volume"],
            "muted": vol["muted"],
            "apps": apps_status,
        }
