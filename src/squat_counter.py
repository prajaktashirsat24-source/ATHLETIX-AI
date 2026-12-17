
import cv2
import mediapipe as mp
import numpy as np
import math

mp_pose = mp.solutions.pose
mp_drawing = mp.solutions.drawing_utils


def calculate_angle(a, b, c):
    """Calculate angle ABC using three body landmarks."""
    a = np.array(a)
    b = np.array(b)
    c = np.array(c)

    radians = math.atan2(c[1] - b[1], c[0] - b[0]) - \
              math.atan2(a[1] - b[1], a[0] - b[0])

    angle = abs(radians * 180.0 / math.pi)

    if angle > 180:
        angle = 360 - angle

    return angle


cap = cv2.VideoCapture(0)

if not cap.isOpened():
    print("Error: Webcam not found!")
    raise SystemExit

counter = 0
stage = "UP"
feedback = "Move into camera view"

print("ATHLETIX AI - Squat Counter started!")
print("Keep your full body visible and face sideways to the camera.")
print("Press Q to quit.")

with mp_pose.Pose(
    model_complexity=1,
    min_detection_confidence=0.5,
    min_tracking_confidence=0.5
) as pose:

    while cap.isOpened():
        success, frame = cap.read()

        if not success:
            print("Unable to read webcam.")
            break

        frame = cv2.flip(frame, 1)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = pose.process(rgb)

        if results.pose_landmarks:
            landmarks = results.pose_landmarks.landmark

            # Use the right hip, knee and ankle
            hip = landmarks[mp_pose.PoseLandmark.RIGHT_HIP.value]
            knee = landmarks[mp_pose.PoseLandmark.RIGHT_KNEE.value]
            ankle = landmarks[mp_pose.PoseLandmark.RIGHT_ANKLE.value]

            # Use only reasonably visible landmarks
            if min(hip.visibility, knee.visibility, ankle.visibility) > 0.5:
                angle = calculate_angle(
                    [hip.x, hip.y],
                    [knee.x, knee.y],
                    [ankle.x, ankle.y]
                )

                # Basic movement feedback based on knee angle
                if angle > 160:
                    feedback = "Standing position detected"
                elif angle < 100:
                    feedback = "Squat position detected"
                else:
                    feedback = "Movement detected - keep controlled"

                # Basic squat state detection
                if angle > 160:
                    stage = "UP"

                if angle < 100 and stage == "UP":
                    stage = "DOWN"
                    counter += 1

                cv2.putText(
                    frame, f"Knee Angle: {int(angle)}",
                    (20, 80), cv2.FONT_HERSHEY_SIMPLEX,
                    0.8, (255, 255, 0), 2
                )

            mp_drawing.draw_landmarks(
                frame,
                results.pose_landmarks,
                mp_pose.POSE_CONNECTIONS
            )

        # Display counter and movement stage
        cv2.rectangle(frame, (10, 10), (300, 60), (30, 30, 30), -1)
        cv2.putText(
            frame, f"Squats: {counter}  |  {stage}",
            (20, 45), cv2.FONT_HERSHEY_SIMPLEX,
            0.8, (0, 255, 0), 2
        )

        cv2.imshow("ATHLETIX AI - Squat Counter", frame)

        cv2.putText(
            frame,
            "Feedback: " + feedback,
            (20, 115),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (0, 255, 255),
            2
        )

        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

cap.release()
cv2.destroyAllWindows()

print(f"Workout complete! Squats counted: {counter}")