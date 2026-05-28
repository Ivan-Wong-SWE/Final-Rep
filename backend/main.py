"""
pip install fastapi uvicorn opencv-python
Run: uvicorn main:app --reload --host 0.0.0.0 --port 8000

pose_tracker.py stays completely untouched.
This file imports from it and wraps run_app() into an MJPEG stream.
"""

import cv2
import time
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from threading import Lock

# ── Import your existing code as-is ──────────────────────────────────────────
import pose_tracker as pt
import exercise_rulebook

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Shared state ──────────────────────────────────────────────────────────────
# Stores the rep_tracker returned by run_app() once the session ends.
_results_store: dict[str, exercise_rulebook.rep_tracker] = {}
_results_lock = Lock()


# ── Core generator — mirrors run_app() but yields MJPEG frames ───────────────
def mjpeg_generator(mode: str, exercise_choice: str, session_id: str):
    """
    Runs the pose tracker exactly as run_app() does, but instead of
    cv2.imshow it yields MJPEG boundary frames.  When the loop ends
    (video finishes or client disconnects) the rep_tracker is saved
    into _results_store under session_id.
    """
    tracker = pt.PoseTracker()

    exercise_map = {
        "squat":   exercise_rulebook.SquatStrategy(),
        "dip":     exercise_rulebook.DipStrategy(),
        "pull up": exercise_rulebook.PullupStrategy(),
    }
    exercise = exercise_map.get(exercise_choice.strip().lower())
    if exercise is None:
        return  # nothing to yield — caller will get an empty response

    source = 0 if mode.strip().lower() == "live" else mode.strip()

    cap = cv2.VideoCapture(source)
    if source == 0:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_FPS, 30)
        video_fps = 30
    else:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 2)
        video_fps = cap.get(cv2.CAP_PROP_FPS) or 30

    rep_trk   = exercise_rulebook.rep_tracker(exercise)
    prev_time = time.time()
    refresh_rate = 10

    display_angles = {
        "left elbow":  pt.DisplayData(refresh_rate),
        "right elbow": pt.DisplayData(refresh_rate),
        "left knee":   pt.DisplayData(refresh_rate),
        "right knee":  pt.DisplayData(refresh_rate),
    }
    current_fps = pt.DisplayData(refresh_rate)
    y = 50  # y-offset step

    try:
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break  # video ended or cam failed

            if source == 0:
                frame = cv2.flip(frame, 1)

            current_time = time.time()
            fps = current_fps.update(1 / max(current_time - prev_time, 1e-6))
            prev_time = current_time

            result = tracker.process_frame(frame, video_fps)

            if result.pose_landmarks:
                for lm_set in result.pose_landmarks:
                    tracker.draw_landmarks(frame, lm_set)

                landmarks       = result.pose_landmarks[0]
                world_landmarks = result.pose_world_landmarks[0]

                left_elbow  = tracker.calculate_angle(world_landmarks[12], world_landmarks[14], world_landmarks[16])
                right_elbow = tracker.calculate_angle(world_landmarks[11], world_landmarks[13], world_landmarks[15])
                left_knee   = tracker.calculate_angle(world_landmarks[24], world_landmarks[26], world_landmarks[28])
                right_knee  = tracker.calculate_angle(world_landmarks[23], world_landmarks[25], world_landmarks[27])

                angles_to_avg = []
                if exercise.name == "Squat":
                    angles_to_avg = [a for a in [left_knee, right_knee] if a is not None]
                elif exercise.name in ("Dip", "Pull Up"):
                    angles_to_avg = [a for a in [left_elbow, right_elbow] if a is not None]

                if angles_to_avg:
                    avg = sum(angles_to_avg) / len(angles_to_avg)
                    if exercise.name == "Squat":
                        ja = exercise_rulebook.JointAngles(knee=avg)
                    else:
                        ja = exercise_rulebook.JointAngles(elbow=avg)
                    rep_trk.update(world_landmarks, ja)

                # ── Overlay text (same as original) ──────────────────────────
                pt.display_angle(frame, "Left Elbow",  display_angles["left elbow"].update(left_elbow),   y)
                pt.display_angle(frame, "Right Elbow", display_angles["right elbow"].update(right_elbow), y * 2)
                pt.display_angle(frame, "Left Knee",   display_angles["left knee"].update(left_knee),     y * 3)
                pt.display_angle(frame, "Right Knee",  display_angles["right knee"].update(right_knee),   y * 4)
                cv2.putText(frame, f"{exercise.name} Reps: {rep_trk.rep_attempt}",
                            (20, y * 5), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)

            cv2.putText(frame, f"FPS={int(fps or 0)}",
                        (1100, y), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 0, 0), 2)

            # Downscale video files (same as original)
            if source != 0:
                frame = cv2.resize(frame, None, fx=0.5, fy=0.5,
                                   interpolation=cv2.INTER_LINEAR)

            # ── Encode → yield MJPEG boundary ────────────────────────────────
            _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n"
                + buf.tobytes()
                + b"\r\n"
            )

    finally:
        cap.release()
        # Save results so /results/{session_id} can return them
        with _results_lock:
            _results_store[session_id] = rep_trk


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/stream/{exercise}")
def stream(
    exercise: str,
    mode: str = "live",          # "live" or an absolute video path
    session_id: str = "default", # unique key to retrieve results later
):
    """
    MJPEG stream.
    exercise: squat | dip | pull up
    mode:     live  | /abs/path/to/video.mp4

    Usage in browser:
        <img src="http://localhost:8000/stream/squat?mode=live&session_id=abc">
    """
    return StreamingResponse(
        mjpeg_generator(mode, exercise, session_id),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@app.get("/results/{session_id}")
def get_results(session_id: str):
    """
    Returns rep summary once the stream has ended.
    Poll this after the <img> src goes dead, or on a timer.
    """
    with _results_lock:
        trk = _results_store.get(session_id)

    if trk is None:
        raise HTTPException(404, "No results yet — session still running or not found.")

    reps_out = []
    for i, rep in enumerate(trk.reps):
        if rep.end_time is not None:
            reps_out.append({
                "rep":                i,
                "start_angle":        rep.start_angle,
                "transition_angle":   rep.transition_angle,
                "ROM":                abs(rep.start_angle - rep.transition_angle),
                "eccentric_duration": (rep.transition_end_time - rep.start_time).total_seconds(),
                "concentric_duration":(rep.end_time - rep.transition_end_time).total_seconds(),
                "pause_duration":     (
                    (rep.transition_end_time - rep.transition_start_time).total_seconds()
                    if rep.transition_start_time and rep.transition_end_time else 0.0
                ),
            })

    return {
        "session_id":  session_id,
        "exercise":    trk.exercise_strategy.name,
        "total_reps":  trk.rep_attempt,
        "reps":        reps_out,
    }


@app.delete("/results/{session_id}")
def clear_results(session_id: str):
    """Optional: clear a session from memory."""
    with _results_lock:
        _results_store.pop(session_id, None)
    return {"cleared": session_id}


@app.get("/health")
def health():
    return {"status": "ok"}