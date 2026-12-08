"""Central configuration for the Cheating Tracking & Alert System."""
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# ---------- Models (downloaded automatically from Google Drive) ----------
MODELS_DIR = BASE_DIR / "models"
CHEAT_MODEL = MODELS_DIR / "cheat_best.pt"        # fine-tuned YOLOv8s (5 classes)
PERSON_MODEL = MODELS_DIR / "yolov8n.pt"          # person detector
TRACKER_YAML = MODELS_DIR / "botsort_reid.yaml"   # BoT-SORT + Re-ID

DRIVE_FILES = {
    CHEAT_MODEL:  "1Q1Dw_BOUxcF1V371HA_CzncYdfboMfHH",
    PERSON_MODEL: "1luzJ0EmvAc-JMkL-A6VCwjtWOZgnIlmb",
    TRACKER_YAML: "1TQDo_Xn6tcYdt8dbGDjSyLy3Pb-4bzzH",
}

# ---------- Local storage ----------
ALERTS_DIR = BASE_DIR / "alerts"
SCREENSHOTS_DIR = ALERTS_DIR / "screenshots"
PROCESSED_DIR = ALERTS_DIR / "processed"   # annotated output videos
DB_PATH = ALERTS_DIR / "cheating_alerts.db"
ASSETS_DIR = BASE_DIR / "assets"

# ---------- Detection parameters (from the notebook's final pipeline) ----------
NORMAL_CLASS_NAMES = {"normal", "normal action", "non cheating", "noncheating"}
DEFAULT_CHEAT_CONF = 0.25
CLASS_CONF_THRESHOLDS = {
    "Phone": 0.50,
    "Cheating-Paper": 0.50,
    "Hand-Gestures": 0.30,
    "Cheating": 0.65,
}
PERSON_CONF = 0.50
IMG_SIZE = 640

# Association (cheat box -> student box)
MIN_CONTAINMENT = 0.10
MARGIN_RATIO = 0.25
AMBIGUITY_MARGIN = 0.08
MIN_ASSOCIATION_SCORE = 0.10

# Temporal confirmation
WINDOW_SECONDS = 1.2
MIN_HITS_RATIO = 0.30
MIN_CONSECUTIVE_HITS = 3
MIN_TOTAL_HITS = 4
COOLDOWN_SECONDS = 2.0

# Colors (BGR)
GREEN = (0, 200, 0)
RED = (0, 0, 255)
