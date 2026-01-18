import json
from datetime import datetime
import exercise_rulebook 

class JSONRepStorage:
    def __init__(self, filename="workout_data.json"):
        self.filename = filename
        self.data = self.load_data()

    def load_data(self):
        try:
            with open(self.filename, "r") as file:
                # Parses json file as python objects
                return json.load(file)
        except FileNotFoundError:
            return {"sessions": []}
        

    def save_session(self, exercise, reps):
        session = {
            "session_id": len(self.data["sessions"]) + 1,
            "date": datetime.now().isoformat(),
            "exercise": exercise.name,
            "reps": [
                {
                    "rep_count": i + 1,
                    "ROM": abs(rep.start_angle - rep.transition_angle),
                    "concentric_duration": rep.start_time - rep.transition_time,
                    "eccentric_duration": rep.transition_time - rep.end_time,
                    "pause_duration": 0.0,
                    "valid": True
                    # "valid": exercise.depth_requirement()
                }
                for i, rep in enumerate(reps)
            ]
        }
        self.data["sessions"].append(session)

        with open(self.filename, "w") as file:
            json.dump(self.data, file, indent=2)

    def get_session(self, session_id):
        # Return all 
        if session_id is None:
            return self.data["sessions"]
        
        # Return specified session
        for session in self.data["sessions"]:
            if session["session_id"] == session_id:
                return session
            
        return None

    def get_exercise_sessions(self, exercise):
        return [s for s in self.data["sessions"] if s["exercise"].lower() == exercise.lower()]            
    