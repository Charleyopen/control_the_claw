# 蓝牙 → OpenClaw 极简中转站

对着蓝牙麦克风说话，把内容发到本机 OpenClaw，用语音控制电脑里的 OpenClaw。

## 原理

- **输入**：系统默认麦克风（在 macOS 里把蓝牙耳机/麦克风设为输入设备即可）
- **识别**：Google 语音识别（需联网，支持中文）
- **输出**：本机已安装的 `openclaw` 命令行，或 Gateway HTTP API

## 准备

1. **蓝牙设备**：在系统设置里连接蓝牙耳机/麦克风，并设为默认输入。
2. **本机 OpenClaw**：已安装并可运行 `openclaw agent --message "xxx"`（或在 PATH 里）。
3. **Python 3**：建议 3.9+。

## 安装与运行

```bash
cd bt-openclaw-relay
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 图形界面（推荐）

```bash
python relay_gui.py
```

- **状态区**：当前麦克风设备名称、OpenClaw 连接状态（就绪/未连接）、当前阶段（就绪 / 录音中 / 识别中 / 发送中 / 成功 / 失败）。
- **设备传输与日志**：每次识别出的文字会以「设备传输: 「…」」显示；发送结果与错误会一并记录。
- **开始录音**：点击后录满约 6 秒，自动识别并发送到 OpenClaw；可点「刷新状态」更新设备和 OpenClaw 状态。

### 命令行

```bash
python relay.py
```

运行后：**按回车开始录音**，录满约 6 秒后自动识别并发送到 OpenClaw。可重复按回车继续下一次。

## 环境变量（可选）

| 变量 | 说明 | 默认 |
|------|------|------|
| `RELAY_RECORD_SECONDS` | 每次录音秒数 | `6` |
| `OPENCLAW_GATEWAY` | Gateway 地址（HTTP 模式） | `http://127.0.0.1:18789` |
| `OPENCLAW_GATEWAY_TOKEN` | Gateway Token；设置了则走 HTTP，否则走 CLI | 空 |

- **不设 Token**：用本机 `openclaw` 命令发送（`openclaw agent --message "..."`）。
- **设了 Token**：用 Gateway 的 `/v1/chat/completions` 发送（需在 OpenClaw 配置里开启该端点）。

## 依赖说明

- `sounddevice`：从系统默认麦克风录音（会用到 PortAudio）。
- `SpeechRecognition` + Google：免费、支持中文，需联网。
- 若需离线识别，可自行改用其他引擎（如 Vosk、Whisper 等），在 `speech_to_text()` 里替换即可。

## 许可

随意使用与修改。
