# Strategy Pattern ???
from enum import Enum
from dataclasses import dataclass
from abc import ABC, abstractmethod
import warnings
from typing import Tuple
from datetime import datetime

class JointMovementPhase(Enum):
    IDLE = 0
    INCREASING = 1
    DECREASING = 2
    PAUSED = 3

# Possible restructure later if I want to train a dataset like https://www.kaggle.com/datasets/mrigaankjaswal/exercise-detection-dataset
@dataclass
class JointAngles:
    shoulder: float | None = None
    elbow: float | None = None
    hip: float | None = None
    knee: float | None = None

@dataclass
class RawRepData:
    # Data for each repetiton
    previous_angle: float | None = None
    start_time: float | None = None
    start_angle: JointAngles | None = None
    transition_start_time: float | None = None
    transition_end_time: float | None = None
    transition_angle: JointAngles | None = None
    end_time: float | None = None
    end_angle: JointAngles | None = None

@dataclass
class RepData:
    # Data for each repetiton
    weight: float
    ROM: float
    concentric_duration: float
    eccentric_duration: float
    pause_duration: float
    valid: bool

class ExerciseStrategy(ABC):
    name: str
    min_rom_deg: float
    concentric_start: bool
    min_movement_threshold_deg: 3.0
    min_head_vertical_delta: 5.0 # Calisthenics movements only
    # Bellow should have a getter and setter to 
    start_end_joint_angles: JointAngles
    transition_joint_angles: JointAngles
    head_start_position: float | None
    start_movement: JointMovementPhase
    end_movement: JointMovementPhase

    # abstractmethod is only required when there is no default implementation (interface)
    @abstractmethod
    def get_primary_joint_and_head_pos(self, head_landmark, joint_angles: JointAngles) -> Tuple[JointAngles, float] | None:
        pass

    @abstractmethod
    def validate_start_end_position(self, joint_angles: JointAngles) -> bool:
        pass

    # Override later when checking for a valid rep (squat and dip)
    # Raw data, e,g, knee joint must be bellow hip joint
    def depth_requirement(self, world_landmarks) -> bool:
        return False

    # @abstractmethod
    # def get_head_start_position(self) -> float:
    #     pass

    def set_head_start_position(self, value) -> None:
        self.get_head_start_position = value

    # def muscle_action(self, joint_angles: JointAngles, head_vertical_delta: float): 

class SquatStrategy(ExerciseStrategy):
    name = "Squat"
    min_rom_deg = 80.0
    concentric_start =  False
    min_movement_threshold_deg = 5.0
    min_head_vertical_delta = 0.1 # Calisthenics movements only (compare to start position)
    # Bellow should have a getter and setter to 
    start_end_joint_angles = JointAngles(knee=180.0)
    transition_joint_angles = JointAngles(knee=90.0)
    head_start_position = None
    start_movement = JointMovementPhase.DECREASING
    end_movement = JointMovementPhase.INCREASING

    def get_primary_joint_and_head_pos(self, head_landmark, joint_angles: JointAngles) -> Tuple[JointAngles, float] | None:
        if joint_angles.knee is None:
            warnings.warn("Knee angle is missing")

        return joint_angles.knee, head_landmark.y
    
    def validate_start_end_position(self, joint_angles: JointAngles):
        if joint_angles.knee is None:
            return False

        if abs(joint_angles.knee - self.start_end_joint_angles.knee) <= self.min_movement_threshold_deg:
            return True
        
        return False

    def depth_requirement(self, world_landmarks) -> bool:
        if self.head_start_position is None:
            return False
        
        head_requirement = abs(world_landmarks[0].y - self.head_start_position) > self.min_head_vertical_delta

        left_hip_below = False
        right_hip_below = False
    
        # Left side check (landmarks 23=left hip, 25=left knee)
        if (world_landmarks[23] is not None and 
            world_landmarks[25] is not None):
            left_hip_below = world_landmarks[23].y < world_landmarks[25].y
        
        # Right side check (landmarks 24=right hip, 26=right knee)
        if (world_landmarks[24] is not None and 
            world_landmarks[26] is not None):
            right_hip_below = world_landmarks[24].y < world_landmarks[26].y
            
        hip_below_knees = left_hip_below or right_hip_below
        
        return head_requirement and hip_below_knees
    
class DipStrategy(ExerciseStrategy):
    name = "Dip"
    min_rom_deg = 80.0
    concentric_start: False
    min_movement_threshold_deg = 5
    min_head_vertical_delta = 0.1 # Calisthenics movements only (compare to start position)
    # Bellow should have a getter and setter to 
    start_end_joint_angles = JointAngles(elbow=180.0)
    transition_joint_angles = JointAngles(elbow=90.0)
    head_start_position = None
    start_movement = JointMovementPhase.DECREASING
    end_movement = JointMovementPhase.INCREASING

    def get_primary_joint_and_head_pos(self, head_landmark, joint_angles: JointAngles) -> Tuple[JointAngles, float] | None:
        if joint_angles.elbow is None:
            warnings.warn("Elbow angle is missing")

        return joint_angles.elbow, head_landmark.y
    
    def validate_start_end_position(self, joint_angles: JointAngles):
        if joint_angles.elbow is None:
            return False

        if abs(joint_angles.elbow - self.start_end_joint_angles.elbow) <= self.min_movement_threshold_deg:
            return True
        
        return False

    def depth_requirement(self, world_landmarks) -> bool:
        if self.head_start_position is None:
            return False
        
        head_requirement = abs(world_landmarks[0].y - self.head_start_position) > self.min_head_vertical_delta

        left_shoulder_below = False
        right_shoulder_below = False
    
        # Left side check 
        if (world_landmarks[14] is not None and 
            world_landmarks[12] is not None):
            left_shoulder_below = world_landmarks[12].y < world_landmarks[14].y
        
        # Right side check
        if (world_landmarks[13] is not None and 
            world_landmarks[11] is not None):
            right_shoulder_below = world_landmarks[11].y < world_landmarks[13].y
            
        shoulder_below_elbow = left_shoulder_below or right_shoulder_below
        
        return head_requirement and shoulder_below_elbow
    
class PullupStrategy(ExerciseStrategy):
    name = "Pull Up"
    min_rom_deg = 80.0
    concentric_start: False
    min_movement_threshold_deg = 5
    min_head_vertical_delta = 0.1 # Calisthenics movements only (compare to start position)
    start_end_joint_angles = JointAngles(elbow=180.0)
    transition_joint_angles = JointAngles(elbow=90.0)
    head_start_position = None
    start_movement = JointMovementPhase.DECREASING
    end_movement = JointMovementPhase.INCREASING

    def get_primary_joint_and_head_pos(self, head_landmark, joint_angles: JointAngles) -> Tuple[JointAngles, float] | None:
        if joint_angles.elbow is None:
            warnings.warn("Elbow angle is missing")

        return joint_angles.elbow, head_landmark.y
    
    def validate_start_end_position(self, joint_angles: JointAngles):
        if joint_angles.elbow is None:
            return False

        if abs(joint_angles.elbow - self.start_end_joint_angles.elbow) <= self.min_movement_threshold_deg:
            return True
        
        return False

    def depth_requirement(self, world_landmarks) -> bool:
        if self.head_start_position is None:
            return False
        
        head_requirement = abs(world_landmarks[0].y - self.head_start_position) > self.min_head_vertical_delta

        head_above_bar = False
    
        # Left side check 
        if (world_landmarks[0] is not None and 
            world_landmarks[15] is not None):
            head_above_bar = world_landmarks[15].y < world_landmarks[0].y
        
        # Right side check
        if (world_landmarks[0] is not None and 
            world_landmarks[16] is not None):
            head_above_bar = world_landmarks[16].y < world_landmarks[0].y
        
        return head_requirement and head_above_bar

class rep_tracker:
    def __init__(self, exercise_strategy: ExerciseStrategy):
        self.exercise_strategy = exercise_strategy
        self.reps: list[RawRepData] = []
        self.rep_attempt = 0
        self.phase = JointMovementPhase.IDLE
    
    # Happens when a rep is returned to starting angle, regardless of valid/invalid rep
    def reset(self):
        self.phase = JointMovementPhase.IDLE

    def check_rep_attempt(self):
        if len(self.reps) == self.rep_attempt:
            self.reps.append(RawRepData())
            print(f"added a new rep {self.rep_attempt}")

    # Temporarily only squat
    # Add head delta check
    def update(self, landmarks, current_joint_angles: JointAngles):
        self.check_rep_attempt()
        current_rep = self.reps[self.rep_attempt]
        exercise = self.exercise_strategy
        
        primary_angle, head_position = exercise.get_primary_joint_and_head_pos(landmarks[0], current_joint_angles)
        time = datetime.now()
        validate_start_end_position = exercise.validate_start_end_position(current_joint_angles)

        # Calculate delta for each required joints
        # Start exercise phase
        if current_rep.start_angle is None and validate_start_end_position:
            current_rep.start_angle = primary_angle
            current_rep.start_time = time
            self.phase = exercise.start_movement
            exercise.head_start_position = head_position
            print(f"[START] Rep #{self.rep_attempt} - Angle: {primary_angle:.2f}")

        depth_requirement = (current_rep.start_angle is not None and   
                            exercise.depth_requirement(landmarks))

        # Transition exercsie phase, continously updated to find the deepest angle
        if (current_rep.start_angle is not None and 
            # current_rep.transition_angle is None and 
            current_rep.transition_end_time is None and
            (current_rep.start_angle - primary_angle) > exercise.min_rom_deg and 
            depth_requirement and
            not self.check_movement_reversal(primary_angle, current_rep, exercise.start_movement)):

            if current_rep.transition_start_time is None:
                current_rep.transition_start_time = time
                current_rep.transition_angle = primary_angle
            
            if current_rep.transition_angle is not None and current_rep.transition_angle < primary_angle:
                current_rep.transition_angle = primary_angle

            self.phase = JointMovementPhase.PAUSED
            # print(f"[TRANSITION] Rep #{self.rep_attempt} - Angle: {primary_angle:.2f}")
            print(f"Check movemnt reversal - {self.check_movement_reversal(primary_angle, current_rep, exercise.start_movement)}")


        # End transition exercise phase (pause)
        if (current_rep.transition_angle is not None and 
            current_rep.transition_end_time is None and
            self.check_movement_reversal(primary_angle, current_rep, exercise.start_movement)):
            # current_rep.transition_angle = current_rep.previous_angle
            current_rep.transition_end_time = time
            self.phase = exercise.end_movement
            print(f"[TRANSITION] Rep #{self.rep_attempt} - Angle: {current_rep.transition_end_time:.2f}")
            print(f"[PAUSE] Rep #{self.rep_attempt} - Angle: {primary_angle:.2f}")

        if (current_rep.transition_angle is not None and 
            current_rep.end_angle is None and
            validate_start_end_position):
            current_rep.end_angle = primary_angle
            current_rep.end_time = time
            self.phase = exercise.end_movement
            print(f"[END] Rep #{self.rep_attempt} - Angle: {primary_angle:.2f} - COMPLETE!")
            self.rep_attempt += 1  # Move to next rep
            exercise.head_start_position = None

        # Update after blocks of code implement check_movement_reversal
        current_rep.previous_angle = primary_angle
    
    # Alter SquatStrategy (and others) to include enums so I can set them individually
    def check_movement_reversal(self, primary_angle, current_rep: RawRepData, joint_movement_phase: JointMovementPhase):
        # Squat and dip angles must be decreasing when descending
        if current_rep.previous_angle == None:
            return False

        if ((joint_movement_phase == JointMovementPhase.INCREASING and primary_angle < current_rep.previous_angle) or
            (joint_movement_phase == JointMovementPhase.DECREASING and primary_angle > current_rep.previous_angle)):
            return True
        
        return False