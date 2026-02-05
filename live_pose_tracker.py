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

def display_angle(frame, label, value, y_position):
    if value is not None:
        text = f"{label} {value:.2f}"
        colour = (255, 0, 0)
    else:
        text = f"{label} None"
        colour = (0, 0, 255)
    
    cv2.putText(frame, f"{text}", (20, y_position), cv2.FONT_HERSHEY_SIMPLEX, 1, colour, 2)



class DisplayData:
    def __init__(self, information_hz):
        self.information_hz = information_hz
        self.values = deque(maxlen=information_hz)

    def update(self, value):
        if value is None:
            return None
        
        self.values.append(value)

        return sum(self.values) / len(self.values)

class PoseTracker:
    def __init__(self):
        # mp.tasks.BaseOptions API reference https://ai.google.dev/edge/api/mediapipe/python/mp/tasks/BaseOptions
        base_options = mp.tasks.BaseOptions(
            model_asset_path='pose_landmarker_full.task',
            model_asset_buffer=None,
            delegate=mp.tasks.BaseOptions.Delegate.GPU
        )

        # mp.tasks.vision.PoseLandmarkerOptions API reference https://ai.google.dev/edge/api/mediapipe/python/mp/tasks/vision/PoseLandmarkerOptions
        options = mp.tasks.vision.PoseLandmarkerOptions(
            base_options=base_options,
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_poses=1,
            min_pose_detection_confidence= 0.7,
            min_pose_presence_confidence= 0.7,
            min_tracking_confidence= 0.7,
            output_segmentation_masks=False,
            result_callback=None
        )

        self.detector = vision.PoseLandmarker.create_from_options(options)
        self.min_visibility = 0.3
        self.min_presence = 0.3
        self.frame_count = 0

    def process_frame(self, frame, fps):
        # Calculate timestamp in ms
        # timestamp = int(time.time() * 1000)
        timestamp = int((self.frame_count / fps) * 1000)
        self.frame_count += 1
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

    def is_landmark_visible(self, landmark):
        return (hasattr(landmark, 'visibility') and landmark.visibility >= self.min_visibility
                and hasattr(landmark, 'presence') and landmark.presence >= self.min_presence)

    def calculate_angle(self, a, b, c):
        if not (self.is_landmark_visible(a) and self.is_landmark_visible(b) and self.is_landmark_visible(c)):
            return None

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

    cap = cv2.VideoCapture("dip.mp4")
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 2)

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
    rep_tracker = exercise_rulebook.rep_tracker(squat)

    dip = exercise_rulebook.DipStrategy()
    rep_tracker_2 = exercise_rulebook.rep_tracker(dip)

    video_fps = cap.get(cv2.CAP_PROP_FPS)

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        current_time = time.time()
        fps = current_fps.update(1 / (current_time - prev_time))
        # fps = 1 / (current_time - prev_time)
        prev_time = current_time

        # Process flipped frame
        # frame = cv2.flip(frame, 1)
        result = pose_tracker.process_frame(frame, video_fps)

        y_offset = 50

        if result.pose_landmarks:
            for landmarks in result.pose_landmarks:
                pose_tracker.draw_landmarks(frame, landmarks)
            
            # One and only person
            landmarks = result.pose_landmarks[0]
            world_landmarks = result.pose_world_landmarks[0]

            left_elbow = pose_tracker.calculate_angle(world_landmarks[12], world_landmarks[14], world_landmarks[16])
            right_elbow = pose_tracker.calculate_angle(world_landmarks[11], world_landmarks[13], world_landmarks[15])
            left_knee = pose_tracker.calculate_angle(world_landmarks[24], world_landmarks[26], world_landmarks[28])
            right_knee = pose_tracker.calculate_angle(world_landmarks[23], world_landmarks[25], world_landmarks[27])

            # Squat
            if left_knee is not None and right_knee is not None:    
                knee = (left_knee + right_knee) / 2
                current_joint_angles =  exercise_rulebook.JointAngles(knee=knee)
                rep_tracker.update(world_landmarks, current_joint_angles)
            elif left_knee is None and right_knee is not None:    
                knee = right_knee
                current_joint_angles =  exercise_rulebook.JointAngles(knee=knee)
                rep_tracker.update(world_landmarks, current_joint_angles)
            elif left_knee is not None and right_knee is None:    
                knee = left_knee
                current_joint_angles =  exercise_rulebook.JointAngles(knee=knee)
                rep_tracker.update(world_landmarks, current_joint_angles)

            # Dip
            if left_elbow is not None and right_elbow is not None:    
                elbow = (left_elbow + right_elbow) / 2
                current_joint_angles =  exercise_rulebook.JointAngles(elbow=elbow)
                rep_tracker_2.update(world_landmarks, current_joint_angles)
            elif left_elbow is None and right_elbow is not None:    
                elbow = right_elbow
                current_joint_angles =  exercise_rulebook.JointAngles(elbow=elbow)
                rep_tracker_2.update(world_landmarks, current_joint_angles)
            elif left_elbow is not None and right_elbow is None:    
                elbow = left_elbow
                current_joint_angles =  exercise_rulebook.JointAngles(elbow=elbow)
                rep_tracker_2.update(world_landmarks, current_joint_angles)
            # Can comment these out later, only for visual display
            update_left_elbow = display_angles["left elbow"].update(left_elbow)
            update_right_elbow = display_angles["right elbow"].update(right_elbow)
            update_left_knee = display_angles["left knee"].update(left_knee)
            update_right_knee = display_angles["right knee"].update(right_knee)
            
            display_angle(frame, "Left Elbow Angle", update_left_elbow, y_offset)
            display_angle(frame, "Right Elbow Angle", update_right_elbow, y_offset * 2)
            display_angle(frame, "Left Knee Angle", update_left_knee, y_offset * 3)
            display_angle(frame, "Right Knee Angle", update_right_knee, y_offset * 4)
            cv2.putText(frame, f"Squat Reps: {rep_tracker.rep_attempt}", (20, y_offset * 5), 
            cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
            cv2.putText(frame, f"Dip Reps: {rep_tracker_2.rep_attempt}", (20, y_offset * 6), 
            cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
            
        cv2.putText(frame, f"FPS={int(fps)}", (1100, y_offset), 
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)

        display_frame = cv2.resize(frame, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_LINEAR)

        # Display window name
        cv2.imshow('Live Pose Tracker', display_frame)

        # Check if 'q' is pressed to cancncel program
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()

    print("\n=== FINAL RESULTS SQUAT ===")
    print(f"Total reps completed: {rep_tracker.rep_attempt}")
    for i, rep in enumerate(rep_tracker.reps):
        print(f"Rep {i}: {rep}")

    print("\n=== FINAL RESULTS DIPS ===")
    print(f"Total reps completed: {rep_tracker_2.rep_attempt}")
    for i, rep in enumerate(rep_tracker_2.reps):
        print(f"Rep {i}: {rep}")

if __name__ == "__main__":
    main()