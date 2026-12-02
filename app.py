"""Cheating Tracking & Alert System - Tkinter desktop app."""
from collections import deque
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

import cv2
from PIL import Image, ImageTk

import config as C
from database import AlertDB
from detector import CheatingDetector
from icon import ensure_icon


class App:
    def __init__(self, root):
        self.root = root
        root.title("Cheating Tracking & Alert System")
        root.geometry("1280x720")
        root.minsize(1000, 600)
        self._set_icon()

        self.db = AlertDB()
        self.detector = CheatingDetector()
        self.q = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.rows = {}
        self._photo = None

        # Buffer & playback state for delayed or post-processing modes
        self.frame_buffer = deque()
        self.playback_mode = "Stream (Live)"
        self.processing_done = False
        self.buffer_start_time = None
        self.last_play_time = 0.0
        self.video_fps = 25.0

        self._build_ui()
        self.refresh_history()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(15, self.poll)

    # ---------------- UI ----------------
    def _set_icon(self):
        try:
            png, ico = ensure_icon()
            self._icon_img = ImageTk.PhotoImage(Image.open(png))
            self.root.iconphoto(True, self._icon_img)
            if sys.platform.startswith("win"):
                self.root.iconbitmap(str(ico))
        except Exception as e:
            print("Icon error:", e)

    def _build_ui(self):
        ttk.Style().theme_use("clam")
        top = ttk.Frame(self.root, padding=8)
        top.pack(fill="x")
        self.btn_upload = ttk.Button(top, text="Upload Video", command=self.upload_video)
        self.btn_upload.pack(side="left")
        self.btn_stop = ttk.Button(top, text="Stop", command=self.stop, state="disabled")
        self.btn_stop.pack(side="left", padx=6)
        self.show_raw = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Show raw detections", variable=self.show_raw).pack(side="left", padx=12)

        ttk.Label(top, text="Play Mode:").pack(side="left", padx=(8, 4))
        self.mode_var = tk.StringVar(value="Stream (Live)")
        mode_combo = ttk.Combobox(
            top,
            textvariable=self.mode_var,
            values=["Stream (Live)", "Delay 10s (Buffer)", "Process Then Play"],
            state="readonly",
            width=18,
        )
        mode_combo.pack(side="left")

        self.status = tk.StringVar(value="Ready. Click 'Upload Video' to start.")
        ttk.Label(top, textvariable=self.status).pack(side="left", padx=12)

        main = ttk.PanedWindow(self.root, orient="horizontal")
        main.pack(fill="both", expand=True, padx=8, pady=4)

        left = ttk.Frame(main)
        self.video_label = tk.Label(left, bg="black")
        self.video_label.pack(fill="both", expand=True)
        self.progress = ttk.Progressbar(left, mode="determinate")
        self.progress.pack(fill="x", pady=(4, 0))
        main.add(left, weight=3)

        right = ttk.Frame(main)
        ttk.Label(right, text="Alert History", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        cols = ("id", "time", "student", "behavior", "conf", "cloud")
        self.tree = ttk.Treeview(right, columns=cols, show="headings", height=18)
        for c, t, w in [
            ("id", "#", 40),
            ("time", "Date / Time", 140),
            ("student", "Student", 60),
            ("behavior", "Behavior", 110),
            ("conf", "Conf.", 55),
            ("cloud", "Cloud", 50),
        ]:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="center")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.view_screenshot())
        btns = ttk.Frame(right)
        btns.pack(fill="x", pady=6)
        ttk.Button(btns, text="View Screenshot", command=self.view_screenshot).pack(side="left")
        ttk.Button(btns, text="Open Folder", command=self.open_folder).pack(side="left", padx=6)
        ttk.Button(btns, text="Refresh", command=self.refresh_history).pack(side="left")
        main.add(right, weight=2)

        ttk.Label(self.root, text=self.db.firebase_status, relief="sunken", anchor="w").pack(
            fill="x", side="bottom"
        )

    # ---------------- Actions ----------------
    def upload_video(self):
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("Busy", "A video is already being processed.")
            return
        path = filedialog.askopenfilename(
            title="Select exam video",
            filetypes=[("Video", "*.mp4 *.avi *.mov *.mkv"), ("All files", "*.*")],
        )
        if not path:
            return

        cap = cv2.VideoCapture(path)
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS)
            if fps and fps > 1:
                self.video_fps = float(fps)
            cap.release()

        self.playback_mode = self.mode_var.get()
        self.frame_buffer.clear()
        self.processing_done = False
        self.buffer_start_time = time.monotonic()
        self.last_play_time = 0.0

        self.stop_event = threading.Event()
        self.btn_upload.config(state="disabled")
        self.btn_stop.config(state="normal")
        self.progress["value"] = 0
        self.worker = threading.Thread(
            target=self._work, args=(path, self.show_raw.get()), daemon=True
        )
        self.worker.start()

    def stop(self):
        self.stop_event.set()
        self.status.set("Stopping...")

    def _work(self, path, raw):
        try:
            self.q.put(("status", "Checking / downloading models..."))
            from download_models import ensure_models

            ensure_models(lambda m: self.q.put(("status", m)))
            self.q.put(("status", "Loading models..."))
            self.detector.load()
            self.q.put(("status", f"Processing: {os.path.basename(path)}"))
            self.detector.run(path, self._on_frame, self._on_alert, self.stop_event, raw)
            self.q.put(("proc_done", None))
        except Exception as e:
            self.q.put(("error", str(e)))

    def _on_frame(self, frame, idx, total):
        if self.playback_mode == "Stream (Live)":
            while self.q.qsize() >= 2:
                try:
                    old_kind, old_data = self.q.get_nowait()
                    if old_kind != "frame":
                        self.q.put((old_kind, old_data))
                        break
                except queue.Empty:
                    break
        self.q.put(("frame", (frame, idx, total)))

    def _on_alert(self, info):
        info["id"] = self.db.add_alert(**info)
        self.q.put(("alert", info))

    # ---------------- Main-thread polling ----------------
    def poll(self):
        latest_stream_frame = None
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "frame":
                    if self.playback_mode == "Stream (Live)":
                        latest_stream_frame = data
                    else:
                        self.frame_buffer.append(data)
                elif kind == "status":
                    self.status.set(data)
                elif kind == "alert":
                    self.on_alert_ui(data)
                elif kind == "proc_done":
                    self.processing_done = True
                    if self.playback_mode == "Process Then Play":
                        self.status.set("Processing complete. Playing video...")
                elif kind == "done":
                    self.finish("Finished processing video.")
                elif kind == "error":
                    self.finish("Error.")
                    messagebox.showerror("Error", data)
        except queue.Empty:
            pass

        now = time.monotonic()
        frame_interval = 1.0 / max(1.0, self.video_fps)

        if self.playback_mode == "Stream (Live)":
            if latest_stream_frame:
                self.show_frame(*latest_stream_frame)
            if self.processing_done:
                self.q.put(("done", None))

        elif self.playback_mode == "Delay 10s (Buffer)":
            elapsed_since_start = now - (self.buffer_start_time or now)
            if elapsed_since_start < 10.0 and not self.processing_done:
                rem = max(0.0, 10.0 - elapsed_since_start)
                self.status.set(f"Buffering processed frames... starting in {rem:.1f}s")
            else:
                if self.frame_buffer and (now - self.last_play_time) >= frame_interval:
                    self.last_play_time = now
                    self.show_frame(*self.frame_buffer.popleft())
                elif self.processing_done and not self.frame_buffer:
                    self.q.put(("done", None))

        elif self.playback_mode == "Process Then Play":
            if not self.processing_done:
                self.status.set(f"Processing video first... ({len(self.frame_buffer)} frames ready)")
            else:
                if self.frame_buffer and (now - self.last_play_time) >= frame_interval:
                    self.last_play_time = now
                    self.show_frame(*self.frame_buffer.popleft())
                elif not self.frame_buffer:
                    self.q.put(("done", None))

        self.root.after(15, self.poll)

    def finish(self, msg):
        self.status.set(msg)
        self.btn_upload.config(state="normal")
        self.btn_stop.config(state="disabled")

    def show_frame(self, frame, idx, total):
        w = max(self.video_label.winfo_width(), 320)
        h = max(self.video_label.winfo_height(), 240)
        fh, fw = frame.shape[:2]
        if fw <= 0 or fh <= 0:
            return
        s = min(w / fw, h / fh)
        target_w = max(1, int(fw * s))
        target_h = max(1, int(fh * s))
        img = cv2.resize(frame, (target_w, target_h), interpolation=cv2.INTER_LINEAR)
        img = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        self._photo = ImageTk.PhotoImage(img)
        self.video_label.config(image=self._photo)
        if total:
            self.progress["value"] = 100.0 * idx / total

    def on_alert_ui(self, info):
        self.refresh_history()
        self.show_toast(info)

    def show_toast(self, info):
        self.root.bell()
        t = tk.Toplevel(self.root)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        t.configure(bg="#b71c1c")
        lines = [
            ("Cheating Alert Detected", ("Segoe UI", 12, "bold")),
            (f"Behavior: {info['behavior']} detected (Student {info['student_id']})", ("Segoe UI", 10)),
            (f"Time: {info['clock']}", ("Segoe UI", 10)),
            ("Screenshot saved successfully.", ("Segoe UI", 10)),
        ]
        for text, font in lines:
            tk.Label(t, text=text, font=font, fg="white", bg="#b71c1c", anchor="w").pack(
                fill="x", padx=14, pady=2
            )
        t.update_idletasks()
        w, h = 360, t.winfo_reqheight() + 10
        x = self.root.winfo_screenwidth() - w - 20
        y = self.root.winfo_screenheight() - h - 70
        t.geometry(f"{w}x{h}+{x}+{y}")
        t.after(6000, t.destroy)

    # ---------------- History ----------------
    def refresh_history(self):
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        for r in self.db.list_alerts():
            iid = self.tree.insert(
                "",
                "end",
                values=(
                    r["id"],
                    r["event_time"],
                    r["student_id"],
                    r["behavior"],
                    f"{r['confidence']:.2f}",
                    "Yes" if r["firebase_url"] else "-",
                ),
            )
            self.rows[iid] = r

    def _selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select alert", "Please select an alert from the list first.")
            return None
        return self.rows[sel[0]]

    def view_screenshot(self):
        r = self._selected()
        if not r:
            return
        if not os.path.exists(r["screenshot_path"]):
            if r["firebase_url"]:
                webbrowser.open(r["firebase_url"])
            else:
                messagebox.showerror("Missing", "Screenshot file not found.")
            return
        win = tk.Toplevel(self.root)
        win.title(f"Alert #{r['id']} - Student {r['student_id']} - {r['behavior']}")
        img = Image.open(r["screenshot_path"])
        img.thumbnail((1000, 700))
        win._photo = ImageTk.PhotoImage(img)
        tk.Label(win, image=win._photo).pack()
        tk.Label(
            win,
            text=f"{r['event_time']}  |  video time {r['video_time']}  |  "
            f"confidence {r['confidence']:.2f}",
        ).pack(pady=4)

    def open_folder(self):
        C.SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        p = str(C.SCREENSHOTS_DIR)
        if sys.platform.startswith("win"):
            os.startfile(p)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", p])
        else:
            subprocess.Popen(["xdg-open", p])

    def on_close(self):
        self.stop_event.set()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
