from supabase import create_client, Client
from dotenv import load_dotenv
import os
import polars as pl
from dataclasses import dataclass

load_dotenv()

url = os.getenv("SUPABASE_URL")
key  = os.getenv("SUPABASE_KEY")

supabase: Client = create_client(url, key)

@dataclass
class repetitions:
    rep_count: int
    ROM: float
    concentric_duration: float
    ecentric_duration: float
    pause_duration: float
    valid: bool

@dataclass
class exercises:
    exercise_name: str
    reps: list[repetitions]

@dataclass
class sessions:
    session_id: int
    date: float
    exercise: list[exercises]

# Test Code
try: 
    response = supabase.table("users").select("*").execute()
    print(f"Response data: {response.data}\n\n")
except Exception:
    print(Exception)



class SupabaseQueries:
    def __init__(self, filename="workout_data.json"):
        self.filename = filename
        # self.data = self.load_data()
        
    def load_data(self, user_id):
        try:
            # Remove .limit(10) to reutrn all
            response = supabase.table("workout_sessions").select("*").limit(10).execute()
            print(f"Loaded Data Successfully: {response.data}")
        except Exception as e:
            print("Failed to load data")
            print(e)
    
    def save_session(self, user_id, data):
        sample_rep = repetitions(
            rep_count = 1,
            ROM = 85.0,                  
            concentric_duration = 1.2,   
            ecentric_duration = 2.3,     
            pause_duration = 0.0,
            valid = True
        )

        sample_exercise = exercises(
            exercise_name="squat",
            reps=[sample_rep]
        )

        sample_session = sessions(
            session_id=1,
            date=1706600000.0,  # example Unix timestamp
            exercise=[sample_exercise]
        )
        try:
            data = sample_session

            response = supabase.table("posts").insert(data).execute

            print(f"Successfully inserted a new row: {response}")
        except Exception as e:
            print("Failed ot save session")
            print(e)

    def get_exercise_history(self, user_id, exercise_name):
        try:
            response = supabase.rpc("get_user_exercise_history", {
                "sql_user_id": user_id,
                "sql_exercise_name": exercise_name
            }).execute()

            if response.data:
                return pl.DataFrame(response.data)
            return pl.DataFrame()
            
        except Exception as e:
            print(f"Get Exercise History Execution Error: {e}")
            return None
            
    def get_session_history(self, user_id):
        try: 
            response = supabase.rpc("get_user_session_history", {
                "sql_user_id": user_id
            }).execute()

            if response.data:
                return pl.DataFrame(response.data)
            return pl.DataFrame
    
        except Exception as e:
            print(f"Get Session History Execution error: {e}")


# Usage
queries = SupabaseQueries()
df = queries.get_exercise_history(1, "Dip")
print(df)
df = queries.get_session_history(2)
print(df)