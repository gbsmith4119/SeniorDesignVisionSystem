import os
import cv2
from picamera2 import Picamera2

# Area of Interest (x, y, width, height) for 320x240
x, y, w, h = 110, 70, 60, 60

# Detection thresholds
DOMINANCE_THRESHOLD = 55.0   # How strongly the target color must stand out over non-target channels
MIN_COLOR_LEVEL = 95.0       # Minimum brightness for the dominant channel(s) to ignore dark noise
YELLOW_BALANCE_MAX = 45.0    # Max allowed |R - G| difference for yellow so orange/red/green don't misclassify

FRAME_WIDTH = 320
FRAME_HEIGHT = 240
PRINT_EVERY_N_FRAMES = 15

# BGR colors for OpenCV rectangle and text
COLOR_MAP = {
    "NONE": (128, 128, 128),    # Grey when no target color is detected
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


def detect_color(avg_r: float, avg_g: float, avg_b: float):
    """Return (detected_color_name, score) using channel dominance."""
    # Check Yellow first (both Red and Green strong, Blue low)
    yellow_base = min(avg_r, avg_g)
    yellow_score = yellow_base - avg_b
    if (
        yellow_score > DOMINANCE_THRESHOLD
        and yellow_base >= MIN_COLOR_LEVEL
        and abs(avg_r - avg_g) <= YELLOW_BALANCE_MAX
    ):
        return "YELLOW", yellow_score

    # Check single-channel dominance for Red, Green, and Blue
    candidates = [
        ("RED", avg_r, avg_r - max(avg_g, avg_b)),
        ("GREEN", avg_g, avg_g - max(avg_r, avg_b)),
        ("BLUE", avg_b, avg_b - max(avg_r, avg_g)),
    ]

    best_name, best_level, best_score = max(candidates, key=lambda item: item[2])
    if best_score > DOMINANCE_THRESHOLD and best_level >= MIN_COLOR_LEVEL:
        return best_name, best_score

    return "NONE", best_score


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
        # In Picamera2 "RGB888" memory layout: index 0 = Blue, 1 = Green, 2 = Red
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

        # Slice each channel inside the AOI once
        aoi = frame[y0:y1, x0:x1]
        avg_blue = float(aoi[:, :, 0].mean())
        avg_green = float(aoi[:, :, 1].mean())
        avg_red = float(aoi[:, :, 2].mean())

        new_color, score = detect_color(avg_red, avg_green, avg_blue)
        state_changed = new_color != detected_color
        detected_color = new_color

        # Turn onboard ACT LED ON whenever any of the 4 colors is detected
        should_led_be_on = detected_color != "NONE"
        if should_led_be_on != led_on:
            led_on = should_led_be_on
            write_sysfs(brightness_path, "1" if led_on else "0")

        outline_color = COLOR_MAP[detected_color]
        cv2.rectangle(frame, (x0, y0), (x1, y1), outline_color, 2)
        cv2.putText(
            frame,
            f"Color: {detected_color} ({score:.0f})",
            (10, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            outline_color,
            2,
        )

        cv2.imshow("Raspberry Pi Camera AOI", frame)

        if state_changed or (frame_count % PRINT_EVERY_N_FRAMES == 0):
            print(
                f"R:{avg_red:.1f} G:{avg_green:.1f} B:{avg_blue:.1f} | "
                f"Detected: {detected_color} (score:{score:.1f}) | LED: {'ON' if led_on else 'OFF'}"
            )

        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
finally:
    write_sysfs(brightness_path, "0")
    write_sysfs(trigger_path, "mmc0")
    picam2.stop()
    cv2.destroyAllWindows()
