import cv2
import numpy as np

# Area of Intrest 1
x1, y1, w1, h1 = 350, 200, 100, 100

# Area of Intrest 2
x2, y2, w2, h2 = 100, 100, 100, 100

# Camera Code:
"""
cap = cv2.VideoCapture(0)  # 0 = default webcam

if not cap.isOpened():
    print("Cannot open camera")
    exit()

while True:
    ret, frame = cap.read()
    if not ret:
        print("Can't receive frame")
        break

    cv2.imshow("Camera Test", frame)

    # Press 'q' to quit
    if cv2.waitKey(1) == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
"""

# Open the image
img = cv2.imread('test.jpg')
img_rect = img.copy()

# Text settings
font = cv2.FONT_HERSHEY_SIMPLEX
font_scale = 0.8
thickness = 2
color = (255, 255, 255)          # White text
bg_color = (0, 0, 0)             # Black background
(text_width, text_height), baseline = cv2.getTextSize("Area of Intrest 2", font, font_scale, thickness)

# Draw rectangles around the areas of interest
cv2.rectangle(img_rect, (x1, y1), (x1+w1, y1+h1), (0, 255, 0), thickness)
cv2.rectangle(
    img_rect, (x1-40, y1 + h1 + 30 - text_height),      # Top-left
    (x1 - 40 + text_width, y1 + h1 + 30 + baseline),    # Bottom-right
    bg_color,
    -1                                                  # -1 = filled
)
cv2.putText(img_rect, "Area of Intrest 1", (x1-40, y1+h1+30),
            font, font_scale, color, thickness)

cv2.rectangle(img_rect, (x2, y2), (x2+w2, y2+h2), (255, 0, 0), thickness)
cv2.rectangle(
    img_rect, (x2-40, y2 + h2 + 30 - text_height),      # Top-left
    (x2 - 40 + text_width, y2 + h2 + 30 + baseline),    # Bottom-right
    bg_color,
    -1                                                  # -1 = filled
)
cv2.putText(img_rect, "Area of Intrest 2", (x2-40, y2+h2+30),
            font, font_scale, color, thickness)

# Show the image
cv2.imshow('Test', img_rect)
cv2.waitKey(0)                                  # Press any key to close
cv2.destroyAllWindows()

# Convert original image to HSV color space
hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

# Define the range for red color
lower_red1 = np.array([0, 100, 80])
lower_red2 = np.array([10, 255, 255])
upper_red1 = np.array([160, 100, 80])
upper_red2 = np.array([180, 255, 255])

# Create masks for red
mask1 = cv2.inRange(hsv, lower_red1, lower_red2)
mask2 = cv2.inRange(hsv, upper_red1, upper_red2)
mask = cv2.bitwise_or(mask1, mask2)

# Keep only red pixels
red = cv2.bitwise_and(img, img, mask=mask)

cv2.imshow("Red Filter", red)
cv2.waitKey(0)
cv2.destroyAllWindows()

# Find the average red value in the areas of interest
cropped_red1 = red[y1:y1+h1, x1:x1+w1]
average1 = cv2.mean(cropped_red1)
print(f"Average Red Value in AOI1: {average1[2]:.2f}")

cropped_red2 = red[y2:y2+h2, x2:x2+w2]
average2 = cv2.mean(cropped_red2)
print(f"Average Red Value in AOI2: {average2[2]:.2f}")