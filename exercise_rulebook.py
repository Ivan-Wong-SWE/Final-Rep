# Strategy Pattern ???
from enum import Enum
from dataclasses import dataclass
from abc import ABC, abstractmethod
import warnings
from typing import Tuple
import time

class MovementPhase(Enum):
    IDLE = 0
    MOVING = 1
    PAUSED = 2

class MuscleContractoin(Enum):
    ECCENTRIC = 0
    CONCENTRIC = 1
    ISOMETRIC = 2 # For later expansion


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
    start_time: float | None = None
    start_angle: JointAngles | None = None
    transition_time: float | None = None
    transition_angle: JointAngles | None = None
    end_time: float | None = None
    end_angle: JointAngles | None = None

@dataclass
class RepData:
    # Data for each repetiton
    ROM: int
    concentric_duration: float
    eccentric_duration: float
    pause_duration: float
    valid: bool

class ExerciseStrategy(ABC):
    name: str
    min_rom_deg: float
    concentric_start: bool
    min_movement_threshold_deg: 3
    min_head_vertical_delta: 5.0 # Calisthenics movements only
    # Bellow should have a getter and setter to 
    start_end_joint_angles: JointAngles
    transition_joint_angles: JointAngles
    get_head_start_position: float | None

    # abstractmethod is only required when there is no default implementation (interface)
    @abstractmethod
    def get_primary_joint_and_head_pos(self, head_landmark, joint_angles: JointAngles) -> Tuple[JointAngles, float] | None:
        pass

    @abstractmethod
    def validate_start_end_position(self, joint_angles: JointAngles) -> bool:
        pass

    # Override later when checking for a valid rep (squat and dip)
    # Raw data, e,g, knee joint must be bellow hip joint
    def depth_requirement(self, head_landmark, joint_angles: JointAngles) -> bool:
        False

    # @abstractmethod
    # def get_head_start_position(self) -> float:
    #     pass

    def set_head_start_position(self, value) -> None:
        self.get_head_start_position = value

    # def muscle_action(self, joint_angles: JointAngles, head_vertical_delta: float): 

class SquatStrategy(ExerciseStrategy):
    name = "Squat"
    min_rom_deg = 70.0
    concentric_start: True
    min_movement_threshold_deg = 5
    min_head_vertical_delta = 5.0 # Calisthenics movements only (compare to start position)
    # Bellow should have a getter and setter to 
    start_end_joint_angles = JointAngles(knee=180.0)
    transition_joint_angles = JointAngles(knee=90.0)
    get_head_start_position: float | None    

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

    def depth_requirement(self, landmarks) -> bool:
        # head_movement = (landmarks[0].y - self.get_head_start_position) > self.min_head_vertical_delta
        head_movement = True
        # Add a check later to confirm unilateral movements are valid (if no landmark is visible override with none)
        hip_below_knees = landmarks[23].y > landmarks[25].y or landmarks[24].y > landmarks[26].y

        if head_movement and hip_below_knees:
            return True
        
        return False
            

# This literally does nothing right now, just a place holder 
def check_angle(joint_angles, required_angle):
    for angles in required_angle:
        if joint_angles:
            True
    False

class rep_tracker:
    def __init__(self, tolerance = 3):
        self.tolerance = tolerance
        self.phase = MovementPhase.IDLE
        self.start_angle = None
        self.transition_angle = None
        # Differentitates between start of a idle (None), start of a rep, transition and finish angle
        self.prev_angle = None
        self.previous_phase = MovementPhase.IDLE
    
    # Happens when a rep is returned to starting angle, regardless of valid/invalid rep
    def reset(self):
        self.phase = MovementPhase.IDLE

    # Temporarily only squat
    # Replace head tolerance with starting position (all data)
    def update_movement(self, joint_angles, vertical_head_delta, calisthenics = True, head_tolerance = 5):
        # Calculate delta for each required joints

        if calisthenics:
            print("Tracking head movement for movement initiation")

        # Update from Idle to concentric or eccentric
        if calisthenics and self.phase == MovementPhase.IDLE and vertical_head_delta > head_tolerance and check_angle(joint_angles, self.start_angle):
            self.phase = MovementPhase.CONCENTRIC
        elif calisthenics and self.phase == MovementPhase.IDLE and vertical_head_delta < -head_tolerance  and check_angle(joint_angles, self.start_angle):
            self.phase = MovementPhase.ECCENTRIC
        
        # Update from concentric or eccentric to middle or invalid if partial ROM
        if self.phase == MovementPhase.CONCENTRIC and check_angle(joint_angles, self.transition_angle):
            # If delta increases instead of decreases make rep invalid
            self.phase = MovementPhase.TRANSITION
        elif self.phase == MovementPhase.ECCENTRIC and check_angle(joint_angles, self.transition_angle):
            # If delta decreases instead of decreases
            self.phase = MovementPhase.TRANSITION
        # Implement invalid rep 

        # Update from transition to concentric or eccentric
        if calisthenics and self.phase == MovementPhase.TRANSITION and vertical_head_delta > head_tolerance and check_angle(joint_angles, self.finish_angle):
            self.phase = MovementPhase.ECCENTRIC
        elif calisthenics and self.phase == MovementPhase.TRANSITION and vertical_head_delta < -head_tolerance  and check_angle(joint_angles, self.finish_angle):
            self.phase = MovementPhase.CONCENTRIC
