#!/usr/bin/env python3
"""
极简中转：蓝牙麦克风 → 语音识别 → 本机 OpenClaw。
使用系统默认麦克风（在系统设置里把蓝牙设备设为输入即可）。
"""
import os
import subprocess
import sys
import tempfile

import numpy as np
import requests
import sounddevice as sd
import speech_recognition as sr

# 可选：用环境变量切到 HTTP 模式
OPENCLAW_GATEWAY = os.environ.get("OPENCLAW_GATEWAY", "http://127.0.0.1:18789")
OPENCLAW_TOKEN = os.environ.get("OPENCLAW_GATEWAY_TOKEN", "")
RECORD_SECONDS = int(os.environ.get("RELAY_RECORD_SECONDS", "6"))
SAMPLE_RATE = 16000  # 语音识别常用 16k


def get_default_input_device_name() -> str:
    """获取系统当前默认麦克风设备名称，供 GUI 显示。"""
    try:
        dev = sd.query_devices(kind="input")
        return dev.get("name", "未知设备") if isinstance(dev, dict) else "未知设备"
    except Exception:
        return "无法获取"


def check_openclaw_status() -> tuple[str, bool]:
    """
    检查 OpenClaw 是否可用。返回 (状态描述, 是否可用)。
    """
    if OPENCLAW_TOKEN and OPENCLAW_GATEWAY:
        try:
            base = OPENCLAW_GATEWAY.rstrip("/").split("/v1")[0] or OPENCLAW_GATEWAY.rstrip("/")
            r = requests.get(base, timeout=3)
            return ("已连接 (HTTP)", r.status_code < 500)
        except requests.RequestException as e:
            err = str(e).split(":")[-1].strip() if ":" in str(e) else str(e)
            return (f"未连接: {err[:30]}", False)
    try:
        subprocess.run(
            ["openclaw", "--version"],
            capture_output=True,
            timeout=5,
        )
        return ("已就绪 (CLI)", True)
    except FileNotFoundError:
        return ("未找到 openclaw 命令", False)
    except subprocess.TimeoutExpired:
        return ("超时", False)
    except Exception as e:
        return (f"异常: {e}", False)


def record_audio(duration_sec: int, sample_rate: int) -> bytes:
    """从系统默认麦克风录制一段音频，返回 WAV 原始字节。"""
    channels = 1
    blocks = []
    def callback(indata, _frames, _time, _status):
        blocks.append(indata.copy())

    with sd.InputStream(
        samplerate=sample_rate,
        channels=channels,
        dtype="int16",
        blocksize=int(sample_rate * 0.2),
        callback=callback,
    ):
        sd.sleep(duration_sec * 1000)

    audio = np.concatenate(blocks, axis=0)
    # 简单 WAV 头 + 数据
    n = len(audio) * 2
    wav = (
        b"RIFF" + (n + 36).to_bytes(4, "little") + b"WAVE"
        b"fmt \x10\x00\x00\x00\x01\x00\x01\x00"  # fmt chunk: 16, PCM, mono
        + sample_rate.to_bytes(4, "little")
        + (sample_rate * 2).to_bytes(4, "little")
        + b"\x02\x00\x10\x00"
        b"data" + n.to_bytes(4, "little")
        + audio.tobytes()
    )
    return wav


def speech_to_text(wav_bytes: bytes, lang: str = "zh-CN") -> str:
    """语音转文字，默认用 Google（需联网）。"""
    r = sr.Recognizer()
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        f.write(wav_bytes)
        path = f.name
    try:
        with sr.AudioFile(path) as source:
            audio = r.record(source)
        return r.recognize_google(audio, language=lang)
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as e:
        print(f"语音识别请求失败: {e}", file=sys.stderr)
        return ""
    finally:
        try:
            os.unlink(path)
        except Exception:
            pass


def send_to_openclaw_cli(text: str) -> bool:
    """通过本机 openclaw 命令行发送消息。"""
    try:
        subprocess.run(
            ["openclaw", "agent", "--message", text],
            check=True,
            timeout=120,
            capture_output=False,
        )
        return True
    except FileNotFoundError:
        print("未找到 openclaw 命令，请安装并确保在 PATH 中。", file=sys.stderr)
        return False
    except subprocess.CalledProcessError as e:
        print(f"openclaw 执行失败: {e}", file=sys.stderr)
        return False


def send_to_openclaw_http(text: str) -> bool:
    """通过 Gateway HTTP 发送到 OpenClaw（需网关开启 chatCompletions 并配置 token）。"""
    url = f"{OPENCLAW_GATEWAY.rstrip('/')}/v1/chat/completions"
    headers = {"Content-Type": "application/json"}
    if OPENCLAW_TOKEN:
        headers["Authorization"] = f"Bearer {OPENCLAW_TOKEN}"
    payload = {
        "model": "openclaw",
        "messages": [{"role": "user", "content": text}],
    }
    try:
        r = requests.post(url, json=payload, headers=headers, timeout=60)
        if r.status_code == 200:
            return True
        print(f"OpenClaw HTTP 错误: {r.status_code} {r.text[:200]}", file=sys.stderr)
        return False
    except requests.RequestException as e:
        print(f"请求失败: {e}", file=sys.stderr)
        return False


def send_to_openclaw(text: str) -> bool:
    if OPENCLAW_TOKEN and OPENCLAW_GATEWAY:
        return send_to_openclaw_http(text)
    return send_to_openclaw_cli(text)


def main():
    print("蓝牙→OpenClaw 中转站（使用系统默认麦克风）")
    print("按回车开始录音，录满 {} 秒后自动识别并发送。Ctrl+C 退出。\n".format(RECORD_SECONDS))
    while True:
        try:
            input("按回车开始录音 ... ")
        except EOFError:
            break
        print("正在录音 {} 秒 ... 请说话。".format(RECORD_SECONDS))
        wav = record_audio(RECORD_SECONDS, SAMPLE_RATE)
        print("识别中 ...")
        text = speech_to_text(wav, "zh-CN")
        if not text.strip():
            print("未识别到有效内容，跳过。\n")
            continue
        print("识别结果:", text)
        print("发送到 OpenClaw ...")
        if send_to_openclaw(text):
            print("已发送。\n")
        else:
            print("发送失败。\n")


if __name__ == "__main__":
    main()
