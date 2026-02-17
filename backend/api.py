import os
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from supabase import create_client, Client
from dotenv import load_dotenv
from dataclasses import dataclass
from queries import repetitions, exercises, sessions, SupabaseQueries

load_dotenv()

app = FastAPI()

app.middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

url = os.getenv("SUPABASE_URL")
key  = os.getenv("SUPABASE_KEY")
supabase: Client = create_client(url, key)

queries = SupabaseQueries()

# Api function to get all session history
@app.get("/api/sessions/{user_id}")
async def get_session_history(user_id: int):
    try: 
        df = queries.get_session_history(user_id)
        return df.to_dicts()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Api function to get all exercise history
@app.get("/api/sessions/{user_id}/exercise/{exercise_id}")
async def get_exercise_history(user_id: int):
    try: 
        df = queries.get_exercise_history(user_id)
        return df.to_dicts()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/sessions/{user_id}")
async def save_session(user_id: int, session: sessions):
    try:
        # Convert Pydantic models → your dataclasses
        session_data = sessions(
            date=session.date,
            exercise=[
                exercises(
                    exercise_name=ex.exercise_name,
                    reps=[
                        repetitions(
                            rep_count=r.rep_count,
                            ROM=r.ROM,
                            concentric_duration=r.concentric_duration,
                            eccentric_duration=r.eccentric_duration,
                            pause_duration=r.pause_duration,
                            valid=r.valid
                        ) for r in ex.reps
                    ]
                ) for ex in session.exercise
            ]
        )
        queries.save_session(user_id, session_data)
        return {"message": "Session saved successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


