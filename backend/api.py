import os
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from supabase import create_client, Client
from dotenv import load_dotenv
from dataclasses import dataclass
from queries import repetitions, exercises, sessions, SupabaseQueries
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from pose_tracker import run_app


# Initialize Limiter
limiter = Limiter(key_func=lambda request: request.client.host)
load_dotenv()

app = FastAPI()

# Register the error handler
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:8000",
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
@limiter.limit("60/minute")
@app.get("/api/sessions/{user_id}")
async def get_session_history(request: Request, user_id: int):
    try: 
        # df = queries.get_session_history(user_id)
        return queries.get_session_history(user_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Api function to get all exercise history
@app.get("/api/sessions/{user_id}/exercise/{exercise_name}")
@limiter.limit("60/minute")
async def get_exercise_history(request: Request, user_id: int, exercise_name: str):
    try: 
        df = queries.get_exercise_history(user_id, exercise_name)
        return df.to_dicts()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Api function to save session
@app.post("/api/sessions/{user_id}")
@limiter.limit("60/minute")
async def save_session(request: Request, user_id: int, session: sessions):
    try:
        queries.save_session(user_id, session)
        return {"message": "Session saved successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Api function to get all exercise list
@app.get("/api/exercises/{user_id}")
@limiter.limit("60/minute")
async def get_exercise_list(request: Request, user_id: int):
    try: 
        return queries.get_exercise_list(user_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Api function to call pose_tracker
# @app.post("/api/start-exercise-tracker")
# @limiter.limit("30/minute")
# async def start_exercise_tracker(mode: str, exercise_name: str):
#     result = run_app(mode, exercise)
#     return {"reps": result.rep_attempt}
