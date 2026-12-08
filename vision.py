import os
import cv2
import numpy as np
from picamera2 import Picamera2

# Area of Interest (x, y, width, height) for 320x240
x, y, w, h = 125, 85, 30, 30

# Per-color dominance thresholds (lower = easier to trigger)
RED_DOMINANCE = 35.0
GREEN_DOMINANCE = 22.0
BLUE_DOMINANCE = 22.0
YELLOW_DOMINANCE = 22.0

# Per-color minimum brightness floors (lower = works in dimmer light / on darker surfaces)
MIN_RED_LEVEL = 75.0
MIN_GREEN_LEVEL = 55.0
MIN_BLUE_LEVEL = 55.0
MIN_YELLOW_LEVEL = 55.0

YELLOW_BALANCE_MAX = 65.0       # Max allowed |R - G| spread for yellow
RED_MAX_GREEN_RATIO = 0.65      # Blocks dim yellow from triggering as RED

# Fraction of AOI pixels (0.0 to 1.0) that must qualify to trigger detection
MIN_PIXEL_RATIO = 0.20

FRAME_WIDTH = 320
FRAME_HEIGHT = 240
PRINT_EVERY_N_FRAMES = 15

# BGR colors for OpenCV rectangle and text
COLOR_MAP = {
    "NONE": (128, 128, 128),    # Grey when no color meets MIN_PIXEL_RATIO
    "RED": (0, 0, 255),         # Red (BGR)
    "GREEN": (0, 255, 0),       # Green (BGR)
    "BLUE": (255, 0, 0),        # Blue (BGR)
    "YELLOW": (0, 255, 255),    # Yellow (BGR)
}

# Locate onboard ACT LED sysfs path (fallback to led0 if ACT is absent)
led_base = "/sys/class/leds/ACT" if os.path.exists("/sys/class/leds/ACT") else "/sys/class/leds/led0"
trigger_path = os.path.join(led_base, "trigger")
brightness_path = os.path.join(led_base, "brightness")


def write_sysfs(path: str, value: str):
    if not os.path.exists(path):
        return
    try:
        with open(path, "w") as f:
            f.write(value)
    except PermissionError:
        pass


def detect_color_pixel_ratio(aoi_bgr: np.ndarray):
    """Return (color_name, score, ratio_pct, ratios_dict) using qualifying AOI pixels."""
    ratios_dict = {"RED": 0.0, "GREEN": 0.0, "BLUE": 0.0, "YELLOW": 0.0}
    if aoi_bgr.size == 0:
        return "NONE", 0.0, 0.0, ratios_dict

    # Picamera2 "RGB888" memory layout: index 0 = B, index 1 = G, index 2 = R
    b = aoi_bgr[:, :, 0].astype(np.int16)
    g = aoi_bgr[:, :, 1].astype(np.int16)
    r = aoi_bgr[:, :, 2].astype(np.int16)
    total_pixels = b.size

    y_min = np.minimum(r, g)
    y_diff = y_min - b
    yellow_mask = (
        (y_diff > YELLOW_DOMINANCE)
        & (y_min >= MIN_YELLOW_LEVEL)
        & (np.abs(r - g) <= YELLOW_BALANCE_MAX)
    )

    r_diff = r - np.maximum(g, b)
    not_yellow_like = g <= (r.astype(np.float32) * RED_MAX_GREEN_RATIO)
    red_mask = (
        (r_diff > RED_DOMINANCE)
        & (r >= MIN_RED_LEVEL)
        & not_yellow_like
    )

    g_diff = g - np.maximum(r, b)
    green_mask = (g_diff > GREEN_DOMINANCE) & (g >= MIN_GREEN_LEVEL)

    b_diff = b - np.maximum(r, g)
    blue_mask = (b_diff > BLUE_DOMINANCE) & (b >= MIN_BLUE_LEVEL)

    candidates = [
        ("YELLOW", yellow_mask, y_diff),
        ("RED", red_mask, r_diff),
        ("GREEN", green_mask, g_diff),
        ("BLUE", blue_mask, b_diff),
    ]

    best_color = "NONE"
    best_ratio = 0.0
    best_score = 0.0
    fallback_ratio = 0.0
    fallback_score = 0.0

    for color_name, mask, diff_map in candidates:
        cnt = int(np.count_nonzero(mask))
        ratio = cnt / total_pixels
        ratios_dict[color_name] = ratio * 100.0
        mean_diff = float(diff_map[mask].mean()) if cnt > 0 else 0.0

        if ratio > fallback_ratio:
            fallback_ratio = ratio
            fallback_score = mean_diff

        if ratio >= MIN_PIXEL_RATIO and ratio > best_ratio:
            best_color = color_name
            best_ratio = ratio
            best_score = mean_diff

    if best_color == "NONE":
        return "NONE", fallback_score, fallback_ratio * 100.0, ratios_dict

    return best_color, best_score, best_ratio * 100.0, ratios_dict


picam2 = Picamera2()
config = picam2.create_preview_configuration(
    main={"format": "RGB888", "size": (FRAME_WIDTH, FRAME_HEIGHT)},
    buffer_count=2,
)
picam2.configure(config)
picam2.start()

detected_color = "NONE"
led_on = False
write_sysfs(trigger_path, "none")
write_sysfs(brightness_path, "0")

frame_count = 0

try:
    while True:
        frame = picam2.capture_array()
        if frame is None or frame.size == 0:
            print("Can't receive frame")
            break

        frame_count += 1
        fh, fw = frame.shape[:2]

        x0 = max(0, min(x, fw - 1))
        y0 = max(0, min(y, fh - 1))
        x1 = max(x0 + 1, min(x0 + w, fw))
        y1 = max(y0 + 1, min(y0 + h, fh))

        aoi = frame[y0:y1, x0:x1]
        new_color, score, ratio_pct, ratios_dict = detect_color_pixel_ratio(aoi)

        state_changed = new_color != detected_color
        detected_color = new_color

        should_led_be_on = detected_color != "NONE"
        if should_led_be_on != led_on:
            led_on = should_led_be_on
            write_sysfs(brightness_path, "1" if led_on else "0")

        outline_color = COLOR_MAP[detected_color]
        cv2.rectangle(frame, (x0, y0), (x1, y1), outline_color, 2)
        cv2.putText(
            frame,
            f"{detected_color} | {ratio_pct:.0f}% (d:{score:.0f})",
            (10, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            outline_color,
            2,
        )

        cv2.imshow("Raspberry Pi Camera AOI", frame)

        if state_changed or (frame_count % PRINT_EVERY_N_FRAMES == 0):
            print(
                f"Detected: {detected_color} | "
                f"R:{ratios_dict['RED']:.0f}% G:{ratios_dict['GREEN']:.0f}% "
                f"B:{ratios_dict['BLUE']:.0f}% Y:{ratios_dict['YELLOW']:.0f}% "
                f"(min {MIN_PIXEL_RATIO * 100:.0f}%) | LED: {'ON' if led_on else 'OFF'}"
            )

        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
finally:
    write_sysfs(brightness_path, "0")
    write_sysfs(trigger_path, "mmc0")
    picam2.stop()
    cv2.destroyAllWindows()
