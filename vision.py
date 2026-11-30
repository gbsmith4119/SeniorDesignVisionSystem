import os
import cv2
import numpy as np

# Area of Interest (x, y, width, height)
x, y, w, h = 350, 200, 100, 100
THRESHOLD = 175.0

# Locate onboard ACT LED sysfs path (fallback to led0 if ACT is absent)
led_base = "/sys/class/leds/ACT" if os.path.exists("/sys/class/leds/ACT") else "/sys/class/leds/led0"
trigger_path = os.path.join(led_base, "trigger")
brightness_path = os.path.join(led_base, "brightness")
has_sysfs_led = os.path.exists(brightness_path)


def set_led(on: bool):
    if not has_sysfs_led:
        return
    try:
        with open(brightness_path, "w") as f:
            f.write("1" if on else "0")
    except PermissionError:
        pass


def set_manual_trigger(manual: bool):
    if not has_sysfs_led or not os.path.exists(trigger_path):
        return
    try:
        with open(trigger_path, "w") as f:
            f.write("none" if manual else "mmc0")
    except PermissionError:
        pass


# Open Raspberry Pi camera (V4L2 / libcamera pipeline or USB webcam at index 0)
cap = cv2.VideoCapture(0)
if not cap.isOpened():
    print("Cannot open camera")
    exit()

# Default state: LED OFF, outline RED (BGR)
led_on = False
set_manual_trigger(True)
set_led(False)

try:
    while True:
        ret, frame = cap.read()
        if not ret:
            print("Can't receive frame")
            break

        # Clamp AOI to frame bounds to avoid out-of-range slices
        fh, fw = frame.shape[:2]
        x0 = max(0, min(x, fw - 1))
        y0 = max(0, min(y, fh - 1))
        x1 = max(x0 + 1, min(x0 + w, fw))
        y1 = max(y0 + 1, min(y0 + h, fh))

        # Extract AOI and compute average red channel intensity (0-255; BGR index 2 is Red)
        aoi = frame[y0:y1, x0:x1]
        avg_red = float(np.mean(aoi[:, :, 2]))

        # Latch state based on threshold: ON/GREEN above threshold, OFF/RED below
        if avg_red > THRESHOLD and not led_on:
            led_on = True
            set_led(True)
        elif avg_red < THRESHOLD and led_on:
            led_on = False
            set_led(False)

        # Outline color: Green if LED/state is active, Red by default
        outline_color = (0, 255, 0) if led_on else (0, 0, 255)
        display_frame = frame.copy()
        cv2.rectangle(display_frame, (x0, y0), (x1, y1), outline_color, 2)

        status_text = f"Avg Red: {avg_red:.1f} | State: {'ON' if led_on else 'OFF'}"
        cv2.putText(
            display_frame,
            status_text,
            (10, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            outline_color,
            2,
        )

        cv2.imshow("Raspberry Pi Camera AOI", display_frame)
        print(f"Average Red Value in AOI: {avg_red:.2f} | LED: {'ON' if led_on else 'OFF'}")

        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
finally:
    set_led(False)
    set_manual_trigger(False)
    cap.release()
    cv2.destroyAllWindows()
