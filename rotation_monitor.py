"""
Rotation Status Monitor - general framework (v4, ttkbootstrap)
- Status screen: Good (green) / Not Good (red) / No Signal (gray)
- Settings screen: focus zones, 4 indicator colors (RGB/HSV + tolerance each),
  expected rotation, light/dark theme, sample image behind zone preview (demo mode)
- Camera processing is NOT included. Plug in a DetectionSource.

Requires:  pip install ttkbootstrap pillow
"""
import colorsys
import json
import math
import tkinter as tk
import sys
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from tkinter import colorchooser, messagebox

import ttkbootstrap as ttk

try:
    from PIL import Image, ImageOps, ImageTk
    PIL_OK = True
except ImportError:
    PIL_OK = False

CONFIG_FILE = Path("rotation_config.json")
DEMO_MODE = True            # manual test input + sample preview image; False when real source is wired in
DEFAULT_TOLERANCE = 60
MAX_TOLERANCE = 442         # ~ max RGB distance (sqrt(3 * 255^2))

# ttkbootstrap themes (try others: "cyborg", "superhero", "solar" / "litera", "cosmo", "minty")
THEME_DARK = "darkly"
THEME_LIGHT = "flatly"

FONT = "Helvetica"          # Tk maps this to a sensible default on Windows/Mac/Linux

# --- Drag-to-edit zones on the preview
HANDLE_PX = 7        # how close (canvas pixels) the mouse must be to an edge/corner to grab it
MIN_ZONE = 4         # smallest allowed zone width/height (camera pixels)

if sys.platform.startswith("win"):
    CURSORS = {"nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw",
               "n": "size_ns", "s": "size_ns", "e": "size_we", "w": "size_we",
               "move": "fleur", None: "arrow"}
else:
    CURSORS = {"nw": "top_left_corner", "ne": "top_right_corner",
               "sw": "bottom_left_corner", "se": "bottom_right_corner",
               "n": "sb_v_double_arrow", "s": "sb_v_double_arrow",
               "e": "sb_h_double_arrow", "w": "sb_h_double_arrow",
               "move": "fleur", None: "arrow"}
    
# Status banner colors per mode
STATUS_COLORS = {
    True:  {"good": "#00a37a", "bad": "#d9453a", "none": "#4a4f55"},   # dark mode
    False: {"good": "#18a689", "bad": "#d9453a", "none": "#95a5a6"},   # light mode
}

# Sample image shown behind the focus zones in demo mode (looked up next to this script)
PREVIEW_IMAGE = Path(__file__).resolve().parent / "ColorSampleImage.jpg"
PREVIEW_IMAGE_FIT = "cover"  # "cover" = crop to fill (no distortion), "stretch" = squash to frame

# ----------------------------------------------------------------------------
# CONFIG
# ----------------------------------------------------------------------------
DEFAULT_CONFIG = {
    "expected_rotation": 0,                 # 0 / 90 / 180 / 270
    "poll_ms": 200,                         # how often the status is checked
    "dark_mode": True,                      # light/dark theme
    "frame_size": [640, 480],               # camera frame size (for preview scaling)
    "zones": {
        "zone1": {"x": 100, "y": 200, "w": 80, "h": 40},
        "zone2": {"x": 300, "y": 200, "w": 80, "h": 40},
    },
    # Clockwise order around the object: C1 -> C2 -> C3 -> C4
    # Shared by both zones. "tolerance" = max RGB distance that still counts as this color.
    "corner_colors": [
        {"name": "Red",    "rgb": [255, 0, 0],   "tolerance": DEFAULT_TOLERANCE},
        {"name": "Green",  "rgb": [0, 200, 0],   "tolerance": DEFAULT_TOLERANCE},
        {"name": "Blue",   "rgb": [0, 0, 255],   "tolerance": DEFAULT_TOLERANCE},
        {"name": "Yellow", "rgb": [255, 255, 0], "tolerance": DEFAULT_TOLERANCE},
    ],
}


def load_config():
    cfg = deepcopy(DEFAULT_CONFIG)
    if CONFIG_FILE.exists():
        try:
            saved = json.loads(CONFIG_FILE.read_text())
            cfg.update(saved)
            # migrate old files that had one global tolerance
            legacy = saved.get("color_tolerance", DEFAULT_TOLERANCE)
            for c in cfg["corner_colors"]:
                c.setdefault("tolerance", legacy)
            cfg.pop("color_tolerance", None)
        except (json.JSONDecodeError, OSError, TypeError, AttributeError):
            cfg = deepcopy(DEFAULT_CONFIG)  # bad file -> defaults
    return cfg


def save_config(cfg):
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2))


def on_config_changed(cfg):
    """HOOK: called after settings are saved. Push zones/colors to the camera
    script here (socket, queue, shared file, etc.). The camera script could also
    just read rotation_config.json."""
    pass


# ----------------------------------------------------------------------------
# DETECTION SOURCE  (replace with real input from the camera script)
# ----------------------------------------------------------------------------
class DetectionSource:
    """Return (zone1_color, zone2_color) or None if no data.
    Each color may be a name string ("Red") or an (r, g, b) tuple."""
    def get(self):
        raise NotImplementedError


class ManualSource(DetectionSource):
    """Test source: values are set by the demo panel."""
    def __init__(self):
        self.value = None

    def get(self):
        return self.value


# ----------------------------------------------------------------------------
# ROTATION LOGIC
# ----------------------------------------------------------------------------
# (zone1_corner_index, zone2_corner_index) for each rotation.
# Only this exact order is valid; the reverse order is treated as "other".
ROTATION_PAIRS = {0: (0, 1), 90: (1, 2), 180: (2, 3), 270: (3, 0)}


@dataclass
class Result:
    signal: bool                 # False -> no data
    rotation: object = None      # 0/90/180/270/"other"
    good: bool = None
    seen: tuple = ("-", "-")     # color names seen by each zone


def identify_color(value, cfg):
    """Map a detected value (name or RGB) to a corner index, or None.
    RGB values must fall within that color's own tolerance; closest wins."""
    corners = cfg["corner_colors"]
    if isinstance(value, str):
        for i, c in enumerate(corners):
            if c["name"].lower() == value.lower():
                return i
        return None
    try:
        r, g, b = value
    except (TypeError, ValueError):
        return None
    matches = []
    for i, c in enumerate(corners):
        d = math.dist((r, g, b), c["rgb"])
        if d <= c["tolerance"]:
            matches.append((d, i))
    return min(matches)[1] if matches else None


def evaluate(detected, cfg):
    if detected is None:
        return Result(signal=False)
    i, j = (identify_color(v, cfg) for v in detected)
    names = tuple(cfg["corner_colors"][k]["name"] if k is not None else "Unknown"
                  for k in (i, j))
    rotation = "other"
    for deg, pair in ROTATION_PAIRS.items():
        if (i, j) == pair:
            rotation = deg
    return Result(True, rotation, rotation == cfg["expected_rotation"], names)


# ----------------------------------------------------------------------------
# STATUS SCREEN
# ----------------------------------------------------------------------------
class StatusScreen(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=20)
        self.app = app

        # --- header
        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="Rotation Monitor", font=(FONT, 20, "bold")).pack(side="left")
        ttk.Button(top, text="⚙  Settings", bootstyle="primary-outline",
                   command=lambda: app.show("SettingsScreen")).pack(side="right")
        ttk.Separator(self).pack(fill="x", pady=(12, 18))

        # --- big status banner
        ttk.Label(self, text="ROTATION STATUS", bootstyle="secondary",
                  font=(FONT, 10, "bold")).pack(anchor="w", pady=(0, 6))
        self.indicator = ttk.Label(self, text="NO SIGNAL", anchor="center",
                                   font=(FONT, 44, "bold"), foreground="white",
                                   background=STATUS_COLORS[app.dark]["none"],
                                   padding=(0, 50))
        self.indicator.pack(fill="x")

        # --- info cards
        cards = ttk.Frame(self)
        cards.pack(fill="x", pady=20)
        self.val = {}
        for col, (key, title) in enumerate((("expected", "Expected"), ("detected", "Detected"),
                                            ("z1", "Zone 1 sees"), ("z2", "Zone 2 sees"))):
            cards.columnconfigure(col, weight=1, uniform="card")
            lf = ttk.LabelFrame(cards, text=title, padding=(12, 8))
            lf.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 8, 0))
            self.val[key] = ttk.Label(lf, text="-", font=(FONT, 15, "bold"))
            self.val[key].pack(anchor="w")

        self.demo_boxes = []
        if DEMO_MODE:
            self._build_demo_panel()

    # ---- demo panel (remove when the real source is connected)
    def _build_demo_panel(self):
        box = ttk.LabelFrame(self, text="Demo / test input (remove when real source is connected)",
                             padding=10)
        box.pack(fill="x", pady=10)
        self.demo1 = tk.StringVar(value="(none)")
        self.demo2 = tk.StringVar(value="(none)")
        ttk.Label(box, text="Zone 1:").grid(row=0, column=0, padx=(0, 5))
        cb1 = ttk.Combobox(box, textvariable=self.demo1, width=10, state="readonly")
        cb1.grid(row=0, column=1)
        ttk.Label(box, text="Zone 2:").grid(row=0, column=2, padx=(15, 5))
        cb2 = ttk.Combobox(box, textvariable=self.demo2, width=10, state="readonly")
        cb2.grid(row=0, column=3)
        ttk.Button(box, text="Send", bootstyle="primary",
                   command=self._send_demo).grid(row=0, column=4, padx=15)
        self.demo_boxes = [cb1, cb2]
        self.refresh_demo_names()

    def refresh_demo_names(self):
        names = ["(none)"] + [c["name"] for c in self.app.cfg["corner_colors"]]
        for cb in self.demo_boxes:
            cb.config(values=names)

    def _send_demo(self):
        a, b = self.demo1.get(), self.demo2.get()
        self.app.source.value = None if "(none)" in (a, b) else (a, b)

    # ---- display
    def update_status(self, res, cfg):
        pal = STATUS_COLORS[self.app.dark]
        self.val["expected"].config(text=f"{cfg['expected_rotation']}°")
        if not res.signal:
            self.indicator.config(text="NO SIGNAL", background=pal["none"])
            for k in ("detected", "z1", "z2"):
                self.val[k].config(text="-")
            return
        if res.good:
            self.indicator.config(text="CORRECT", background=pal["good"])
        else:
            self.indicator.config(text="INCORRECT", background=pal["bad"])
        rot = f"{res.rotation}°" if res.rotation != "other" else "Other (invalid)"
        self.val["detected"].config(text=rot)
        self.val["z1"].config(text=res.seen[0])
        self.val["z2"].config(text=res.seen[1])


# ----------------------------------------------------------------------------
# COLOR EDITOR ROW  (one per indicator color)
# ----------------------------------------------------------------------------
class ColorEditor:
    LABELS = {"RGB": ("R", "G", "B"), "HSV": ("H", "S", "V")}
    RANGES = {"RGB": ((0, 255), (0, 255), (0, 255)),
              "HSV": ((0, 360), (0, 100), (0, 100))}

    def __init__(self, parent, row, index, on_change):
        self.on_change = on_change
        self.mode = "RGB"
        self.rgb = [0, 0, 0]
        self._busy = False
        self.name = tk.StringVar()
        self.tol = tk.StringVar()
        self.f = [tk.StringVar() for _ in range(3)]

        ttk.Label(parent, text=f"C{index + 1}", font=(FONT, 10, "bold")).grid(
            row=row, column=0, padx=(0, 6), pady=4)
        ttk.Entry(parent, textvariable=self.name, width=11).grid(row=row, column=1, padx=4)
        self.swatch = tk.Label(parent, width=6, relief="solid", bd=1)
        self.swatch.grid(row=row, column=2, padx=6, ipady=3)
        ttk.Button(parent, text="Pick…", width=6, bootstyle="secondary-outline",
                   command=self.pick).grid(row=row, column=3, padx=(0, 12))

        self.lbls, self.spins = [], []
        for k in range(3):
            lbl = ttk.Label(parent, text="R")
            lbl.grid(row=row, column=4 + 2 * k, padx=(4, 2))
            sp = ttk.Spinbox(parent, from_=0, to=255, textvariable=self.f[k], width=5)
            sp.grid(row=row, column=5 + 2 * k)
            self.lbls.append(lbl)
            self.spins.append(sp)
            self.f[k].trace_add("write", lambda *_: self._fields_changed())

        ttk.Label(parent, text="Tolerance").grid(row=row, column=10, padx=(16, 4))
        ttk.Spinbox(parent, from_=0, to=MAX_TOLERANCE, textvariable=self.tol,
                    width=5).grid(row=row, column=11)

    # ---- conversions
    def _fields_to_rgb(self):
        """Parse the 3 fields in the current mode -> [r,g,b]. Raises ValueError."""
        vals = [float(v.get()) for v in self.f]
        for v, (lo, hi), lab in zip(vals, self.RANGES[self.mode], self.LABELS[self.mode]):
            if not lo <= v <= hi:
                raise ValueError(f"{lab} must be between {lo} and {hi}")
        if self.mode == "RGB":
            return [int(round(v)) for v in vals]
        r, g, b = colorsys.hsv_to_rgb(vals[0] / 360, vals[1] / 100, vals[2] / 100)
        return [int(round(r * 255)), int(round(g * 255)), int(round(b * 255))]

    def _rgb_to_fields(self):
        self._busy = True
        if self.mode == "RGB":
            vals = self.rgb
        else:
            h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in self.rgb))
            vals = [round(h * 360), round(s * 100), round(v * 100)]
        for var, val in zip(self.f, vals):
            var.set(int(val))
        self._busy = False

    def _update_swatch(self):
        self.swatch.config(bg="#%02x%02x%02x" % tuple(self.rgb))

    # ---- events
    def _fields_changed(self):
        if self._busy:
            return
        try:
            self.rgb = self._fields_to_rgb()
        except ValueError:
            return          # half-typed / out-of-range: ignore until valid
        self._update_swatch()
        self.on_change()

    def pick(self):
        res = colorchooser.askcolor(color="#%02x%02x%02x" % tuple(self.rgb),
                                    title="Choose color")
        if res and res[0]:
            self.set_rgb([int(c) for c in res[0]])

    # ---- public
    def set_rgb(self, rgb):
        self.rgb = list(rgb)
        self._rgb_to_fields()
        self._update_swatch()

    def set_mode(self, mode):
        self.mode = mode
        for k in range(3):
            lo, hi = self.RANGES[mode][k]
            self.lbls[k].config(text=self.LABELS[mode][k])
            self.spins[k].config(from_=lo, to=hi)
        self._rgb_to_fields()

    def commit(self):
        """Strict read for saving. Returns dict or raises ValueError."""
        name = self.name.get().strip()
        if not name:
            raise ValueError("Color names can't be empty")
        rgb = self._fields_to_rgb()
        try:
            tol = int(self.tol.get())
        except ValueError:
            raise ValueError(f"Tolerance for '{name}' must be a whole number")
        if not 0 <= tol <= MAX_TOLERANCE:
            raise ValueError(f"Tolerance for '{name}' must be 0-{MAX_TOLERANCE}")
        self.rgb = rgb
        return {"name": name, "rgb": rgb, "tolerance": tol}


# ----------------------------------------------------------------------------
# SETTINGS SCREEN
# ----------------------------------------------------------------------------
class SettingsScreen(ttk.Frame):
    PREVIEW_W, PREVIEW_H = 560, 420     # starting (minimum) preview size; it grows with the window
    ZONE_COLORS = {"zone1": "#ff9800", "zone2": "#00e5ff"}

    def __init__(self, parent, app):
        super().__init__(parent, padding=20)
        self.app = app
        self.v = {}             # tk variables
        self.editors = []       # ColorEditor x4
        self.mode = tk.StringVar(value="RGB")
        self.dark = tk.BooleanVar(value=app.dark)

        # let the preview column / row soak up extra window space
        self.columnconfigure(1, weight=1)
        self.rowconfigure(2, weight=1)

        # current canvas size (updated whenever the window is resized)
        self.pw, self.ph = self.PREVIEW_W, self.PREVIEW_H
        self._resize_job = None

        # drag state
        self._drag = None           # active drag info, or None
        self._hover = None          # zone currently under the mouse
        self._suppress = False      # True while we set several vars at once
        self._cursor_mode = "unset"

        # preview background image (demo mode only)
        self._src_img = None    # PIL image, loaded once
        self._bg_photo = None   # Tk image - must keep a reference or it disappears
        self._bg_key = None     # on-canvas size the cached photo was built for
        self._img_note = ""
        if DEMO_MODE:
            self._load_preview_image()

        # --- header with Back button
        head = ttk.Frame(self)
        head.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(head, text="Settings", font=(FONT, 20, "bold")).pack(side="left")
        ttk.Button(head, text="←  Back to Status (discard changes)", bootstyle="secondary-outline",
                   command=lambda: app.show("StatusScreen")).pack(side="right")
        ttk.Separator(self).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(12, 10))

        left = ttk.Frame(self)
        left.grid(row=2, column=0, sticky="n", padx=(0, 18))
        right = ttk.Frame(self)
        right.grid(row=2, column=1, sticky="nsew")

        # --- General
        gen = ttk.LabelFrame(left, text="General", padding=10)
        gen.pack(fill="x", pady=4)
        self.v["expected"] = tk.StringVar()
        ttk.Label(gen, text="Expected rotation:").grid(row=0, column=0, sticky="w", pady=2)
        ttk.Combobox(gen, textvariable=self.v["expected"], values=["0", "90", "180", "270"],
                     width=6, state="readonly").grid(row=0, column=1, padx=5, sticky="w")
        self._spin(gen, "frame_w", "Frame width:", 1, 0)
        self._spin(gen, "frame_h", "Frame height:", 2, 0)
        ttk.Checkbutton(gen, text="Dark mode", variable=self.dark, bootstyle="round-toggle",
                        command=self._theme_changed).grid(row=3, column=0, columnspan=2,
                                                          sticky="w", pady=(8, 0))

        # --- Zones
        for key, label in (("zone1", "Focus Zone 1"), ("zone2", "Focus Zone 2")):
            f = ttk.LabelFrame(left, text=label, padding=10)
            f.pack(fill="x", pady=4)
            for n, (field, txt) in enumerate((("x", "X:"), ("y", "Y:"),
                                              ("w", "Width:"), ("h", "Height:"))):
                self._spin(f, f"{key}_{field}", txt, n // 2, 0 if n % 2 == 0 else 2)

        # --- Preview (fills all the space the window gives it)
        pf = ttk.LabelFrame(right, text="Focus zone preview", padding=10)
        pf.pack(fill="both", expand=True, pady=4)
        ttk.Label(pf, text="Drag a zone to move it  •  drag its edges or corners to resize",
                  bootstyle="secondary", font=(FONT, 9)).pack(side="bottom", pady=(6, 0))
        self.canvas = tk.Canvas(pf, width=self.PREVIEW_W, height=self.PREVIEW_H,
                                bg="#222222", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        # HOOK: for live use, draw the current camera frame on this canvas instead of the sample image

        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<Button-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)

        # --- Colors (full width)
        cf = ttk.LabelFrame(self, padding=10,
                            text="Indicator colors - clockwise C1→C4, shared by both zones")
        cf.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        modebar = ttk.Frame(cf)
        modebar.grid(row=0, column=0, columnspan=12, sticky="w", pady=(0, 8))
        ttk.Label(modebar, text="Enter values as:").pack(side="left", padx=(0, 8))
        for m in ("RGB", "HSV"):
            ttk.Radiobutton(modebar, text=m, value=m, variable=self.mode,
                            bootstyle="primary-outline-toolbutton", width=6,
                            command=self._mode_changed).pack(side="left", padx=2)
        ttk.Label(modebar, text="    Tolerance = max RGB distance (0-442)",
                  bootstyle="secondary").pack(side="left")
        for i in range(4):
            self.editors.append(ColorEditor(cf, i + 1, i, on_change=lambda: None))

        # --- Save bar
        bar = ttk.Frame(self)
        bar.grid(row=4, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(bar, text="Save & Apply", bootstyle="success", width=16,
                   command=self.save).pack(side="left")

        for var in self.v.values():
            var.trace_add("write", self._var_written)

    # ---- helpers
    def _spin(self, parent, key, text, row, col):
        self.v[key] = tk.StringVar()
        ttk.Label(parent, text=text).grid(row=row, column=col, sticky="w", padx=(0, 4), pady=2)
        ttk.Spinbox(parent, from_=0, to=10000, textvariable=self.v[key], width=7).grid(
            row=row, column=col + 1, padx=(0, 10))

    def _var_written(self, *_):
        if not self._suppress:          # skipped during drags (we redraw once instead)
            self.draw_preview()

    def _theme_changed(self):
        self.app.apply_theme(self.dark.get())     # live preview; saved only on Save & Apply

    def _mode_changed(self):
        for ed in self.editors:
            ed.set_mode(self.mode.get())

    def _int(self, key):
        return int(self.v[key].get())

    def _on_canvas_resize(self, e):
        """Window/panel was resized: remember the new canvas size and redraw (debounced)."""
        if (e.width, e.height) == (self.pw, self.ph):
            return
        self.pw, self.ph = e.width, e.height
        if self._resize_job:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(30, self._finish_resize)

    def _finish_resize(self):
        self._resize_job = None
        self.draw_preview()

    def _frame_geometry(self):
        """(frame_w, frame_h, scale, offset_x, offset_y) or None if fields aren't valid yet.
        The camera frame is scaled to fit the canvas and centered in it."""
        try:
            fw, fh = self._int("frame_w"), self._int("frame_h")
            if fw <= 0 or fh <= 0 or self.pw < 10 or self.ph < 10:
                return None
            s = min(self.pw / fw, self.ph / fh)
            return fw, fh, s, (self.pw - fw * s) / 2, (self.ph - fh * s) / 2
        except ValueError:
            return None

    def _zone_rect(self, z):
        """(x, y, w, h) in camera pixels, or None if the fields aren't valid yet."""
        try:
            return tuple(self._int(f"{z}_{f}") for f in ("x", "y", "w", "h"))
        except ValueError:
            return None

    # ---- mouse: hit testing
    def _hit_test(self, cx, cy):
        """Return (zone, mode) under the mouse, or None.
        mode is 'move' or a resize handle: n, s, e, w, ne, nw, se, sw."""
        geo = self._frame_geometry()
        if geo is None:
            return None
        _, _, s, ox, oy = geo
        move_hit = None
        for z in ("zone2", "zone1"):            # zone 2 is drawn last, so it's "on top"
            r = self._zone_rect(z)
            if r is None:
                continue
            x, y, w, h = r
            l, t = ox + x * s, oy + y * s
            rt, b = ox + (x + w) * s, oy + (y + h) * s
            mx = max(3, min(HANDLE_PX, (rt - l) / 3))     # smaller grab area on tiny zones
            my = max(3, min(HANDLE_PX, (b - t) / 3))
            if not (l - mx <= cx <= rt + mx and t - my <= cy <= b + my):
                continue
            horiz = "w" if abs(cx - l) <= mx else "e" if abs(cx - rt) <= mx else ""
            vert = "n" if abs(cy - t) <= my else "s" if abs(cy - b) <= my else ""
            mode = (vert + horiz) or "move"
            if mode != "move":
                return z, mode                  # edges/corners win over a move
            move_hit = move_hit or (z, "move")
        return move_hit

    def _set_cursor(self, mode):
        if mode == self._cursor_mode:
            return
        self._cursor_mode = mode
        try:
            self.canvas.config(cursor=CURSORS.get(mode, "arrow"))
        except tk.TclError:
            self.canvas.config(cursor="arrow")

    # ---- mouse: events
    def _on_motion(self, e):
        if self._drag:
            return
        hit = self._hit_test(e.x, e.y)
        self._set_cursor(hit[1] if hit else None)
        hover = hit[0] if hit else None
        if hover != self._hover:
            self._hover = hover
            self.draw_preview()

    def _on_leave(self, e):
        if self._drag:
            return
        self._set_cursor(None)
        if self._hover is not None:
            self._hover = None
            self.draw_preview()

    def _on_press(self, e):
        hit = self._hit_test(e.x, e.y)
        if hit is None:
            return
        z, mode = hit
        self._drag = {"zone": z, "mode": mode, "sx": e.x, "sy": e.y,
                      "rect": self._zone_rect(z)}
        self._set_cursor(mode)
        self.draw_preview()

    def _on_drag(self, e):
        d = self._drag
        geo = self._frame_geometry()
        if not d or geo is None:
            return
        fw, fh, s, _, _ = geo
        dx = round((e.x - d["sx"]) / s)         # mouse movement in camera pixels
        dy = round((e.y - d["sy"]) / s)
        x0, y0, w0, h0 = d["rect"]
        l, t, r, b = x0, y0, x0 + w0, y0 + h0
        mode = d["mode"]

        if mode == "move":
            l = max(0, min(x0 + dx, fw - w0))
            t = max(0, min(y0 + dy, fh - h0))
            r, b = l + w0, t + h0
        else:
            if "w" in mode:
                l = max(0, min(l + dx, r - MIN_ZONE))
            if "e" in mode:
                r = min(fw, max(r + dx, l + MIN_ZONE))
            if "n" in mode:
                t = max(0, min(t + dy, b - MIN_ZONE))
            if "s" in mode:
                b = min(fh, max(b + dy, t + MIN_ZONE))

        z = d["zone"]
        self._suppress = True                   # set 4 values, then redraw once
        try:
            self.v[f"{z}_x"].set(l)
            self.v[f"{z}_y"].set(t)
            self.v[f"{z}_w"].set(r - l)
            self.v[f"{z}_h"].set(b - t)
        finally:
            self._suppress = False
        self.draw_preview()

    def _on_release(self, e):
        self._drag = None
        hit = self._hit_test(e.x, e.y)
        self._hover = hit[0] if hit else None
        self._set_cursor(hit[1] if hit else None)
        self.draw_preview()

    # ---- preview background image
    def _load_preview_image(self):
        if not PIL_OK:
            self._img_note = "Install Pillow to show sample image:  pip install pillow"
        elif not PREVIEW_IMAGE.exists():
            self._img_note = f"Sample image not found: {PREVIEW_IMAGE.name}"
        else:
            try:
                img = Image.open(PREVIEW_IMAGE).convert("RGB")
                img.thumbnail((1600, 1600))     # smaller copy = faster resizing later
                self._src_img = img
            except OSError:
                self._img_note = f"Could not open {PREVIEW_IMAGE.name}"

    def _background(self, fw, fh, scale):
        """Return the sample image sized to the on-canvas camera frame (cached)."""
        if self._src_img is None:
            return None
        size = (max(1, round(fw * scale)), max(1, round(fh * scale)))
        if self._bg_key != size:
            if PREVIEW_IMAGE_FIT == "stretch":
                img = self._src_img.resize(size, Image.LANCZOS)
            else:
                img = ImageOps.fit(self._src_img, size, Image.LANCZOS)  # center-crop to fill
            self._bg_photo = ImageTk.PhotoImage(img)
            self._bg_key = size
        return self._bg_photo

    def load_from_config(self, cfg):
        self.v["expected"].set(str(cfg["expected_rotation"]))
        self.v["frame_w"].set(cfg["frame_size"][0])
        self.v["frame_h"].set(cfg["frame_size"][1])
        for z in ("zone1", "zone2"):
            for f in ("x", "y", "w", "h"):
                self.v[f"{z}_{f}"].set(cfg["zones"][z][f])
        self.dark.set(bool(cfg.get("dark_mode", True)))
        for ed, c in zip(self.editors, cfg["corner_colors"]):
            ed.name.set(c["name"])
            ed.tol.set(c["tolerance"])
            ed.set_mode(self.mode.get())
            ed.set_rgb(c["rgb"])
        self._drag = None
        self._hover = None
        self.draw_preview()

    def draw_preview(self):
        self.canvas.delete("all")
        geo = self._frame_geometry()
        if geo is None:
            return                              # ignore half-typed values
        fw, fh, s, ox, oy = geo
        try:
            bg = self._background(fw, fh, s)
            if bg is not None:
                self.canvas.create_image(ox, oy, image=bg, anchor="nw")
            self.canvas.create_rectangle(ox, oy, ox + fw * s, oy + fh * s, outline="#888888")

            active = self._drag["zone"] if self._drag else self._hover
            for z, col in self.ZONE_COLORS.items():
                r = self._zone_rect(z)
                if r is None:
                    continue
                x, y, w, h = r
                l, t = ox + x * s, oy + y * s
                rt, b = ox + (x + w) * s, oy + (y + h) * s
                is_active = (z == active)
                self.canvas.create_rectangle(l, t, rt, b, outline=col,
                                             width=3 if is_active else 2)

                # label (shows exact numbers while the zone is active)
                text = f"{z[-1]}: x{x} y{y}  {w}×{h}" if is_active else z[-1]
                ty = t - 9 if t - oy >= 16 else b + 9
                self.canvas.create_text(l + 4, ty + 1, text=text, fill="#000000",
                                        anchor="w", font=(FONT, 9, "bold"))   # shadow
                self.canvas.create_text(l + 3, ty, text=text, fill=col,
                                        anchor="w", font=(FONT, 9, "bold"))

                # grab handles on the active zone
                if is_active:
                    pts = [(l, t), (rt, t), (l, b), (rt, b)]
                    if rt - l > 40:
                        pts += [((l + rt) / 2, t), ((l + rt) / 2, b)]
                    if b - t > 40:
                        pts += [(l, (t + b) / 2), (rt, (t + b) / 2)]
                    for px, py in pts:
                        self.canvas.create_rectangle(px - 3, py - 3, px + 3, py + 3,
                                                     fill=col, outline="#000000")

            if self._img_note:
                self.canvas.create_text(6, self.ph - 6, text=self._img_note,
                                        fill="#aaaaaa", anchor="sw", font=(FONT, 8))
        except tk.TclError:
            pass

    def save(self):
        try:
            cfg = deepcopy(self.app.cfg)
            cfg["expected_rotation"] = int(self.v["expected"].get())
            cfg["frame_size"] = [self._int("frame_w"), self._int("frame_h")]
            cfg["dark_mode"] = bool(self.dark.get())
            for z in ("zone1", "zone2"):
                zc = {f: self._int(f"{z}_{f}") for f in ("x", "y", "w", "h")}
                if zc["w"] <= 0 or zc["h"] <= 0:
                    raise ValueError(f"{z} width/height must be > 0")
                if zc["x"] + zc["w"] > cfg["frame_size"][0] or zc["y"] + zc["h"] > cfg["frame_size"][1]:
                    raise ValueError(f"{z} extends outside the camera frame")
                cfg["zones"][z] = zc
            colors = [ed.commit() for ed in self.editors]
            if len({c["name"].lower() for c in colors}) != 4:
                raise ValueError("Color names must be unique")
            cfg["corner_colors"] = colors
        except ValueError as e:
            messagebox.showerror("Invalid settings", str(e))
            return

        # warn if two colors' tolerance ranges overlap
        overlaps = []
        for a in range(4):
            for b in range(a + 1, 4):
                ca, cb = colors[a], colors[b]
                if math.dist(ca["rgb"], cb["rgb"]) < ca["tolerance"] + cb["tolerance"]:
                    overlaps.append(f"{ca['name']} / {cb['name']}")
        if overlaps and not messagebox.askyesno(
                "Overlapping colors",
                "These colors have overlapping tolerance ranges:\n  "
                + "\n  ".join(overlaps)
                + "\n\nWhen a detected color fits both, the closest one is used.\n"
                  "Save anyway?"):
            return

        self.app.cfg = cfg
        save_config(cfg)
        on_config_changed(cfg)
        self.app.show("StatusScreen")


# ----------------------------------------------------------------------------
# APP
# ----------------------------------------------------------------------------
class App(ttk.Window):
    def __init__(self, source):
        cfg = load_config()
        dark = bool(cfg.get("dark_mode", True))
        super().__init__(themename=THEME_DARK if dark else THEME_LIGHT)
        self.title("Rotation Monitor")
        self.cfg = cfg
        self.dark = dark            # theme currently applied
        self.source = source
        self.current = None

        container = ttk.Frame(self)
        container.pack(fill="both", expand=True)
        container.rowconfigure(0, weight=1)
        container.columnconfigure(0, weight=1)

        self.screens = {}
        for cls in (StatusScreen, SettingsScreen):
            screen = cls(container, self)
            screen.grid(row=0, column=0, sticky="nsew")   # stacked; tkraise swaps them
            self.screens[cls.__name__] = screen

        # Auto-size the window to fit the largest screen (Settings)
        self.update_idletasks()
        w = min(container.winfo_reqwidth() + 40, self.winfo_screenwidth() - 80)
        h = min(container.winfo_reqheight() + 40, self.winfo_screenheight() - 120)
        self.geometry(f"{w}x{h}")
        self.minsize(w, h)

        # Esc = back to status screen from settings
        self.bind("<Escape>", lambda e: self.current == "SettingsScreen"
                  and self.show("StatusScreen"))

        self.show("StatusScreen")
        self.poll()

    def apply_theme(self, dark):
        """Switch between the dark and light theme (no-op if already applied)."""
        dark = bool(dark)
        if dark == self.dark:
            return
        self.dark = dark
        ttk.Style().theme_use(THEME_DARK if dark else THEME_LIGHT)

    def show(self, name):
        if name == "SettingsScreen":
            self.screens[name].load_from_config(self.cfg)
        else:
            self.apply_theme(self.cfg.get("dark_mode", True))   # reverts unsaved theme preview
            self.screens["StatusScreen"].refresh_demo_names()
        self.screens[name].tkraise()
        self.current = name

    def poll(self):
        """Automatic status check."""
        result = evaluate(self.source.get(), self.cfg)
        self.screens["StatusScreen"].update_status(result, self.cfg)
        self.after(self.cfg["poll_ms"], self.poll)


if __name__ == "__main__":
    App(ManualSource()).mainloop()