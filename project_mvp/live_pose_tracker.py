import cv2
import mediapipe as mp
import time
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
from collections import deque
import math
import exercise_rulebook 
import supabase_queries as supabase_queries
from supabase_queries import repetitions, exercises, sessions
from datetime import datetime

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

def run_app():
    pose_tracker = PoseTracker()
    
    mode = input("Select Mode 'Live' for Live or Video File Path: ").strip()
    exercise_choice = input("Select exercise 'S' for Squat or 'D' for Dip or 'P' for Pull Up: ").strip().lower()
    map = { 's': exercise_rulebook.SquatStrategy(), 'd': exercise_rulebook.DipStrategy(), 'p': exercise_rulebook.PullupStrategy() }
    
    exercise = map.get(exercise_choice) 

    if exercise is None: 
        print("Invalid exercise. Defaulting to Squat.")
        return

    if mode == 'Live':
        source = 0 
    else:
        source = mode

    if source == 0:
        cap = cv2.VideoCapture(0)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_FPS, 30)
        video_fps = 30
    else:
        cap = cv2.VideoCapture(source)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 2)
        video_fps = cap.get(cv2.CAP_PROP_FPS)

    rep_tracker = exercise_rulebook.rep_tracker(exercise)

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

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        # Process flipped frame for live
        if source == 0:
            frame = cv2.flip(frame, 1)

        current_time = time.time()
        fps = current_fps.update(1 / (current_time - prev_time))
        prev_time = current_time
        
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


            angles_to_average = []

            if exercise.name == 'Squat':
                angles_to_average = [a for a in [left_knee, right_knee] if a is not None]
            elif exercise.name == 'Dip' or exercise.name == 'Pull Up':
                angles_to_average = [a for a in [left_elbow, right_elbow] if a is not None]

            if angles_to_average:
                avg_angle = sum(angles_to_average) / len(angles_to_average)
                
                # Create the JointAngles object dynamically based on exercise
                if exercise.name == 'Squat':
                    current_joint_angles = exercise_rulebook.JointAngles(knee=avg_angle)
                elif exercise.name == 'Dip' or exercise.name == 'Pull Up':
                    current_joint_angles = exercise_rulebook.JointAngles(elbow=avg_angle)
                    
                rep_tracker.update(world_landmarks, current_joint_angles)

            update_left_elbow = display_angles["left elbow"].update(left_elbow)
            update_right_elbow = display_angles["right elbow"].update(right_elbow)
            update_left_knee = display_angles["left knee"].update(left_knee)
            update_right_knee = display_angles["right knee"].update(right_knee)
            
            display_angle(frame, "Left Elbow Angle", update_left_elbow, y_offset)
            display_angle(frame, "Right Elbow Angle", update_right_elbow, y_offset * 2)
            display_angle(frame, "Left Knee Angle", update_left_knee, y_offset * 3)
            display_angle(frame, "Right Knee Angle", update_right_knee, y_offset * 4)
            cv2.putText(frame, f"{exercise.name} Reps: {rep_tracker.rep_attempt}", (20, y_offset * 5), 
            cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
            
        cv2.putText(frame, f"FPS={int(fps)}", (1100, y_offset), 
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)
        
        if source != 0:
            display_frame = cv2.resize(frame, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_LINEAR)
        else:
            display_frame = frame
            
        # Display window name
        cv2.imshow('Pose Tracker', display_frame)

        # Check if 'q' is pressed to cancncel program
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()

    print("\n=== FINAL RESULTS SQUAT ===")
    print(f"Total reps completed: {rep_tracker.rep_attempt}")
    for i, rep in enumerate(rep_tracker.reps):
        print(f"Rep {i}: {rep}")

    return rep_tracker

def add_to_supabase(exercise_set: exercise_rulebook.rep_tracker):
    response = input("Add to supabase? Enter 'Y' for yes or 'N' for no ").strip()
    
    if response == 'y':
        reps = []

        for i, raw_rep in enumerate(exercise_set.reps):
            if raw_rep.end_time is not None:
                eccentric_duration = (raw_rep.transition_end_time - raw_rep.start_time).total_seconds()
                
                if raw_rep.transition_start_time and raw_rep.transition_end_time:
                    pause_duration = (raw_rep.transition_end_time - raw_rep.transition_start_time).total_seconds()
                else:
                    pause_duration = 0.0
                
                concentric_duration = (raw_rep.end_time - raw_rep.transition_end_time).total_seconds()
                
                ROM = abs(raw_rep.start_angle - raw_rep.transition_angle)

                rep = repetitions(
                    rep_count = i,
                    ROM = ROM,
                    concentric_duration = concentric_duration,
                    eccentric_duration = eccentric_duration,
                    pause_duration = pause_duration,
                    valid = True
                )

                reps.append(rep)
            
        exercise = exercises(
            exercise_name = exercise_set.exercise_strategy.name,
            reps = reps
        )

        session = sessions(
            date = datetime.now().isoformat(),
            exercise = [exercise]
        )

        db = supabase_queries.SupabaseQueries()
        user_id = 1
        db.save_session(1, session)

        print("Adding to supabase")
    else:
        print("Set not added to supabase")

if __name__ == "__main__":
    exercise_set = run_app()
    add_to_supabase(exercise_set)