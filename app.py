"""Exam Guard - Cheating Tracking & Alert System (Tkinter desktop app)."""
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2
from PIL import Image, ImageTk

import config as C
from database import AlertDB
from detector import CheatingDetector
from icon import ensure_icon

# ---------- Theme ----------
BG, CARD, CARD2, BORDER = "#0b1220", "#162033", "#1f2b42", "#2d3b57"
TEXT, MUTED = "#e5e9f0", "#8a97b1"
ACCENT, ACCENT_H = "#3b82f6", "#2563eb"
DANGER, DANGER_H = "#ef4444", "#dc2626"
OK, WARN = "#22c55e", "#f59e0b"
VIEW_BG = "#050a14"
FONT = "Segoe UI"


def fmt_time(sec):
    sec = max(0, int(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


class App:
    def __init__(self, root):
        self.root = root
        root.title("Exam Guard - Cheating Tracking & Alert System")
        root.geometry("1380x820")
        root.minsize(1120, 680)
        root.configure(bg=BG)
        self.icon_png, _ = ensure_icon()
        self._set_icon()

        self.db = AlertDB()
        self.detector = CheatingDetector()
        self.q = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.rows = {}
        self.toasts = []

        # canvas state
        self._frame = None
        self._photo = None
        self._canvas_title = "Upload an exam video to begin"
        self._canvas_sub = "Choose a mode, click Upload Video, and the system will track students and flag cheating."

        # run state
        self.mode = tk.StringVar(value="live")
        self.show_raw = tk.BooleanVar(value=False)
        self._run_mode = "live"
        self._t0 = 0.0
        self.alert_count = 0

        # playback state
        self.pb_cap = None
        self.pb_fps = 25.0
        self.pb_total = 0
        self.pb_idx = 0
        self.playing = False
        self.pb_ended = False
        self._tick_id = None
        self._prog_set = False

        self._build_style()
        self._build_ui()
        self.refresh_history()
        self._render()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(30, self.poll)

    # ------------------------------------------------------------------ style
    def _set_icon(self):
        try:
            self._icon_img = ImageTk.PhotoImage(Image.open(self.icon_png))
            self.root.iconphoto(True, self._icon_img)
            if sys.platform.startswith("win"):
                self.root.iconbitmap(str(self.icon_png.with_suffix(".ico")))
        except Exception as e:
            print("Icon error:", e)

    def _button_style(self, name, bg, hover, fg="white", pad=(18, 9), bold=True):
        s = self.style
        s.configure(name, background=bg, foreground=fg, borderwidth=0, focusthickness=0,
                    focuscolor=bg, bordercolor=bg, lightcolor=bg, darkcolor=bg, padding=pad,
                    font=(FONT, 10, "bold" if bold else "normal"))
        s.map(name,
              background=[("disabled", CARD2), ("active", hover)],
              bordercolor=[("disabled", CARD2), ("active", hover)],
              lightcolor=[("disabled", CARD2), ("active", hover)],
              darkcolor=[("disabled", CARD2), ("active", hover)],
              foreground=[("disabled", MUTED)])

    def _build_style(self):
        s = self.style = ttk.Style()
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=TEXT, font=(FONT, 10), borderwidth=0)
        s.configure("TFrame", background=BG)
        s.configure("Card.TFrame", background=CARD)
        s.configure("TLabel", background=BG, foreground=TEXT)
        s.configure("Card.TLabel", background=CARD, foreground=TEXT)
        s.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9))
        s.configure("Title.TLabel", background=BG, font=(FONT, 17, "bold"))
        s.configure("Sub.TLabel", background=BG, foreground=MUTED, font=(FONT, 9))
        s.configure("H2.TLabel", background=CARD, font=(FONT, 12, "bold"))

        self._button_style("Accent.TButton", ACCENT, ACCENT_H)
        self._button_style("Danger.TButton", DANGER, DANGER_H)
        self._button_style("Ghost.TButton", CARD2, BORDER, fg=TEXT, pad=(14, 8), bold=False)

        s.configure("Seg.Toolbutton", background=CARD2, foreground=MUTED, padding=(14, 8),
                    borderwidth=0, focusthickness=0, font=(FONT, 10, "bold"))
        s.map("Seg.Toolbutton",
              background=[("disabled", CARD2), ("selected", ACCENT), ("active", BORDER)],
              foreground=[("disabled", BORDER), ("selected", "white"), ("active", TEXT)])

        s.configure("Card.TCheckbutton", background=CARD, foreground=TEXT, focuscolor=CARD)
        s.configure("Card.TCheckbutton", indicatorbackground=CARD2, indicatorforeground="white")
        s.map("Card.TCheckbutton", background=[("active", CARD)], indicatorcolor=[("selected", ACCENT)],
              indicatorbackground=[("selected", ACCENT)])

        s.configure("Accent.Horizontal.TProgressbar", troughcolor=CARD2, background=ACCENT,
                    bordercolor=CARD, lightcolor=ACCENT, darkcolor=ACCENT, thickness=8)
        s.configure("Seek.Horizontal.TScale", background=ACCENT, troughcolor=CARD2,
                    bordercolor=CARD, lightcolor=ACCENT, darkcolor=ACCENT, sliderthickness=14)
        s.map("Seek.Horizontal.TScale",
              background=[("disabled", BORDER), ("active", ACCENT_H)],
              lightcolor=[("disabled", BORDER)], darkcolor=[("disabled", BORDER)])

        s.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT,
                    rowheight=32, borderwidth=0, font=(FONT, 10))
        s.configure("Treeview.Heading", background=CARD2, foreground=MUTED, relief="flat",
                    font=(FONT, 9, "bold"), padding=(6, 7))
        s.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", "white")])
        s.map("Treeview.Heading", background=[("active", BORDER)])
        s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

        s.configure("Vertical.TScrollbar", background=CARD2, troughcolor=CARD, bordercolor=CARD,
                    arrowcolor=MUTED, lightcolor=CARD2, darkcolor=CARD2, gripcount=0)
        s.map("Vertical.TScrollbar", background=[("active", BORDER)])

        s.configure("TCombobox", fieldbackground=CARD2, background=CARD2, foreground=TEXT,
                    arrowcolor=TEXT, bordercolor=CARD2, lightcolor=CARD2, darkcolor=CARD2,
                    selectbackground=CARD2, selectforeground=TEXT, padding=4)
        s.map("TCombobox", fieldbackground=[("readonly", CARD2)], foreground=[("readonly", TEXT)])
        self.root.option_add("*TCombobox*Listbox.background", CARD2)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)

    # --------------------------------------------------------------------- UI
    def _build_ui(self):
        root = self.root

        # ----- header
        hdr = ttk.Frame(root, padding=(24, 16, 24, 8))
        hdr.pack(fill="x")
        logo = Image.open(self.icon_png).resize((44, 44), Image.LANCZOS)
        self._logo = ImageTk.PhotoImage(logo)
        ttk.Label(hdr, image=self._logo).pack(side="left")
        tf = ttk.Frame(hdr)
        tf.pack(side="left", padx=14)
        ttk.Label(tf, text="Exam Guard", style="Title.TLabel").pack(anchor="w")
        ttk.Label(tf, text="AI cheating detection, tracking & alert system", style="Sub.TLabel").pack(anchor="w")
        self.pill = tk.Label(hdr, text="●  Idle", bg=CARD, fg=MUTED, font=(FONT, 10, "bold"), padx=16, pady=7)
        self.pill.pack(side="right")

        # ----- toolbar
        bar = ttk.Frame(root, style="Card.TFrame", padding=(14, 12))
        bar.pack(fill="x", padx=24, pady=(4, 0))
        self.btn_upload = ttk.Button(bar, text="Upload Video", style="Accent.TButton", command=self.upload_video)
        self.btn_upload.pack(side="left")
        self.btn_stop = ttk.Button(bar, text="Stop", style="Danger.TButton", command=self.stop, state="disabled")
        self.btn_stop.pack(side="left", padx=(8, 0))

        ttk.Label(bar, text="MODE", style="Muted.TLabel").pack(side="left", padx=(28, 8))
        seg = ttk.Frame(bar, style="Card.TFrame")
        seg.pack(side="left")
        self.seg_buttons = [
            ttk.Radiobutton(seg, text="Live preview", value="live", variable=self.mode, style="Seg.Toolbutton"),
            ttk.Radiobutton(seg, text="Process first, then play", value="offline", variable=self.mode,
                            style="Seg.Toolbutton"),
        ]
        for b in self.seg_buttons:
            b.pack(side="left", padx=1)
        ttk.Checkbutton(bar, text="Show raw detections", variable=self.show_raw,
                        style="Card.TCheckbutton").pack(side="right")

        # ----- body
        body = ttk.Frame(root)
        body.pack(fill="both", expand=True, padx=24, pady=14)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2, minsize=560)
        body.rowconfigure(0, weight=1)

        left = ttk.Frame(body, style="Card.TFrame", padding=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        right = ttk.Frame(body)
        right.grid(row=0, column=1, sticky="nsew")
        self._build_left(left)
        self._build_right(right)

        # ----- status bar
        sb = tk.Frame(root, bg=CARD)
        sb.pack(fill="x", side="bottom")
        self.status = tk.StringVar(value="Ready")
        tk.Label(sb, textvariable=self.status, bg=CARD, fg=MUTED, font=(FONT, 9), anchor="w",
                 padx=16, pady=6).pack(side="left")
        tk.Label(sb, text=self.db.status, bg=CARD, fg=MUTED, font=(FONT, 9), padx=16).pack(side="right")

    def _build_left(self, left):
        self.canvas = tk.Canvas(left, bg=VIEW_BG, highlightthickness=0, width=640, height=400)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self._render())

        # playback controls
        pb = ttk.Frame(left, style="Card.TFrame")
        pb.pack(fill="x", pady=(12, 0))
        self.btn_play = ttk.Button(pb, text="▶  Play", style="Ghost.TButton", width=12,
                                   command=self.toggle_play, state="disabled")
        self.btn_play.pack(side="left")
        self.seek = ttk.Scale(pb, from_=0, to=1, orient="horizontal", style="Seek.Horizontal.TScale",
                              command=self._on_seek)
        self.seek.pack(side="left", fill="x", expand=True, padx=14)
        self.seek.state(["disabled"])
        self.time_lbl = ttk.Label(pb, text="00:00 / 00:00", style="Muted.TLabel")
        self.time_lbl.pack(side="left")
        self.speed = ttk.Combobox(pb, values=["0.5x", "1x", "1.5x", "2x"], width=5, state="readonly")
        self.speed.set("1x")
        self.speed.pack(side="left", padx=(12, 0))

        # processing progress
        pr = ttk.Frame(left, style="Card.TFrame")
        pr.pack(fill="x", pady=(14, 0))
        top = ttk.Frame(pr, style="Card.TFrame")
        top.pack(fill="x")
        self.phase_lbl = ttk.Label(top, text="No video loaded", style="Muted.TLabel")
        self.phase_lbl.pack(side="left")
        self.pct_lbl = ttk.Label(top, text="", style="Card.TLabel", font=(FONT, 10, "bold"))
        self.pct_lbl.pack(side="right")
        self.progress = ttk.Progressbar(pr, mode="determinate", style="Accent.Horizontal.TProgressbar")
        self.progress.pack(fill="x", pady=(6, 0))

    def _stat_card(self, parent, col, caption, color):
        f = tk.Frame(parent, bg=CARD, padx=16, pady=12)
        f.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 10, 0))
        parent.columnconfigure(col, weight=1, uniform="stat")
        val = tk.Label(f, text="0", bg=CARD, fg=color, font=(FONT, 24, "bold"), anchor="w")
        val.pack(fill="x")
        tk.Label(f, text=caption, bg=CARD, fg=MUTED, font=(FONT, 9), anchor="w").pack(fill="x")
        return val

    def _build_right(self, right):
        stats = ttk.Frame(right)
        stats.pack(fill="x")
        self.stat_students = self._stat_card(stats, 0, "Students tracked", ACCENT)
        self.stat_flagged = self._stat_card(stats, 1, "Flagged right now", DANGER)
        self.stat_alerts = self._stat_card(stats, 2, "Alerts this video", WARN)

        card = ttk.Frame(right, style="Card.TFrame", padding=14)
        card.pack(fill="both", expand=True, pady=(12, 0))
        head = ttk.Frame(card, style="Card.TFrame")
        head.pack(fill="x", pady=(0, 10))
        ttk.Label(head, text="Alert History", style="H2.TLabel").pack(side="left")
        self.hist_count = ttk.Label(head, text="", style="Muted.TLabel")
        self.hist_count.pack(side="right")

        wrap = ttk.Frame(card, style="Card.TFrame")
        wrap.pack(fill="both", expand=True)
        cols = ("id", "time", "student", "behavior", "conf", "vt")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse")
        for c, t, w in [("id", "#", 38), ("time", "Date / Time", 160), ("student", "Student", 62),
                        ("behavior", "Behavior", 110), ("conf", "Conf.", 52), ("vt", "Video", 56)]:
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="center", stretch=(c == "behavior"))
        sc = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sc.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sc.pack(side="right", fill="y")
        self.tree.tag_configure("odd", background=CARD2)
        self.tree.bind("<Double-1>", lambda e: self.view_screenshot())

        btns = ttk.Frame(card, style="Card.TFrame")
        btns.pack(fill="x", pady=(12, 0))
        ttk.Button(btns, text="View Screenshot", style="Accent.TButton", command=self.view_screenshot).pack(side="left")
        ttk.Button(btns, text="Open Folder", style="Ghost.TButton", command=self.open_folder).pack(side="left", padx=8)
        ttk.Button(btns, text="Refresh", style="Ghost.TButton", command=self.refresh_history).pack(side="left")

    # ---------------------------------------------------------------- helpers
    def set_pill(self, text, color):
        self.pill.config(text=f"●  {text}", fg=color)

    def _render(self):
        c = self.canvas
        c.delete("all")
        w, h = max(c.winfo_width(), 2), max(c.winfo_height(), 2)
        if self._frame is not None:
            fh, fw = self._frame.shape[:2]
            s = min(w / fw, h / fh)
            nw, nh = max(1, int(fw * s)), max(1, int(fh * s))
            rgb = cv2.cvtColor(cv2.resize(self._frame, (nw, nh)), cv2.COLOR_BGR2RGB)
            self._photo = ImageTk.PhotoImage(Image.fromarray(rgb))
            c.create_image(w // 2, h // 2, image=self._photo)
        else:
            self._big_logo = getattr(self, "_big_logo", None) or ImageTk.PhotoImage(
                Image.open(self.icon_png).resize((88, 88), Image.LANCZOS))
            c.create_image(w // 2, h // 2 - 60, image=self._big_logo)
            c.create_text(w // 2, h // 2 + 10, text=self._canvas_title, fill=TEXT, font=(FONT, 17, "bold"))
            c.create_text(w // 2, h // 2 + 44, text=self._canvas_sub, fill=MUTED, font=(FONT, 10),
                          width=max(w - 80, 200), justify="center")

    def _set_busy(self, busy):
        self.btn_upload.config(state="disabled" if busy else "normal")
        self.btn_stop.config(state="normal" if busy else "disabled")
        for b in self.seg_buttons:
            b.config(state="disabled" if busy else "normal")

    # ------------------------------------------------------------ run / worker
    def upload_video(self):
        if self.worker and self.worker.is_alive():
            messagebox.showinfo("Busy", "A video is already being processed.")
            return
        path = filedialog.askopenfilename(
            title="Select exam video",
            filetypes=[("Video files", "*.mp4 *.avi *.mov *.mkv"), ("All files", "*.*")])
        if not path:
            return
        self.start_processing(path)

    def start_processing(self, path):
        self.close_playback()
        self.stop_event = threading.Event()
        self._run_mode = self.mode.get()
        self._frame = None
        self.alert_count = 0
        self.stat_students.config(text="0")
        self.stat_flagged.config(text="0")
        self.stat_alerts.config(text="0")
        self.progress["value"] = 0
        self.pct_lbl.config(text="0%")
        self._t0 = time.time()
        self._set_busy(True)
        self.set_pill("Processing", WARN)
        if self._run_mode == "offline":
            self._canvas_title = "Processing video…  0%"
            self._canvas_sub = ("The whole video is analysed first. Alerts appear on the right as they are found, "
                                "then the annotated video plays automatically.")
        else:
            self._canvas_title = "Starting…"
            self._canvas_sub = "Loading models"
        self._render()
        self.worker = threading.Thread(target=self._work, args=(path, self.show_raw.get(), self._run_mode),
                                       daemon=True)
        self.worker.start()

    def stop(self):
        self.stop_event.set()
        self.status.set("Stopping…")

    def _work(self, path, raw, mode):
        try:
            self.q.put(("status", "Checking / downloading models…"))
            from download_models import ensure_models
            ensure_models(lambda m: self.q.put(("status", m)))
            self.q.put(("status", "Loading models…"))
            self.detector.load()
            self.q.put(("status", f"Processing: {os.path.basename(path)}"))
            C.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
            out = C.PROCESSED_DIR / f"{Path(path).stem}_processed_{datetime.now():%Y%m%d_%H%M%S}.mp4"
            saved = self.detector.run(
                path, lambda f, i, t, s: self._on_frame(f, i, t, s, mode),
                self._on_alert, self.stop_event, raw, str(out))
            self.q.put(("done", saved))
        except Exception as e:
            self.q.put(("error", str(e)))

    def _on_frame(self, frame, idx, total, stats, mode):
        if self.q.qsize() < 3:  # drop updates if the UI is slower than the model
            self.q.put(("frame", (frame if mode == "live" else None, idx, total, stats)))

    def _on_alert(self, info):
        info["id"] = self.db.add_alert(**info)
        self.q.put(("alert", info))

    # ---------------------------------------------------------------- polling
    def poll(self):
        last = None
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "frame":
                    last = data
                elif kind == "status":
                    self.status.set(data)
                elif kind == "alert":
                    self.on_alert_ui(data)
                elif kind == "done":
                    if last:
                        self.apply_progress(*last)
                        last = None
                    self.on_done(data)
                elif kind == "error":
                    self.set_pill("Error", DANGER)
                    self._set_busy(False)
                    self._canvas_title = "Something went wrong"
                    self._canvas_sub = data
                    self._frame = None
                    self._render()
                    self.status.set("Error")
                    messagebox.showerror("Error", data)
        except queue.Empty:
            pass
        if last:
            self.apply_progress(*last)
        self.root.after(30, self.poll)

    def apply_progress(self, frame, idx, total, stats):
        if frame is not None:
            self._frame = frame
            self._render()
        self.stat_students.config(text=str(stats["unique"]))
        self.stat_flagged.config(text=str(stats["flagged"]))
        if total:
            pct = 100.0 * idx / total
            self.progress["value"] = pct
            self.pct_lbl.config(text=f"{pct:.0f}%")
            el = max(time.time() - self._t0, 1e-6)
            eta = el * (total - idx) / max(idx, 1)
            self.phase_lbl.config(text=f"Analysing frame {idx}/{total}   •   {idx / el:.1f} fps   •   ETA {fmt_time(eta)}")
            if self._run_mode == "offline":
                self._canvas_title = f"Processing video…  {pct:.0f}%"
                self._render()

    def on_done(self, saved):
        stopped = self.stop_event.is_set()
        self._set_busy(False)
        if not stopped:
            self.progress["value"] = 100
            self.pct_lbl.config(text="100%")
        self.phase_lbl.config(text=f"{'Stopped' if stopped else 'Finished'} - {self.alert_count} alert(s) found")
        self.status.set("Stopped." if stopped else f"Finished. {self.alert_count} alert(s) found.")
        self.set_pill("Stopped" if stopped else "Done", MUTED if stopped else OK)
        if saved and os.path.exists(saved):
            self.load_playback(saved, autoplay=(self._run_mode == "offline" and not stopped))
        else:
            self._canvas_title = "Finished"
            self._canvas_sub = "No output video was produced."
            if self._run_mode == "offline":
                self._frame = None
                self._render()

    # --------------------------------------------------------------- playback
    def close_playback(self):
        self.playing = False
        if self._tick_id:
            self.root.after_cancel(self._tick_id)
            self._tick_id = None
        if self.pb_cap is not None:
            self.pb_cap.release()
            self.pb_cap = None
        self.btn_play.config(text="▶  Play", state="disabled")
        self.seek.state(["disabled"])
        self.time_lbl.config(text="00:00 / 00:00")

    def load_playback(self, path, autoplay):
        self.close_playback()
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            return
        self.pb_cap = cap
        self.pb_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        self.pb_total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
        self.pb_idx = 0
        self.pb_ended = False
        self._prog_set = True
        self.seek.config(to=max(self.pb_total - 1, 1))
        self.seek.set(0)
        self._prog_set = False
        self.seek.state(["!disabled"])
        self.btn_play.config(state="normal", text="▶  Play result")
        self.time_lbl.config(text=f"00:00 / {fmt_time(self.pb_total / self.pb_fps)}")
        if autoplay:
            self.toggle_play()
        elif self._frame is None:
            self._show_pb_frame(0)

    def _show_pb_frame(self, idx):
        self.pb_cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = self.pb_cap.read()
        if ok:
            self.pb_idx = idx + 1
            self._frame = frame
            self._render()
            self._update_seek_ui()
        return ok

    def toggle_play(self):
        if self.pb_cap is None:
            return
        if self.playing:
            self.playing = False
            self.btn_play.config(text="▶  Play")
            self.set_pill("Paused", MUTED)
            return
        if self.pb_ended:
            self.pb_cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            self.pb_idx = 0
            self.pb_ended = False
        elif self.pb_idx == 0:
            self.pb_cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        self.playing = True
        self.btn_play.config(text="⏸  Pause")
        self.set_pill("Playing", ACCENT)
        if self._tick_id:
            self.root.after_cancel(self._tick_id)
        self._tick()

    def _tick(self):
        self._tick_id = None
        if not self.playing or self.pb_cap is None:
            return
        t0 = time.time()
        ok, frame = self.pb_cap.read()
        if not ok:
            self.playing = False
            self.pb_ended = True
            self.btn_play.config(text="↻  Replay")
            self.set_pill("Done", OK)
            return
        self.pb_idx += 1
        self._frame = frame
        self._render()
        self._update_seek_ui()
        try:
            speed = float(self.speed.get().rstrip("x"))
        except ValueError:
            speed = 1.0
        delay = int(1000 / (self.pb_fps * speed) - (time.time() - t0) * 1000)
        self._tick_id = self.root.after(max(1, delay), self._tick)

    def _update_seek_ui(self):
        self._prog_set = True
        self.seek.set(self.pb_idx)
        self._prog_set = False
        self.time_lbl.config(text=f"{fmt_time(self.pb_idx / self.pb_fps)} / {fmt_time(self.pb_total / self.pb_fps)}")

    def _on_seek(self, value):
        if self._prog_set or self.pb_cap is None:
            return
        self.pb_ended = False
        self._show_pb_frame(int(float(value)))

    # ---------------------------------------------------------------- alerts
    def on_alert_ui(self, info):
        self.alert_count += 1
        self.stat_alerts.config(text=str(self.alert_count))
        self.refresh_history()
        self.show_toast(info)

    def show_toast(self, info):
        self.root.bell()
        self.toasts = [t for t in self.toasts if t.winfo_exists()][-2:]
        t = tk.Toplevel(self.root)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        t.configure(bg=DANGER)
        inner = tk.Frame(t, bg=CARD)
        inner.pack(fill="both", expand=True, padx=(6, 0))
        tk.Label(inner, text="⚠  Cheating Alert Detected", bg=CARD, fg="white",
                 font=(FONT, 12, "bold"), anchor="w").pack(fill="x", padx=16, pady=(14, 6))
        lines = [f"Behavior: {info['behavior']} detected",
                 f"Student ID: {info['student_id']}   •   Confidence: {info['confidence']:.0%}",
                 f"Time: {info['clock']}"]
        for ln in lines:
            tk.Label(inner, text=ln, bg=CARD, fg=TEXT, font=(FONT, 10), anchor="w").pack(fill="x", padx=16)
        tk.Label(inner, text="✔  Screenshot saved successfully.", bg=CARD, fg=OK,
                 font=(FONT, 10, "bold"), anchor="w").pack(fill="x", padx=16, pady=(6, 14))
        t.update_idletasks()
        w, h = 380, t.winfo_reqheight()
        x = self.root.winfo_screenwidth() - w - 24
        y = self.root.winfo_screenheight() - (h + 12) * (len(self.toasts) + 1) - 60
        t.geometry(f"{w}x{h}+{x}+{y}")
        t.bind("<Button-1>", lambda e: t.destroy())
        inner.bind("<Button-1>", lambda e: t.destroy())
        t.after(6500, lambda: t.winfo_exists() and t.destroy())
        self.toasts.append(t)

    # --------------------------------------------------------------- history
    def refresh_history(self):
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        alerts = self.db.list_alerts()
        for n, r in enumerate(alerts):
            iid = self.tree.insert("", "end", tags=("odd",) if n % 2 else (), values=(
                r["id"], r["event_time"], r["student_id"], r["behavior"],
                f"{r['confidence']:.2f}", r["video_time"] or "-"))
            self.rows[iid] = r
        self.hist_count.config(text=f"{len(alerts)} total")

    def _selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select an alert", "Please select an alert from the list first.")
            return None
        return self.rows[sel[0]]

    def view_screenshot(self):
        r = self._selected()
        if not r:
            return
        if not os.path.exists(r["screenshot_path"]):
            messagebox.showerror("Missing", "Screenshot file not found.")
            return
        win = tk.Toplevel(self.root)
        win.title(f"Alert #{r['id']}  -  Student {r['student_id']}  -  {r['behavior']}")
        win.configure(bg=BG)
        img = Image.open(r["screenshot_path"])
        img.thumbnail((1100, 720))
        win._photo = ImageTk.PhotoImage(img)
        tk.Label(win, image=win._photo, bg=BG).pack(padx=16, pady=(16, 8))
        info = (f"{r['event_time']}   •   video time {r['video_time']}   •   "
                f"confidence {r['confidence']:.2f}   •   {r['video_name']}")
        tk.Label(win, text=info, bg=BG, fg=MUTED, font=(FONT, 10)).pack(pady=(0, 14))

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
        self.close_playback()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
