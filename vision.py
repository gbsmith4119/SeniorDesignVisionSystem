import cv2
import numpy as np

# Area of Intrest 1
x1, y1, w1, h1 = 350, 200, 100, 100

# Area of Intrest 2
x2, y2, w2, h2 = 100, 100, 100, 100

# Get webcam
cap = cv2.VideoCapture(0)  # 0 = default webcam


if not cap.isOpened():
    print("Cannot open camera")
    exit()

while cap.isOpened():
    ret, frame = cap.read()
    if not ret:
        print("Can't receive frame")
        break

    # Convert original image to HSV color space
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    # Define the range for red color
    lower_red1 = np.array([0, 100, 80])
    lower_red2 = np.array([10, 255, 255])
    upper_red1 = np.array([160, 100, 80])
    upper_red2 = np.array([180, 255, 255])

    # Create masks for red
    mask1 = cv2.inRange(hsv, lower_red1, lower_red2)
    mask2 = cv2.inRange(hsv, upper_red1, upper_red2)
    mask = cv2.bitwise_or(mask1, mask2)

    # Keep only red pixels in AOI
    red = cv2.bitwise_and(frame, frame, mask=mask)
    AOI_red = red[y1:y1+h1, x1:x1+w1]
    cv2.imshow("Camera AOI Feed", AOI_red)

    # Find average red value
    average = cv2.mean(AOI_red)
    print(f"Average Red Value in AOI: {average1[2]:.2f}")

    # Press 'q' to quit
    if cv2.waitKey(1) == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()