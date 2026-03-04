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
    eccentric_duration: float
    pause_duration: float
    valid: bool

@dataclass
class exercises:
    exercise_name: str
    reps: list[repetitions]

@dataclass
class sessions:
    date: float
    exercise: list[exercises]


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

    
    def get_exercise_id(self, exercise_name: str) -> int | None:
        response = supabase.table("exercise_definitions").select("exercise_id").eq("exercise_name", exercise_name).execute()

        if response.data is not None:
            return response.data[0]["exercise_id"]
        
        return None

    def save_session(self, user_id, session: sessions):
        try:
            session_response = supabase.table("sessions").insert({
                "date": session.date,
                "user_id": user_id
            }).execute()

            session_id = session_response.data[0]["session_id"]

            for exercise in session.exercise:
                exercise_id = self.get_exercise_id(exercise.exercise_name)

                session_exercise_response = supabase.table("session_exercises").insert({
                    "session_id": session_id,
                    "exercise_id": exercise_id
                }).execute()

                reps = [
                    {
                        "rep_count": rep.rep_count,
                        "rom": rep.ROM,
                        "concentric_duration": rep.concentric_duration,
                        "eccentric_duration": rep.eccentric_duration,
                        "pause_duration": rep.pause_duration,
                        "valid": rep.valid,
                        "session_exercise_id": session_exercise_response.data[0]["session_exercise_id"]
                    }
                    for rep in exercise.reps
                ]
                
                supabase.table("repetitions").insert(reps).execute()

        except Exception as e:
            print("Failed to save session")
            print(e)
        # sample_rep = repetitions(
        #     rep_count = 1,
        #     ROM = 85.0,                  
        #     concentric_duration = 1.2,   
        #     eccentric_duration = 2.3,     
        #     pause_duration = 0.0,
        #     valid = True
        # )

        # sample_exercise = exercises(
        #     exercise_name="squat",
        #     reps=[sample_rep]
        # )

        # sample_session = sessions(
        #     session_id=1,
        #     date=1706600000.0,  # example Unix timestamp
        #     exercise=[sample_exercise]
        # )
        # try:
        #     data = sample_session

        #     response = supabase.table("posts").insert(data).execute

        #     print(f"Successfully inserted a new row: {response}")
        # except Exception as e:
        #     print("Failed ot save session")
        #     print(e)

    def get_exercise_history(self, user_id, exercise_name):
        response = supabase.rpc("get_user_exercise_history", {
            "sql_user_id": user_id,
            "sql_exercise_name": exercise_name
        }).execute()

        if response.data:
            df = pl.DataFrame(response.data, strict=False)
            return df.with_columns([
                pl.col("rom").cast(pl.Float64),
                pl.col("concentric_duration").cast(pl.Float64),
                pl.col("eccentric_duration").cast(pl.Float64),
            ])
    
        # if response.data:
        #     return pl.DataFrame(response.data)
        return pl.DataFrame()
            
    def get_session_history(self, user_id):
        response = supabase.rpc("get_user_session_history", {
            "sql_user_id": user_id
        }).execute()
        
        return response.data if response.data else []
        # if response.data:
        #     return pl.DataFrame(response.data)
        # return pl.DataFrame()

    def get_exercise_list(self, user_id):
        response = supabase.rpc("get_exercise_list", {
            "sql_user_id": user_id
        }).execute()

        return response.data if response.data else []
    
# if __name__ == "__main__":
#     queries = SupabaseQueries()
#     # df = queries.get_exercise_history(1, "Dip")
#     # print(df)
#     df = queries.get_exercise_list(2)
#     print(df)