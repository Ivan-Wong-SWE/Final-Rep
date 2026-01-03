import cv2
import mediapipe as mp
import time
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

connection_dictionary = frozenset([
        # Head connections
        (0, 2),
        (0, 5),
        (2, 7),
        (5, 8),

        # Torso connections 
        (11, 12),
        (11, 23),
        (23, 24),
        (12, 24),

        # Arm connections
        (11, 13),
        (13, 15),
        (15, 21),
        (15, 19),
        (15, 17),
        (17, 19),
        (12, 14),
        (14, 16),
        (16, 22),
        (16, 18),
        (18, 20),

        # Leg connections
        (23, 25),
        (25, 27),
        (27, 29),
        (29, 31),
        (27, 31),
        (24, 26),
        (26, 28),
        (28, 30),
        (30, 32),
        (28, 32)
    ])

class PoseTracker:
    def __init__(self):
        # mp.tasks.BaseOptions API reference https://ai.google.dev/edge/api/mediapipe/python/mp/tasks/BaseOptions
        base_options = mp.tasks.BaseOptions(
            model_asset_path='pose_landmarker_lite.task',
            model_asset_buffer=None,
            delegate=mp.tasks.BaseOptions.Delegate.GPU
        )

        # mp.tasks.vision.PoseLandmarkerOptions API reference https://ai.google.dev/edge/api/mediapipe/python/mp/tasks/vision/PoseLandmarkerOptions
        options = mp.tasks.vision.PoseLandmarkerOptions(
            base_options=base_options,
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_poses=1,
            min_pose_detection_confidence= 0.5,
            min_pose_presence_confidence= 0.5,
            min_tracking_confidence= 0.5,
            output_segmentation_masks=False,
            result_callback=None
        )

        self.detector = vision.PoseLandmarker.create_from_options(options)

    def process_frame(self, frame):
         # Calculate timestamp in ms
        timestamp = int(time.time() * 1000)

        # cv2 uses BGR whilst mediapipe uses RGB (BGR -> RGB)
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
        
        # Process from https://ai.google.dev/edge/api/mediapipe/python/mp/tasks/vision/PoseLandmarker#detect_for_video 
        return self.detector.detect_for_video(mp_image, timestamp)
    
    def draw_landmarks(self, frame, landmarks):
        for lm in landmarks:
            h, w, _ = frame.shape

            # Places circle in each frame from the pose landmarks ((int(lm.x * w) is the pixel equivalent to x coord)
            cv2.circle(frame, (int(lm.x * w), int(lm.y * h)), 5, (0, 0, 255), -1)
            
            # Connect landmark line
            for curr in connection_dictionary:
                h, w, _ = frame.shape
                lm1 = curr[0]
                lm2 = curr[1]

                element_1 = landmarks[lm1]
                element_2 = landmarks[lm2]


                # cv2.line(image, start_point, end_point, color, thickness)
                cv2.line(frame, ((int(element_1.x * w), int(element_1.y * h))), ((int(element_2.x * w), int(element_2.y * h))),(0,0,0), 3)
               
def main():
    pose_tracker = PoseTracker()
    
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    success = cap.set(cv2.CAP_PROP_FPS, 30)

    # Verify current FPS
    current_fps = cap.get(cv2.CAP_PROP_FPS)
    print(f"Current FPS={current_fps}")
    print("Tracker Active. Press 'q' to quit.")

    prev_time = 0

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        current_time = time.time()
        fps = 1 / (current_time - prev_time)
        prev_time = current_time

        result = pose_tracker.process_frame(frame)

        if result.pose_landmarks:
            for landmarks in result.pose_landmarks:
                pose_tracker.draw_landmarks(frame, landmarks)
                    
        # cv2.putText(frame, f"FPS={int(fps)}", (20, 50), 
        #             cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)

        flipped_frame = cv2.flip(frame, 1)

        # Display window name
        cv2.imshow('Tracker', flipped_frame)

        # Check if 'q' is pressed to cancncel program
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()

if __name__ == "__main__":
    main()