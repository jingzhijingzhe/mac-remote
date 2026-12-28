(() => {
  const state = {
    ws: null,
    connected: false,
    sensitivity: parseFloat(localStorage.getItem("mr_sens") || "1.8"),
    scrollSpeed: parseFloat(localStorage.getItem("mr_scroll") || "1.2"),
    pin: localStorage.getItem("mr_pin") || "",
    muted: false,
    volume: 50,
    apps: [],
    frontmost: "Mac mini",
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => document.querySelectorAll(sel);

  let toastTimer = null;
  function showToast(msg) {
    const el = $("#toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 1600);
  }

  function haptic() {
    if (navigator.vibrate) navigator.vibrate(10);
  }

  function qsPin() {
    return state.pin ? `?pin=${encodeURIComponent(state.pin)}` : "";
  }

  function wsSend(payload) {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify(payload));
      return true;
    }
    return false;
  }

  async function apiPost(path, body = {}) {
    const res = await fetch(`${path}${qsPin()}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (res.status === 401) {
      showToast("PIN 码错误，请在右上角设置");
      throw new Error("Unauthorized");
    }
    return res.json();
  }

  function updateConnectionUI(ok) {
    state.connected = ok;
    $("#conn-dot").classList.toggle("connected", ok);
    $("#conn-text").textContent = ok ? "已连接" : "重连中";
  }

  function applyVolumeUI(vol, muted) {
    state.volume = vol;
    state.muted = muted;
    $("#vol-slider").value = vol;
    $("#vol-val").textContent = muted ? "静音" : `${vol}%`;
    $("#btn-mute").classList.toggle("muted", muted);
    $("#btn-mute").textContent = muted ? "🔇" : "🔊";
  }

  function applyStatus(data) {
    if (!data) return;
    if (data.frontmost_app) {
      state.frontmost = data.frontmost_app;
      $("#front-app").textContent = data.frontmost_app;
    }
    if (typeof data.volume === "number") {
      applyVolumeUI(data.volume, !!data.muted);
    }
    if (Array.isArray(data.apps)) {
      state.apps = data.apps;
      renderApps();
    }
    const banner = $("#perm-banner");
    if (banner) {
      if (data.accessibility_trusted === false) {
        const exe = data.executable_realpath || "Python";
        banner.textContent = `⚠ 缺少 macOS「辅助功能」权限，鼠标/键盘无法生效。请在 Mac 系统设置 → 隐私与安全性 → 辅助功能 中添加并勾选：${exe}（勾选后重启服务）`;
        banner.style.display = "block";
      } else {
        banner.style.display = "none";
      }
    }
  }

  function renderApps() {
    const container = $("#app-list");
    container.innerHTML = "";
    state.apps.forEach((app) => {
      const item = document.createElement("div");
      item.className = "app-item";
      item.innerHTML = `
        <div class="app-meta">
          <div class="app-title">
            <span class="app-running-dot ${app.running ? "on" : ""}"></span>
            <span>${app.label}</span>
          </div>
          <div class="app-desc">${app.desc}</div>
        </div>
        <div class="app-btns">
          <button class="btn btn-primary" data-act="open">打开</button>
          <button class="btn btn-danger" data-act="quit">关闭</button>
        </div>
      `;
      item.querySelector('[data-act="open"]').addEventListener("click", async () => {
        haptic();
        try {
          const r = await apiPost("/api/app/open", { app_name: app.name });
          applyStatus(r.status);
          showToast(`已打开 ${app.label}`);
        } catch {}
      });
      item.querySelector('[data-act="quit"]').addEventListener("click", async () => {
        haptic();
        try {
          const r = await apiPost("/api/app/quit", { app_name: app.name });
          applyStatus(r.status);
          showToast(`已关闭 ${app.label}`);
        } catch {}
      });
      container.appendChild(item);
    });
  }

  function connectWS() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const url = `${proto}://${location.host}/ws${qsPin()}`;
    const ws = new WebSocket(url);
    state.ws = ws;

    ws.onopen = () => {
      updateConnectionUI(true);
    };

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "status") {
          applyStatus(msg.data);
        } else if (msg.type === "volume" && msg.data) {
          applyVolumeUI(msg.data.volume, !!msg.data.muted);
        }
      } catch {}
    };

    ws.onclose = (ev) => {
      updateConnectionUI(false);
      if (ev.code === 4401) {
        showToast("需要输入正确 PIN 码");
        openSettings();
        return;
      }
      setTimeout(connectWS, 1500);
    };

    ws.onerror = () => {
      ws.close();
    };
  }

  // Tab switching
  let currentTab = "remote";
  $$(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      currentTab = target;
      $$(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
      $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${target}`));
      if (target === "apps") wsSend({ type: "sync" });
      if (target === "screen") {
        startScreenStream();
      } else {
        stopScreenStream();
      }
    });
  });

  // Key buttons with optional press-and-hold repeat
  function sendKey(key, modsStr) {
    const modifiers = modsStr ? modsStr.split(",").map((s) => s.trim()).filter(Boolean) : [];
    haptic();
    if (!wsSend({ type: "key", key, modifiers })) {
      apiPost("/api/key", { key, modifiers }).catch(() => {});
    }
  }

  $$("[data-key]").forEach((el) => {
    const key = el.dataset.key;
    const mods = el.dataset.mods || "";
    const repeatable = el.dataset.repeat === "1";

    if (!repeatable) {
      el.addEventListener("click", () => sendKey(key, mods));
      return;
    }

    let holdTimeout = null;
    let holdInterval = null;
    let firedByTouch = false;

    const startHold = (e) => {
      if (e.type === "touchstart") firedByTouch = true;
      if (e.type === "mousedown" && firedByTouch) return;
      sendKey(key, mods);
      holdTimeout = setTimeout(() => {
        holdInterval = setInterval(() => sendKey(key, mods), 130);
      }, 360);
    };

    const stopHold = () => {
      clearTimeout(holdTimeout);
      clearInterval(holdInterval);
    };

    el.addEventListener("touchstart", startHold, { passive: true });
    el.addEventListener("touchend", stopHold);
    el.addEventListener("touchcancel", stopHold);
    el.addEventListener("mousedown", startHold);
    el.addEventListener("mouseup", stopHold);
    el.addEventListener("mouseleave", stopHold);
  });

  // Quit frontmost app
  async function quitFrontmost() {
    haptic();
    try {
      const r = await apiPost("/api/app/quit-frontmost");
      if (r.ok) {
        showToast(`已退出 ${r.app}`);
      } else {
        showToast("当前为访达，无法退出");
      }
      if (r.status) applyStatus(r.status);
    } catch {}
  }

  $("#btn-quit-front").addEventListener("click", quitFrontmost);
  $("#btn-quit-front-2").addEventListener("click", quitFrontmost);
  $("#btn-quit-front-3").addEventListener("click", quitFrontmost);

  // Live Desktop Screen Preview
  const screenImg = $("#screen-img");
  const screenStage = $("#screen-stage");
  const screenOverlay = $("#screen-overlay");
  const screenRipple = $("#screen-ripple");
  const screenCfg = {
    streaming: false,
    paused: false,
    button: "left",
    hd: false,
    lastTapTime: 0,
    lastTapX: 0,
    lastTapY: 0,
    twoFingerY: 0,
    twoFingerX: 0,
    isTwoFinger: false,
  };

  function screenStreamUrl() {
    const fps = screenCfg.hd ? 5 : 8;
    const width = screenCfg.hd ? 1440 : 960;
    const quality = screenCfg.hd ? 68 : 55;
    const pinPart = state.pin ? `&pin=${encodeURIComponent(state.pin)}` : "";
    return `/api/screen/stream?fps=${fps}&width=${width}&quality=${quality}${pinPart}&_t=${Date.now()}`;
  }

  function startScreenStream() {
    if (screenCfg.paused) return;
    screenCfg.streaming = true;
    screenOverlay.textContent = "正在连接桌面画面…";
    screenOverlay.classList.remove("hidden");
    screenImg.src = screenStreamUrl();
  }

  function stopScreenStream() {
    screenCfg.streaming = false;
    screenImg.removeAttribute("src");
  }

  screenImg.addEventListener("load", () => {
    if (screenCfg.streaming) screenOverlay.classList.add("hidden");
  });

  screenImg.addEventListener("error", () => {
    if (!screenCfg.streaming) return;
    screenOverlay.textContent = "画面加载失败，点击暂停/恢复重试";
    screenOverlay.classList.remove("hidden");
  });

  $("#btn-screen-left").addEventListener("click", () => {
    screenCfg.button = "left";
    $("#btn-screen-left").classList.add("active");
    $("#btn-screen-right").classList.remove("active");
  });

  $("#btn-screen-right").addEventListener("click", () => {
    screenCfg.button = "right";
    $("#btn-screen-right").classList.add("active");
    $("#btn-screen-left").classList.remove("active");
  });

  $("#btn-screen-quality").addEventListener("click", () => {
    screenCfg.hd = !screenCfg.hd;
    $("#btn-screen-quality").textContent = screenCfg.hd ? "画质: 高清" : "画质: 流畅";
    if (currentTab === "screen" && !screenCfg.paused) {
      startScreenStream();
    }
  });

  $("#btn-screen-toggle").addEventListener("click", () => {
    screenCfg.paused = !screenCfg.paused;
    $("#btn-screen-toggle").textContent = screenCfg.paused ? "▶ 恢复" : "⏸ 暂停";
    if (screenCfg.paused) {
      stopScreenStream();
      screenOverlay.textContent = "画面已暂停";
      screenOverlay.classList.remove("hidden");
    } else {
      startScreenStream();
    }
  });

  function showScreenRipple(clientX, clientY) {
    const stRect = screenStage.getBoundingClientRect();
    screenRipple.style.left = `${clientX - stRect.left}px`;
    screenRipple.style.top = `${clientY - stRect.top}px`;
    screenRipple.classList.remove("pop");
    screenRipple.classList.add("show");
    requestAnimationFrame(() => {
      screenRipple.classList.remove("show");
      screenRipple.classList.add("pop");
    });
  }

  function mapClientToScreen(clientX, clientY) {
    const rect = screenImg.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    if (clientX < rect.left || clientX > rect.right || clientY < rect.top || clientY > rect.bottom) {
      return null;
    }
    return {
      rx: Math.max(0, Math.min(1, (clientX - rect.left) / rect.width)),
      ry: Math.max(0, Math.min(1, (clientY - rect.top) / rect.height)),
    };
  }

  function handleScreenTap(clientX, clientY) {
    const pos = mapClientToScreen(clientX, clientY);
    if (!pos) return;
    haptic();
    showScreenRipple(clientX, clientY);
    const now = performance.now();
    const isDouble =
      screenCfg.button === "left" &&
      now - screenCfg.lastTapTime < 300 &&
      Math.hypot(clientX - screenCfg.lastTapX, clientY - screenCfg.lastTapY) < 28;

    screenCfg.lastTapTime = isDouble ? 0 : now;
    screenCfg.lastTapX = clientX;
    screenCfg.lastTapY = clientY;

    wsSend({
      type: "click_abs",
      rx: pos.rx,
      ry: pos.ry,
      button: screenCfg.button,
      count: isDouble ? 2 : 1,
    });
  }

  let screenTouchStartX = 0;
  let screenTouchStartY = 0;
  let screenTouchMoved = 0;

  screenStage.addEventListener("touchstart", (e) => {
    if (e.touches.length === 1) {
      screenCfg.isTwoFinger = false;
      screenTouchStartX = e.touches[0].clientX;
      screenTouchStartY = e.touches[0].clientY;
      screenTouchMoved = 0;
    } else if (e.touches.length >= 2) {
      e.preventDefault();
      screenCfg.isTwoFinger = true;
      screenCfg.twoFingerX = (e.touches[0].clientX + e.touches[1].clientX) / 2;
      screenCfg.twoFingerY = (e.touches[0].clientY + e.touches[1].clientY) / 2;
    }
  }, { passive: false });

  screenStage.addEventListener("touchmove", (e) => {
    if (e.touches.length === 1 && !screenCfg.isTwoFinger) {
      const dx = e.touches[0].clientX - screenTouchStartX;
      const dy = e.touches[0].clientY - screenTouchStartY;
      screenTouchMoved = Math.max(screenTouchMoved, Math.hypot(dx, dy));
    } else if (e.touches.length >= 2) {
      e.preventDefault();
      const cx = (e.touches[0].clientX + e.touches[1].clientX) / 2;
      const cy = (e.touches[0].clientY + e.touches[1].clientY) / 2;
      const dx = (cx - screenCfg.twoFingerX) * state.scrollSpeed * 1.4;
      const dy = (cy - screenCfg.twoFingerY) * state.scrollSpeed * 1.4;
      screenCfg.twoFingerX = cx;
      screenCfg.twoFingerY = cy;
      if (Math.abs(dx) > 0.2 || Math.abs(dy) > 0.2) {
        wsSend({ type: "scroll", dx, dy });
      }
    }
  }, { passive: false });

  screenStage.addEventListener("touchend", (e) => {
    if (e.touches.length === 0) {
      if (!screenCfg.isTwoFinger && screenTouchMoved < 14) {
        e.preventDefault();
        const t = e.changedTouches[0];
        handleScreenTap(t.clientX, t.clientY);
      }
      screenCfg.isTwoFinger = false;
    }
  }, { passive: false });

  screenStage.addEventListener("click", (e) => {
    // Desktop browser click fallback
    if (e.pointerType === "touch") return;
    handleScreenTap(e.clientX, e.clientY);
  });

  // Volume controls
  let volDebounce = null;
  $("#vol-slider").addEventListener("input", (e) => {
    const v = parseInt(e.target.value, 10);
    $("#vol-val").textContent = `${v}%`;
    clearTimeout(volDebounce);
    volDebounce = setTimeout(() => {
      wsSend({ type: "volume", level: v });
    }, 35);
  });

  $("#btn-vol-down").addEventListener("click", () => {
    haptic();
    wsSend({ type: "volume", delta: -6 });
  });
  $("#btn-vol-up").addEventListener("click", () => {
    haptic();
    wsSend({ type: "volume", delta: 6 });
  });
  $("#btn-mute").addEventListener("click", () => {
    haptic();
    wsSend({ type: "volume", toggle_mute: true });
  });

  // Sync button
  $("#btn-sync").addEventListener("click", () => {
    haptic();
    wsSend({ type: "sync" });
    showToast("已刷新状态");
  });

  // Trackpad buttons & keyboard input
  $("#btn-left-click").addEventListener("click", () => {
    haptic();
    wsSend({ type: "click", button: "left", count: 1 });
  });
  $("#btn-right-click").addEventListener("click", () => {
    haptic();
    wsSend({ type: "click", button: "right", count: 1 });
  });

  $("#kb-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = $("#kb-input");
    const text = input.value;
    if (!text) return;
    if (!wsSend({ type: "text", text })) {
      apiPost("/api/text", { text }).catch(() => {});
    }
    input.value = "";
    showToast("已发送文字");
  });

  // High-responsiveness Trackpad Gestures
  const pad = $("#trackpad");
  const tp = {
    activeCount: 0,
    maxTouches: 0,
    startTime: 0,
    movedDist: 0,
    lastX: 0,
    lastY: 0,
    lastTapTime: 0,
    isDragging: false,
  };

  function avgTouch(touches) {
    let x = 0;
    let y = 0;
    for (let i = 0; i < touches.length; i++) {
      x += touches[i].clientX;
      y += touches[i].clientY;
    }
    return { x: x / touches.length, y: y / touches.length };
  }

  pad.addEventListener("touchstart", (e) => {
    e.preventDefault();
    const now = performance.now();
    const count = e.touches.length;
    tp.activeCount = count;
    tp.maxTouches = Math.max(tp.maxTouches, count);
    const pos = avgTouch(e.touches);
    tp.lastX = pos.x;
    tp.lastY = pos.y;

    if (count === 1) {
      tp.startTime = now;
      tp.movedDist = 0;
      // Double-tap-and-hold initiates drag
      if (now - tp.lastTapTime < 240) {
        tp.isDragging = true;
        pad.classList.add("dragging");
        wsSend({ type: "mouse_down", button: "left" });
      }
    }
  }, { passive: false });

  pad.addEventListener("touchmove", (e) => {
    e.preventDefault();
    const count = e.touches.length;
    const pos = avgTouch(e.touches);
    const rawDx = pos.x - tp.lastX;
    const rawDy = pos.y - tp.lastY;
    tp.lastX = pos.x;
    tp.lastY = pos.y;
    tp.movedDist += Math.hypot(rawDx, rawDy);

    if (count === 1) {
      const speed = Math.hypot(rawDx, rawDy);
      const accel = 1 + Math.min(speed / 18, 1.45);
      const dx = rawDx * state.sensitivity * accel;
      const dy = rawDy * state.sensitivity * accel;
      if (Math.abs(dx) > 0.1 || Math.abs(dy) > 0.1) {
        wsSend({ type: "move", dx, dy });
      }
    } else if (count >= 2) {
      const dx = rawDx * state.scrollSpeed * 1.4;
      const dy = rawDy * state.scrollSpeed * 1.4;
      if (Math.abs(dx) > 0.2 || Math.abs(dy) > 0.2) {
        wsSend({ type: "scroll", dx, dy });
      }
    }
  }, { passive: false });

  pad.addEventListener("touchend", (e) => {
    e.preventDefault();
    const now = performance.now();
    if (e.touches.length === 0) {
      if (tp.isDragging) {
        wsSend({ type: "mouse_up", button: "left" });
        tp.isDragging = false;
        pad.classList.remove("dragging");
        // If user double-tapped without moving, emit a clean double-click
        if (tp.movedDist < 8) {
          wsSend({ type: "click", button: "left", count: 2 });
        }
        tp.lastTapTime = 0;
      } else {
        const dt = now - tp.startTime;
        if (dt < 260 && tp.movedDist < 10) {
          if (tp.maxTouches >= 2) {
            haptic();
            wsSend({ type: "click", button: "right", count: 1 });
          } else {
            wsSend({ type: "click", button: "left", count: 1 });
            tp.lastTapTime = now;
          }
        }
      }
      tp.maxTouches = 0;
      tp.activeCount = 0;
    } else {
      const pos = avgTouch(e.touches);
      tp.lastX = pos.x;
      tp.lastY = pos.y;
    }
  }, { passive: false });

  // Settings Modal
  function openSettings() {
    $("#sens-slider").value = state.sensitivity;
    $("#sens-val").textContent = `${state.sensitivity.toFixed(1)}x`;
    $("#scroll-slider").value = state.scrollSpeed;
    $("#scroll-val").textContent = `${state.scrollSpeed.toFixed(1)}x`;
    $("#pin-input").value = state.pin;
    $("#settings-modal").classList.add("open");
  }

  $("#btn-settings").addEventListener("click", openSettings);
  $("#btn-close-settings").addEventListener("click", () => $("#settings-modal").classList.remove("open"));
  $("#sens-slider").addEventListener("input", (e) => {
    $("#sens-val").textContent = `${parseFloat(e.target.value).toFixed(1)}x`;
  });
  $("#scroll-slider").addEventListener("input", (e) => {
    $("#scroll-val").textContent = `${parseFloat(e.target.value).toFixed(1)}x`;
  });
  $("#btn-save-settings").addEventListener("click", () => {
    state.sensitivity = parseFloat($("#sens-slider").value);
    state.scrollSpeed = parseFloat($("#scroll-slider").value);
    const newPin = $("#pin-input").value.trim();
    const pinChanged = newPin !== state.pin;
    state.pin = newPin;
    localStorage.setItem("mr_sens", String(state.sensitivity));
    localStorage.setItem("mr_scroll", String(state.scrollSpeed));
    localStorage.setItem("mr_pin", state.pin);
    $("#settings-modal").classList.remove("open");
    showToast("设置已保存");
    if (pinChanged && state.ws) {
      state.ws.close();
      connectWS();
    }
  });

  // Periodic keepalive & sync
  setInterval(() => {
    if (state.connected) wsSend({ type: "ping" });
  }, 25000);

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      stopScreenStream();
    } else {
      if (state.connected) wsSend({ type: "sync" });
      if (currentTab === "screen" && !screenCfg.paused) startScreenStream();
    }
  });

  connectWS();
})();
