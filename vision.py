import os
import cv2

# Area of Interest (x, y, width, height) — scaled for 320x240 or clamped to frame size
x, y, w, h = 110, 70, 60, 60
THRESHOLD = 175.0
FRAME_WIDTH = 320
FRAME_HEIGHT = 240
TARGET_FPS = 30
USE_MJPG = True  # Set False if your camera or driver does not support MJPG
PRINT_EVERY_N_FRAMES = 15

# Locate onboard ACT LED sysfs path (fallback to led0 if ACT is absent)
led_base = "/sys/class/leds/ACT" if os.path.exists("/sys/class/leds/ACT") else "/sys/class/leds/led0"
trigger_path = os.path.join(led_base, "trigger")
brightness_path = os.path.join(led_base, "brightness")
has_sysfs_led = os.path.exists(brightness_path)


def write_sysfs(path: str, value: str):
    if not os.path.exists(path):
        return
    try:
        with open(path, "w") as f:
            f.write(value)
    except PermissionError:
        pass


def open_camera(index: int = 0):
    cap = cv2.VideoCapture(index, cv2.CAP_V4L2)
    if not cap.isOpened():
        cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        return None

    # Set low-memory stream properties before reading frames
    if USE_MJPG:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)
    cap.set(cv2.CAP_PROP_FPS, TARGET_FPS)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


cap = open_camera(0)
if cap is None:
    print("Cannot open camera")
    raise SystemExit(1)

# Default state: LED OFF, outline RED (BGR)
led_on = False
write_sysfs(trigger_path, "none")
write_sysfs(brightness_path, "0")

frame_count = 0

try:
    while True:
        ret, frame = cap.read()
        if not ret or frame is None:
            print("Can't receive frame")
            break

        frame_count += 1
        fh, fw = frame.shape[:2]

        # Clamp AOI to frame bounds to avoid out-of-range slices
        x0 = max(0, min(x, fw - 1))
        y0 = max(0, min(y, fh - 1))
        x1 = max(x0 + 1, min(x0 + w, fw))
        y1 = max(y0 + 1, min(y0 + h, fh))

        # Direct mean over the red channel (index 2 in BGR) inside the AOI
        avg_red = float(frame[y0:y1, x0:x1, 2].mean())

        # Latch state: ON/GREEN above threshold, OFF/RED below threshold
        state_changed = False
        if avg_red > THRESHOLD and not led_on:
            led_on = True
            state_changed = True
            write_sysfs(brightness_path, "1")
        elif avg_red < THRESHOLD and led_on:
            led_on = False
            state_changed = True
            write_sysfs(brightness_path, "0")

        outline_color = (0, 255, 0) if led_on else (0, 0, 255)
        cv2.rectangle(frame, (x0, y0), (x1, y1), outline_color, 2)
        cv2.putText(
            frame,
            f"Red: {avg_red:.1f} | {'ON' if led_on else 'OFF'}",
            (10, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            outline_color,
            2,
        )

        cv2.imshow("Raspberry Pi Camera AOI", frame)

        if state_changed or (frame_count % PRINT_EVERY_N_FRAMES == 0):
            print(f"Avg Red: {avg_red:.2f} | LED: {'ON' if led_on else 'OFF'}")

        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
finally:
    write_sysfs(brightness_path, "0")
    write_sysfs(trigger_path, "mmc0")
    cap.release()
    cv2.destroyAllWindows()
