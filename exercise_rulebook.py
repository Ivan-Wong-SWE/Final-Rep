# Strategy Pattern ???
from enum import Enum

class MovementPhase(Enum):
    IDLE = 0
    ECCENTRIC = 1
    CONCENTRIC = 2
    TRANSITION = 3
    VALID = 4
    INVALID = 5

# This literally does nothing right now, just a place holder 
def check_angle(joint_angles, required_angle):
    for angles in required_angle:
        if joint_angles:
            True
    False

class movement_direction:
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

    # Replace head tolerance with starting position (all data)
    def update_movement(self, joint_angles, vertical_head_delta, calisthenics = True, head_tolerance = 5):
        if calisthenics:
            print("Tracking head movement for movement initiation")

        # Update from Idle to concentric or eccentric
        if calisthenics and self.phase == MovementPhase.IDLE and vertical_head_delta > head_tolerance and check_angle(joint_angles, self.start_angle):
            self.phase = MovementPhase.CONCENTRIC
        elif calisthenics and self.phase == MovementPhase.IDLE and vertical_head_delta < -head_tolerance  and check_angle(joint_angles, self.start_angle):
            self.phase = MovementPhase.ECCENTRIC
        
        # Update from concentric or eccentric to middle or invalid if partial ROM
        if self.phase == MovementPhase.CONCENTRIC and check_angle(joint_angles, self.transition_angle):
            self.phase = MovementPhase.TRANSITION
        # Implement invalid rep 

        # Update from transition to concentric or eccentric
        if calisthenics and self.phase == MovementPhase.TRANSITION and vertical_head_delta > head_tolerance and check_angle(joint_angles, self.finish_angle):
            self.phase = MovementPhase.ECCENTRIC
        elif calisthenics and self.phase == MovementPhase.TRANSITION and vertical_head_delta < -head_tolerance  and check_angle(joint_angles, self.finish_angle):
            self.phase = MovementPhase.CONCENTRIC
