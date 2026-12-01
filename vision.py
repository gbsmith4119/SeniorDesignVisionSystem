import os
import cv2
from picamera2 import Picamera2

# Area of Interest (x, y, width, height) for 320x240
x, y, w, h = 110, 70, 60, 60

# Trigger only when Red exceeds max(Green, Blue) by more than DOMINANCE_THRESHOLD
# and Red itself is at least MIN_RED_LEVEL (avoids dark noise)
DOMINANCE_THRESHOLD = 60.0
MIN_RED_LEVEL = 100.0

FRAME_WIDTH = 320
FRAME_HEIGHT = 240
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


picam2 = Picamera2()
config = picam2.create_preview_configuration(
    main={"format": "RGB888", "size": (FRAME_WIDTH, FRAME_HEIGHT)},
    buffer_count=2,
)
picam2.configure(config)
picam2.start()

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

        # Slice each channel inside the AOI once and compute channel means
        aoi = frame[y0:y1, x0:x1]
        avg_blue = float(aoi[:, :, 0].mean())
        avg_green = float(aoi[:, :, 1].mean())
        avg_red = float(aoi[:, :, 2].mean())

        # Positive when Red is distinctly stronger than both Green and Blue
        red_score = avg_red - max(avg_green, avg_blue)
        is_red_detected = (red_score > DOMINANCE_THRESHOLD) and (avg_red >= MIN_RED_LEVEL)

        state_changed = False
        if is_red_detected and not led_on:
            led_on = True
            state_changed = True
            write_sysfs(brightness_path, "1")
        elif not is_red_detected and led_on:
            led_on = False
            state_changed = True
            write_sysfs(brightness_path, "0")

        outline_color = (0, 255, 0) if led_on else (0, 0, 255)
        cv2.rectangle(frame, (x0, y0), (x1, y1), outline_color, 2)
        cv2.putText(
            frame,
            f"R-dom: {red_score:.1f} (R:{avg_red:.0f}) | {'ON' if led_on else 'OFF'}",
            (10, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            outline_color,
            2,
        )

        cv2.imshow("Raspberry Pi Camera AOI", frame)

        if state_changed or (frame_count % PRINT_EVERY_N_FRAMES == 0):
            print(
                f"R:{avg_red:.1f} G:{avg_green:.1f} B:{avg_blue:.1f} "
                f"R-dom:{red_score:.1f} | LED: {'ON' if led_on else 'OFF'}"
            )

        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
finally:
    write_sysfs(brightness_path, "0")
    write_sysfs(trigger_path, "mmc0")
    picam2.stop()
    cv2.destroyAllWindows()
