import { useEffect, useState } from "react";
import Navbar from "../components/navbar";
import { loadWorkoutHistory, WorkoutSession } from "../workout_api";

export function History() {
  const [sessions, setSessions] = useState<WorkoutSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    loadWorkoutHistory()
      .then(setSessions)
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load history.");
      })
      .finally(() => setLoading(false));
  }, []);

  return (
    <>
      <Navbar />
      <main style={{ margin: "2rem auto", maxWidth: 760, padding: "0 1rem" }}>
        <h1>Workout history</h1>
        {loading ? (
          <p>Loading history…</p>
        ) : error ? (
          <p role="alert">{error}</p>
        ) : sessions.length === 0 ? (
          <p>No workouts recorded yet.</p>
        ) : (
          <ol>
            {sessions.map((session) => (
              <li key={session.id}>
                <article>
                  <h2>
                    {new Date(session.started_at).toLocaleString()} — {" "}
                    {session.template_id ? "Premade template workout" : "Custom workout"}
                  </h2>
                  <p>{session.finished_at ? "Completed" : "In progress"}</p>
                  {session.sets.length === 0 ? (
                    <p>No sets recorded.</p>
                  ) : (
                    <ul>
                      {session.sets.map((set) => (
                        <li key={set.id}>
                          {set.exercise_name}: {set.reps} reps, weight {set.weight}, RPE{" "}
                          {set.rpe}
                        </li>
                      ))}
                    </ul>
                  )}
                </article>
              </li>
            ))}
          </ol>
        )}
      </main>
    </>
  );
}
