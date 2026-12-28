"""Mac mini TV Remote Web App & WebSocket Server."""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import time
from pathlib import Path
from typing import Any, Dict, Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from controller import MacController
from screen import capture_jpeg_frame

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("mac_remote.server")

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
REMOTE_PIN = os.environ.get("REMOTE_PIN", "").strip()

app = FastAPI(title="Mac mini 遥控器", docs_url=None, redoc_url=None)
controller = MacController()

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _check_pin(pin: Optional[str]) -> bool:
    if not REMOTE_PIN:
        return True
    return (pin or "").strip() == REMOTE_PIN


class AppAction(BaseModel):
    app_name: str


class VolumeAction(BaseModel):
    level: Optional[int] = None
    delta: Optional[int] = None
    toggle_mute: bool = False


class KeyAction(BaseModel):
    key: str
    modifiers: list[str] = []


class TextAction(BaseModel):
    text: str


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/manifest.json")
async def manifest() -> FileResponse:
    return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")


@app.get("/api/status")
async def api_status(pin: Optional[str] = Query(default=None)) -> JSONResponse:
    if not _check_pin(pin):
        raise HTTPException(status_code=401, detail="PIN 错误")
    data = controller.get_status()
    data["pin_required"] = bool(REMOTE_PIN)
    return JSONResponse(data)


@app.post("/api/volume")
async def api_volume(body: VolumeAction, pin: Optional[str] = Query(default=None)) -> JSONResponse:
    if not _check_pin(pin):
        raise HTTPException(status_code=401, detail="PIN 错误")
    if body.toggle_mute:
        res = controller.toggle_mute()
    elif body.level is not None:
        res = controller.set_volume(body.level)
    elif body.delta is not None:
        res = controller.adjust_volume(body.delta)
    else:
        res = controller.get_volume()
    return JSONResponse(res)


@app.post("/api/key")
async def api_key(body: KeyAction, pin: Optional[str] = Query(default=None)) -> JSONResponse:
    if not _check_pin(pin):
        raise HTTPException(status_code=401, detail="PIN 错误")
    ok = controller.press_key(body.key, body.modifiers)
    return JSONResponse({"ok": ok})


@app.post("/api/text")
async def api_text(body: TextAction, pin: Optional[str] = Query(default=None)) -> JSONResponse:
    if not _check_pin(pin):
        raise HTTPException(status_code=401, detail="PIN 错误")
    controller.type_text(body.text)
    return JSONResponse({"ok": True})


@app.post("/api/app/open")
async def api_open_app(body: AppAction, pin: Optional[str] = Query(default=None)) -> JSONResponse:
    if not _check_pin(pin):
        raise HTTPException(status_code=401, detail="PIN 错误")
    res = controller.open_app(body.app_name)
    res["status"] = controller.get_status()
    return JSONResponse(res)


@app.post("/api/app/quit")
async def api_quit_app(body: AppAction, pin: Optional[str] = Query(default=None)) -> JSONResponse:
    if not _check_pin(pin):
        raise HTTPException(status_code=401, detail="PIN 错误")
    res = controller.quit_app(body.app_name)
    res["status"] = controller.get_status()
    return JSONResponse(res)


@app.post("/api/app/quit-frontmost")
async def api_quit_frontmost(pin: Optional[str] = Query(default=None)) -> JSONResponse:
    if not _check_pin(pin):
        raise HTTPException(status_code=401, detail="PIN 错误")
    res = controller.quit_frontmost_app()
    res["status"] = controller.get_status()
    return JSONResponse(res)


@app.get("/api/screen/snapshot")
async def api_screen_snapshot(
    width: int = Query(default=960, ge=320, le=1920),
    quality: int = Query(default=58, ge=25, le=90),
    pin: Optional[str] = Query(default=None),
) -> Response:
    if not _check_pin(pin):
        raise HTTPException(status_code=401, detail="PIN 错误")
    label = "Mac mini" if controller.has_quartz else f"Mac mini · {controller.get_frontmost_app()}"
    frame = await asyncio.to_thread(
        capture_jpeg_frame,
        width=width,
        quality=quality,
        mock_label=label,
        mock_cursor=controller.get_normalized_cursor(),
    )
    return Response(
        content=frame,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/screen/stream")
async def api_screen_stream(
    fps: float = Query(default=8.0, ge=1.0, le=20.0),
    width: int = Query(default=960, ge=320, le=1920),
    quality: int = Query(default=55, ge=25, le=90),
    pin: Optional[str] = Query(default=None),
) -> StreamingResponse:
    if not _check_pin(pin):
        raise HTTPException(status_code=401, detail="PIN 错误")

    interval = 1.0 / fps

    async def frame_generator():
        while True:
            t0 = time.monotonic()
            label = "Mac mini" if controller.has_quartz else f"Mac mini · {controller.get_frontmost_app()}"
            frame = await asyncio.to_thread(
                capture_jpeg_frame,
                width=width,
                quality=quality,
                mock_label=label,
                mock_cursor=controller.get_normalized_cursor(),
            )
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n"
                + f"Content-Length: {len(frame)}\r\n\r\n".encode("ascii")
                + frame
                + b"\r\n"
            )
            elapsed = time.monotonic() - t0
            await asyncio.sleep(max(0.01, interval - elapsed))

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket, pin: Optional[str] = Query(default=None)) -> None:
    if not _check_pin(pin):
        await websocket.close(code=4401)
        return

    await websocket.accept()
    logger.info("Client connected via WebSocket")
    try:
        await websocket.send_json({"type": "status", "data": controller.get_status()})
        while True:
            msg: Dict[str, Any] = await websocket.receive_json()
            mtype = msg.get("type")

            if mtype == "move":
                controller.move_mouse(float(msg.get("dx", 0)), float(msg.get("dy", 0)))
            elif mtype == "move_abs":
                controller.move_mouse_abs(float(msg.get("rx", 0.5)), float(msg.get("ry", 0.5)))
            elif mtype == "click_abs":
                controller.click_abs(
                    float(msg.get("rx", 0.5)),
                    float(msg.get("ry", 0.5)),
                    button=str(msg.get("button", "left")),
                    count=int(msg.get("count", 1)),
                )
            elif mtype == "scroll":
                controller.scroll(float(msg.get("dx", 0)), float(msg.get("dy", 0)))
            elif mtype == "click":
                controller.click(
                    button=str(msg.get("button", "left")),
                    count=int(msg.get("count", 1)),
                )
            elif mtype == "mouse_down":
                controller.mouse_down(str(msg.get("button", "left")))
            elif mtype == "mouse_up":
                controller.mouse_up(str(msg.get("button", "left")))
            elif mtype == "key":
                controller.press_key(
                    str(msg.get("key", "")),
                    list(msg.get("modifiers") or []),
                )
            elif mtype == "text":
                controller.type_text(str(msg.get("text", "")))
            elif mtype == "volume":
                if msg.get("toggle_mute"):
                    vol = controller.toggle_mute()
                elif "level" in msg and msg["level"] is not None:
                    vol = controller.set_volume(int(msg["level"]))
                else:
                    vol = controller.adjust_volume(int(msg.get("delta", 0)))
                await websocket.send_json({"type": "volume", "data": vol})
            elif mtype == "ping":
                await websocket.send_json({"type": "pong"})
            elif mtype == "sync":
                await websocket.send_json({"type": "status", "data": controller.get_status()})
    except WebSocketDisconnect:
        controller.mouse_up("left")
        logger.info("Client disconnected")
    except Exception as exc:
        controller.mouse_up("left")
        logger.warning("WebSocket error: %s", exc)


def get_lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    host = os.environ.get("REMOTE_HOST", "0.0.0.0")
    port = int(os.environ.get("REMOTE_PORT", "8765"))
    lan_ip = get_lan_ip()
    hostname = socket.gethostname()
    local_host = hostname if hostname.endswith(".local") else f"{hostname}.local"

    print("\n========================================")
    print("  Mac mini 电视遥控器服务已启动")
    print(f"  iPhone Safari 打开: http://{lan_ip}:{port}")
    print(f"  或局域网域名访问:   http://{local_host}:{port}")
    if REMOTE_PIN:
        print("  访问保护: 已启用 PIN 码")
    if not controller.has_quartz:
        print("  [提示] 当前非 macOS 或缺少 Quartz，运行在模拟模式")
    print("========================================\n")

    uvicorn.run(app, host=host, port=port, log_level="warning")
