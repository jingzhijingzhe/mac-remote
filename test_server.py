"""Smoke tests for Mac mini TV Remote HTTP & WebSocket endpoints."""

from fastapi.testclient import TestClient

from server import app

client = TestClient(app)


def test_index_and_manifest():
    r = client.get("/")
    assert r.status_code == 200
    assert "Mac mini 遥控器" in r.text

    m = client.get("/manifest.json")
    assert m.status_code == 200
    assert m.json()["display"] == "standalone"


def test_status_volume_and_apps():
    r = client.get("/api/status")
    assert r.status_code == 200
    data = r.json()
    app_names = [a["name"] for a in data["apps"]]
    assert "Infuse" in app_names
    assert "Kodi" in app_names
    assert "Plex" in app_names

    v = client.post("/api/volume", json={"level": 62})
    assert v.status_code == 200
    assert v.json()["volume"] == 62

    v2 = client.post("/api/volume", json={"toggle_mute": True})
    assert v2.json()["muted"] is True

    op = client.post("/api/app/open", json={"app_name": "Kodi"})
    assert op.status_code == 200
    assert op.json()["status"]["frontmost_app"] == "Kodi"

    q = client.post("/api/app/quit-frontmost")
    assert q.status_code == 200
    assert q.json()["ok"] is True
    assert q.json()["app"] == "Kodi"


def test_websocket_control_flow():
    with client.websocket_connect("/ws") as ws:
        init_msg = ws.receive_json()
        assert init_msg["type"] == "status"

        ws.send_json({"type": "move", "dx": 12.5, "dy": -4.0})
        ws.send_json({"type": "click", "button": "left", "count": 1})
        ws.send_json({"type": "scroll", "dx": 0, "dy": -20})
        ws.send_json({"type": "key", "key": "space", "modifiers": []})
        ws.send_json({"type": "key", "key": "q", "modifiers": ["cmd"]})
        ws.send_json({"type": "text", "text": "测试电影"})

        ws.send_json({"type": "volume", "level": 35})
        vol_msg = ws.receive_json()
        assert vol_msg == {"type": "volume", "data": {"volume": 35, "muted": False}}

        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_screen_snapshot_and_abs_click():
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "click_abs", "rx": 0.25, "ry": 0.75, "button": "left", "count": 1})
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}

    snap = client.get("/api/screen/snapshot?width=640&quality=50")
    assert snap.status_code == 200
    assert snap.headers["content-type"] == "image/jpeg"
    assert snap.content[:2] == b"\xff\xd8"  # Valid JPEG header

