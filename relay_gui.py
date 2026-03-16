#!/usr/bin/env python3
"""
蓝牙→OpenClaw 中转站 - 图形界面。
显示：设备连接状态、设备传输内容、OpenClaw 状态。
"""
import queue
import sys
import threading
import tkinter as tk
import warnings
from datetime import datetime
from tkinter import scrolledtext, ttk
from typing import Optional

# 抑制 urllib3 在 macOS LibreSSL 下的警告，避免刷屏
warnings.filterwarnings("ignore", message=".*urllib3.*OpenSSL.*", category=UserWarning)

import sounddevice as sd

from relay import (
    RECORD_SECONDS,
    SAMPLE_RATE,
    check_openclaw_status,
    get_default_input_device_name,
    record_audio,
    send_to_openclaw,
    speech_to_text,
)


def run_in_thread(target, *args, **kwargs):
    def w():
        try:
            target(*args, **kwargs)
        except Exception as e:
            kwargs.get("on_error")(e)

    t = threading.Thread(target=w, daemon=True)
    t.start()


class RelayApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("蓝牙 → OpenClaw 中转站")
        self.root.minsize(420, 380)
        self.root.geometry("500x450")

        # 主框架
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        # 状态区
        status_frame = ttk.LabelFrame(main, text="状态", padding=8)
        status_frame.pack(fill=tk.X, pady=(0, 8))

        self.device_var = tk.StringVar(value="检测中...")
        self.openclaw_var = tk.StringVar(value="检测中...")
        self.phase_var = tk.StringVar(value="就绪")

        ttk.Label(status_frame, text="麦克风:").grid(row=0, column=0, sticky=tk.W, padx=(0, 4))
        ttk.Label(status_frame, textvariable=self.device_var, foreground="gray").grid(
            row=0, column=1, sticky=tk.W
        )
        ttk.Label(status_frame, text="OpenClaw:").grid(row=1, column=0, sticky=tk.W, padx=(0, 4))
        self.openclaw_label = ttk.Label(status_frame, textvariable=self.openclaw_var)
        self.openclaw_label.grid(row=1, column=1, sticky=tk.W)
        ttk.Label(status_frame, text="当前:").grid(row=2, column=0, sticky=tk.W, padx=(0, 4))
        self.phase_label = ttk.Label(status_frame, textvariable=self.phase_var, font=("", 10, "bold"))
        self.phase_label.grid(row=2, column=1, sticky=tk.W)

        # 设备传输 / 日志区
        log_frame = ttk.LabelFrame(main, text="设备传输与日志", padding=4)
        log_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        self.log_text = scrolledtext.ScrolledText(
            log_frame, height=12, wrap=tk.WORD, state=tk.DISABLED, font=("Menlo", 10)
        )
        self.log_text.pack(fill=tk.BOTH, expand=True)

        # 按钮区
        btn_frame = ttk.Frame(main)
        btn_frame.pack(fill=tk.X)

        self.record_btn = ttk.Button(
            btn_frame, text=f"开始录音 ({RECORD_SECONDS} 秒)", command=self.on_record
        )
        self.record_btn.pack(side=tk.LEFT, padx=(0, 8))
        self.refresh_btn = ttk.Button(btn_frame, text="刷新状态", command=self.refresh_status)
        self.refresh_btn.pack(side=tk.LEFT)

        self.msg_queue = queue.Queue()
        self.is_recording = False
        # 延迟检测状态，先让窗口显示，避免阻塞
        self.root.after(200, self._refresh_status_async)
        self.root.after(100, self._process_queue)
        self._update_phase_color()

    def log(self, msg: str, tag: Optional[str] = None):
        self.msg_queue.put(("log", msg, tag))

    def set_phase(self, phase: str):
        self.msg_queue.put(("phase", phase, None))

    def set_openclaw_status(self, text: str, ok: bool):
        self.msg_queue.put(("openclaw", text, ok))

    def _process_queue(self):
        try:
            while True:
                op, a, b = self.msg_queue.get_nowait()
                if op == "log":
                    self._append_log(a, b)
                elif op == "phase":
                    self.phase_var.set(a)
                    self._update_phase_color()
                elif op == "openclaw":
                    self.openclaw_var.set(a)
                    self.openclaw_label.config(foreground="green" if b else "red")
                elif op == "device":
                    self.device_var.set(a)
                elif op == "done":
                    self.is_recording = False
                    self.record_btn.config(state=tk.NORMAL)
                    if self.phase_var.get() == "成功":
                        self.root.after(1000, lambda: self.set_phase("就绪"))
                    else:
                        self.set_phase("就绪")
        except queue.Empty:
            pass
        self.root.after(150, self._process_queue)

    def _append_log(self, msg: str, tag: Optional[str] = None):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}\n"
        self.log_text.config(state=tk.NORMAL)
        if tag:
            self.log_text.insert(tk.END, line, tag)
        else:
            self.log_text.insert(tk.END, line)
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

    def _update_phase_color(self):
        phase = self.phase_var.get()
        color = "gray"
        if "录音" in phase:
            color = "blue"
        elif "识别" in phase:
            color = "orange"
        elif "发送" in phase:
            color = "purple"
        elif phase == "成功":
            color = "green"
        elif phase == "失败" or "错误" in phase:
            color = "red"
        self.phase_label.config(foreground=color)

    def _refresh_status_async(self):
        """在后台线程里检测，完成后通过队列更新界面。"""
        def do():
            try:
                dev = get_default_input_device_name()
                status, ok = check_openclaw_status()
                self.msg_queue.put(("device", dev, None))
                self.msg_queue.put(("openclaw", status, ok))
            except Exception:
                pass
        threading.Thread(target=do, daemon=True).start()

    def refresh_status(self):
        self.device_var.set("检测中...")
        self.openclaw_var.set("检测中...")
        self._refresh_status_async()

    def on_record(self):
        if self.is_recording:
            return
        self.is_recording = True
        self.record_btn.config(state=tk.DISABLED)
        self.set_phase(f"录音中 ({RECORD_SECONDS}s)...")
        self.log("开始录音，请说话...", "info")

        def do_record():
            def on_error(e):
                self.msg_queue.put(("phase", f"错误: {e}", None))
                self.log(f"错误: {e}", "error")
                self.msg_queue.put(("done", None, None))

            try:
                wav = record_audio(RECORD_SECONDS, SAMPLE_RATE)
                self.set_phase("识别中...")
                self.log("正在识别语音...", "info")
                text = speech_to_text(wav, "zh-CN")
                if not text.strip():
                    self.set_phase("未识别到内容")
                    self.log("未识别到有效内容，请重试。", "warn")
                    self.msg_queue.put(("done", None, None))
                    return
                self.log(f"设备传输: 「{text}」", "transmit")
                self.set_phase("发送到 OpenClaw...")
                ok = send_to_openclaw(text)
                if ok:
                    self.set_phase("成功")
                    self.log("OpenClaw: 已发送并处理。", "success")
                else:
                    self.set_phase("发送失败")
                    self.log("OpenClaw: 发送失败。", "error")
            except Exception as e:
                on_error(e)
                return
            self.msg_queue.put(("done", None, None))

        def run():
            do_record()

        t = threading.Thread(target=run, daemon=True)
        t.start()

    def run(self):
        self.log_text.tag_config("info", foreground="gray")
        self.log_text.tag_config("transmit", foreground="blue")
        self.log_text.tag_config("success", foreground="green")
        self.log_text.tag_config("warn", foreground="orange")
        self.log_text.tag_config("error", foreground="red")
        self.log("就绪。将蓝牙设备设为系统默认麦克风后，点击「开始录音」说话。", "info")
        # 窗口置前，便于在 macOS 上看到
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(300, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()
        self.root.mainloop()


def main():
    try:
        app = RelayApp()
        app.run()
    except Exception as e:
        print("启动失败:", e, file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
