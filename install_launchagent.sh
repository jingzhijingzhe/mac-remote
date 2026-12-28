#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
PLIST_DIR="$HOME/Library/LaunchAgents"
PLIST_PATH="$PLIST_DIR/com.local.mac-remote.plist"
LOG_DIR="$HOME/Library/Logs/mac-remote"

mkdir -p "$PLIST_DIR" "$LOG_DIR"

if [ ! -d "$DIR/.venv" ]; then
  python3 -m venv "$DIR/.venv"
fi
"$DIR/.venv/bin/pip" install -q -r "$DIR/requirements.txt"

REMOTE_PORT="${REMOTE_PORT:-8765}"
REMOTE_PIN="${REMOTE_PIN:-}"

cat > "$PLIST_PATH" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.local.mac-remote</string>
  <key>ProgramArguments</key>
  <array>
    <string>$DIR/.venv/bin/python</string>
    <string>$DIR/server.py</string>
  </array>
  <key>WorkingDirectory</key>
  <string>$DIR</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>REMOTE_PORT</key>
    <string>$REMOTE_PORT</string>
    <key>REMOTE_PIN</key>
    <string>$REMOTE_PIN</string>
  </dict>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardOutPath</key>
  <string>$LOG_DIR/stdout.log</string>
  <key>StandardErrorPath</key>
  <string>$LOG_DIR/stderr.log</string>
</dict>
</plist>
EOF

launchctl unload "$PLIST_PATH" 2>/dev/null || true
launchctl load "$PLIST_PATH"

echo "已安装并启动开机自启服务: $PLIST_PATH"
echo "日志路径: $LOG_DIR/stdout.log"
echo "如鼠标/键盘无响应，请前往 系统设置 -> 隐私与安全性 -> 辅助功能，添加终端或 $DIR/.venv/bin/python"
