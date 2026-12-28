# Mac mini 电视遥控器（iPhone PWA + 无线触控板）

专为 **Mac mini 接电视 + 网关** 场景打造的免费局域网遥控器，适配 **Infuse / Kodi / Plex**，iPhone 添加到主屏幕后体验和原生 Remote Mouse / Apple TV 遥控器一致，**永久免费、无需开发者账号、永不过期**。

## 核心功能

1. **遥控器面板（适配 Infuse / Kodi / Plex）**
   - Apple TV 风格大圆形方向键（支持长按连发）+ OK 确认
   - 返回（`ESC`）、播放/暂停（`Space`）、全屏切换（`F` / `⌃⌘F`）、**一键退出当前播放器**
   - 看剧快捷条：快退、快进、切字幕（`S`）、切音轨（`A`）、信息（`I`）、菜单（`M`）、切换应用（`⌘Tab`）
   - 实时同步 Mac mini 音量滑块 + 静音 / 音量增减
2. **无线触控板（Remote Mouse 模式）**
   - 单指滑动（带加速度曲线，可在设置调节灵敏度）、轻点左键、双击打开、双击按住拖拽
   - 双指轻点右键、双指上下/左右平滑滚动
   - 底部左/右键、手机键盘输入中英文发送到 Mac、快捷组合键（`⌘W`、`⌘Q`、`ESC`、`退格`、`回车`）
3. **实时桌面预览（看桌面直接点）**
   - 在 iPhone 上实时查看 Mac mini 桌面画面（支持流畅 / 高清切换、暂停/恢复）
   - 直接点击画面映射点击 Mac 桌面、双击打开、切换右键点击、双指上下滚动
   - 切换离开「桌面」页时自动停止推流，不占用 Mac mini CPU
4. **播放器管理 & 网关保护**
   - 一键打开 / 切到前台 / 关闭 **Infuse、Kodi、Plex、Plex HTPC、Safari、Chrome、访达**
   - 刻意**不包含关机/睡眠按钮**，防止误触导致 Mac mini 网关断网

---

## 在 Mac mini 上部署（3 分钟搞定）

### 1. 复制项目并启动
把 `mac-remote` 文件夹放到 Mac mini 上（例如 `~/mac-remote`），打开终端运行：

```bash
cd ~/mac-remote
chmod +x start.sh install_launchagent.sh uninstall_launchagent.sh
./start.sh
```

启动后终端会打印访问地址，例如：
```
iPhone Safari 打开: http://192.168.1.10:8765
或局域网域名访问:   http://Mac-mini.local:8765
```

### 2. 授予 macOS 权限（首次必做）
前往 **系统设置 → 隐私与安全性**：
1. **辅助功能**：勾选你用来启动脚本的「终端」（如果用开机自启，也把 `.venv/bin/python` 拖进去勾选），用于控制鼠标移动与键盘按键。
2. **屏幕录制**：同样勾选「终端」或 `.venv/bin/python`，用于「桌面」标签页实时预览 Mac mini 画面。
3. **自动化**：首次点击音量或打开/关闭播放器时，弹窗点「允许」即可。

### 3. 在 iPhone 上添加到主屏幕（变成原生 App）
1. 用 iPhone **Safari** 打开上面打印的地址（如 `http://192.168.1.10:8765`）。
2. 点底部中间的 **分享按钮** → 选择 **「添加到主屏幕」** → 点「添加」。
3. 以后从桌面点击 **Mac遥控** 图标，就会全屏无地址栏直接打开！

### 4. 设置开机自启（推荐）
确认一切正常后，按 `Ctrl+C` 停止手动运行，执行：
```bash
./install_launchagent.sh
```
之后 Mac mini 重启也会自动在后台运行。如需卸载自启，运行 `./uninstall_launchagent.sh`。

---

## 可选配置（环境变量）
- `REMOTE_PORT=8765`：自定义端口
- `REMOTE_PIN=1234`：开启 PIN 码访问保护（设置后在 iPhone 右上角 ⚙ 填入相同 PIN 即可）
