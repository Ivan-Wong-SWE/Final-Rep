import cv2
import mediapipe as mp
import time
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
from collections import deque
import math
import exercise_rulebook 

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
        (16, 20),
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

class DisplayData:
    def __init__(self, information_hz):
        self.information_hz = information_hz
        self.values = deque(maxlen=information_hz)

    def update(self, value):
        self.values.append(value)
        
        return sum(self.values) / len(self.values)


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

    def calculate_angle(self, a, b, c):
        # Get the vectors then find the angle of these vectors
        angle_1 = math.atan2(a.y - b.y, a.x - b.x)
        angle_2 = math.atan2(c.y - b.y, c.x - b.x)

        angle = math.degrees(angle_2 - angle_1)

        # Make the angle positive and less than 180 degrees
        angle = abs(angle)
        if angle > 180:
            angle = 360 - angle
        
        return angle


def main():
    pose_tracker = PoseTracker()
    
    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    cap.set(cv2.CAP_PROP_FPS, 30)

    # Information display refresh rate (fps and angles)
    prev_time = 0
    refresh_rate = 10

    display_angles = {
        "left elbow": DisplayData(refresh_rate),
        "right elbow": DisplayData(refresh_rate),
        "left knee": DisplayData(refresh_rate),
        "right knee": DisplayData(refresh_rate)
    }

    # Verify current FPS
    current_fps = DisplayData(refresh_rate)
    print(f"Current FPS={cap.get(cv2.CAP_PROP_FPS)}")
    print("Tracker Active. Press 'q' to quit.")

    squat = exercise_rulebook.SquatStrategy()
    squat_reps: list[exercise_rulebook.RawRepData] = []
    squat_rep_attempts = 0

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        current_time = time.time()
        fps = current_fps.update(1 / (current_time - prev_time))
        # fps = 1 / (current_time - prev_time)
        prev_time = current_time

        # Process flipped frame
        frame = cv2.flip(frame, 1)
        result = pose_tracker.process_frame(frame)

        y_offset = 50

        if len(squat_reps) == squat_rep_attempts:
            squat_reps.append(exercise_rulebook.RawRepData())

        if result.pose_landmarks:
            for landmarks in result.pose_landmarks:
                pose_tracker.draw_landmarks(frame, landmarks)
            
            # One and only person
            landmarks = result.pose_landmarks[0]
            left_elbow = pose_tracker.calculate_angle(landmarks[12], landmarks[14], landmarks[16])
            right_elbow = pose_tracker.calculate_angle(landmarks[11], landmarks[13], landmarks[15])
            left_knee = pose_tracker.calculate_angle(landmarks[24], landmarks[26], landmarks[28])
            right_knee = pose_tracker.calculate_angle(landmarks[23], landmarks[25], landmarks[27])

            knee = (left_knee + right_knee) / 2
            current_joint_angles =  exercise_rulebook.JointAngles(knee=knee)
            

            if squat_reps[squat_rep_attempts].start_angle is None and squat.validate_start_end_position(current_joint_angles):
                start_time = time.time()
                start_angle, head_position = squat.get_primary_joint_and_head_pos(landmarks[0], current_joint_angles)
                squat_reps[squat_rep_attempts].start_angle = start_angle
                squat_reps[squat_rep_attempts].start_time = start_time
                print(f"[START] Rep #{squat_rep_attempts} - Angle: {start_angle:.2f}")

            if (squat_reps[squat_rep_attempts].start_angle is not None and 
                squat_reps[squat_rep_attempts].transition_angle is None and 
                squat.depth_requirement(landmarks)):
                transition_time = time.time()
                transition_angle, head_position = squat.get_primary_joint_and_head_pos(landmarks[0], current_joint_angles)
                squat_reps[squat_rep_attempts].transition_angle = transition_angle
                squat_reps[squat_rep_attempts].transition_time = transition_time
                print(f"[TRANSITION] Rep #{squat_rep_attempts} - Angle: {transition_angle:.2f}")

            if squat_reps[squat_rep_attempts].start_angle is None and squat.validate_start_end_position(current_joint_angles):
                start_time = time.time()
                start_angle, head_position = squat.get_primary_joint_and_head_pos(landmarks[0], current_joint_angles)
                squat_reps[squat_rep_attempts].start_angle = start_angle
                squat_reps[squat_rep_attempts].start_time = start_time

            if (squat_reps[squat_rep_attempts].transition_angle is not None and 
                squat_reps[squat_rep_attempts].end_angle is None and
                squat.validate_start_end_position(current_joint_angles)):
                end_time = time.time()
                end_angle, head_position = squat.get_primary_joint_and_head_pos(landmarks[0], current_joint_angles)
                squat_reps[squat_rep_attempts].end_angle = end_angle
                squat_reps[squat_rep_attempts].end_time = end_time
                print(f"[END] Rep #{squat_rep_attempts} - Angle: {end_angle:.2f} - COMPLETE!")
                squat_rep_attempts += 1  # Move to next rep
            
            # Can comment these out later, only for visual display
            update_left_elbow = display_angles["left elbow"].update(left_elbow)
            update_right_elbow = display_angles["right elbow"].update(right_elbow)
            update_left_knee = display_angles["left knee"].update(left_knee)
            update_right_knee = display_angles["right knee"].update(right_knee)
            
            cv2.putText(frame, f"Left Elbow Angle {update_left_elbow:.2f}", (20, y_offset), 
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)
            cv2.putText(frame, f"Right Elbow Angle {update_right_elbow:.2f}", (20, y_offset * 2), 
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)
            cv2.putText(frame, f"Left Knee Angle {update_left_knee:.2f}", (20, y_offset * 3), 
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)
            cv2.putText(frame, f"Right Knee Angle {update_right_knee:.2f}", (20, y_offset * 4), 
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)

        cv2.putText(frame, f"FPS={int(fps)}", (1100, y_offset), 
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)

        # Display window name
        cv2.imshow('Live Pose Tracker', frame)

        # Check if 'q' is pressed to cancncel program
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()

    print(squat_reps)

if __name__ == "__main__":
    main()