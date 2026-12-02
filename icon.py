"""Generates the app icon (assets/icon.png + icon.ico) once, using Pillow."""
from PIL import Image, ImageDraw
import config as C


def ensure_icon():
    C.ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    png, ico = C.ASSETS_DIR / "icon.png", C.ASSETS_DIR / "icon.ico"
    if png.exists() and ico.exists():
        return png, ico
    s = 256
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=48, fill=(18, 32, 64, 255))
    shield = [(128, 28), (212, 58), (204, 150), (128, 226), (52, 150), (44, 58)]
    d.polygon(shield, fill=(255, 255, 255, 255))
    d.polygon([(128, 48), (192, 72), (186, 142), (128, 202), (70, 142), (64, 72)], fill=(198, 40, 40, 255))
    d.rounded_rectangle((116, 80, 140, 144), radius=8, fill="white")
    d.ellipse((115, 154, 141, 180), fill="white")
    img.save(png)
    img.save(ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return png, ico
