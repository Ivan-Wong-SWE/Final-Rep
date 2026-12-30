import { FormEvent, useEffect, useMemo, useState } from "react";
import Navbar from "../components/navbar";
import {
  addWorkoutSet,
  ExerciseOption,
  finishWorkout,
  loadWorkoutOptions,
  startWorkout,
  TemplateOption,
  WorkoutSession,
} from "../workout_api";

const REST_STORAGE_KEY = "final-rep.exercise-rest-seconds.v1";
const DEFAULT_REST_SECONDS = 90;

function readRestPreferences(): Record<string, number> {
  try {
    const value = localStorage.getItem(REST_STORAGE_KEY);
    if (!value) return {};
    const parsed = JSON.parse(value) as Record<string, unknown>;
    return Object.fromEntries(
      Object.entries(parsed).filter(
        ([, seconds]) =>
          typeof seconds === "number" &&
          Number.isInteger(seconds) &&
          seconds >= 0 &&
          seconds <= 3600,
      ),
    ) as Record<string, number>;
  } catch {
    return {};
  }
}

function formatTime(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const remainder = String(seconds % 60).padStart(2, "0");
  return `${minutes}:${remainder}`;
}

export function Workout() {
  const [exercises, setExercises] = useState<ExerciseOption[]>([]);
  const [templates, setTemplates] = useState<TemplateOption[]>([]);
  const [selectedTemplate, setSelectedTemplate] = useState("");
  const [selectedExercise, setSelectedExercise] = useState("");
  const [workout, setWorkout] = useState<WorkoutSession | null>(null);
  const [restPreferences, setRestPreferences] =
    useState<Record<string, number>>(readRestPreferences);
  const [timer, setTimer] = useState<{ exerciseId: string; remaining: number } | null>(
    null,
  );
  const [reps, setReps] = useState("8");
  const [weight, setWeight] = useState("0");
  const [rpe, setRpe] = useState("8");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    loadWorkoutOptions()
      .then(({ exercises: exerciseRows, templates: templateRows }) => {
        setExercises(exerciseRows);
        setTemplates(templateRows);
        setSelectedExercise(exerciseRows[0]?.id ?? "");
      })
      .catch((reason: unknown) => {
        setError(reason instanceof Error ? reason.message : "Could not load exercises.");
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    localStorage.setItem(REST_STORAGE_KEY, JSON.stringify(restPreferences));
  }, [restPreferences]);

  useEffect(() => {
    if (!timer || timer.remaining <= 0) return;
    const interval = window.setInterval(() => {
      setTimer((current) => {
        if (!current || current.remaining <= 1) return null;
        return { ...current, remaining: current.remaining - 1 };
      });
    }, 1000);
    return () => window.clearInterval(interval);
  }, [timer]);

  const selectedTemplateRow = useMemo(
    () => templates.find((template) => template.id === selectedTemplate),
    [selectedTemplate, templates],
  );
  const selectedExerciseRow = exercises.find(
    (exercise) => exercise.id === selectedExercise,
  );
  const restSeconds = selectedExercise
    ? (restPreferences[selectedExercise] ?? DEFAULT_REST_SECONDS)
    : DEFAULT_REST_SECONDS;

  async function beginWorkout() {
    setSaving(true);
    setError("");
    try {
      const created = await startWorkout(selectedTemplate || null);
      setWorkout(created);
      const firstTemplateExercise = selectedTemplateRow?.exercises[0];
      if (firstTemplateExercise) setSelectedExercise(firstTemplateExercise.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start workout.");
    } finally {
      setSaving(false);
    }
  }

  async function submitSet(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!workout || !selectedExercise) return;
    setSaving(true);
    setError("");
    try {
      const createdSet = await addWorkoutSet(workout.id, {
        exercise_id: selectedExercise,
        reps: Number(reps),
        weight: Number(weight),
        rpe: Number(rpe),
      });
      setWorkout({ ...workout, sets: [...workout.sets, createdSet] });
      if (restSeconds > 0) setTimer({ exerciseId: selectedExercise, remaining: restSeconds });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save set.");
    } finally {
      setSaving(false);
    }
  }

  function changeRest(delta: number) {
    if (!selectedExercise) return;
    const next = Math.max(0, restSeconds + delta);
    setRestPreferences((current) => ({ ...current, [selectedExercise]: next }));
    if (timer?.exerciseId === selectedExercise) {
      const remaining = Math.max(0, timer.remaining + delta);
      if (remaining === 0) setTimer(null);
      else setTimer({ ...timer, remaining });
    }
  }

  async function completeWorkout() {
    if (!workout) return;
    setSaving(true);
    setError("");
    try {
      setWorkout(await finishWorkout(workout.id));
      setTimer(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not finish workout.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <Navbar />
      <main style={{ margin: "2rem auto", maxWidth: 760, padding: "0 1rem" }}>
        <h1>Workout</h1>
        {error && <p role="alert">{error}</p>}
        {loading ? (
          <p>Loading exercises…</p>
        ) : !workout ? (
          <section aria-label="Start workout">
            <label htmlFor="workout-template">Start from a template</label>
            <select
              id="workout-template"
              value={selectedTemplate}
              onChange={(event) => setSelectedTemplate(event.target.value)}
            >
              <option value="">Custom workout: choose exercises as you go</option>
              {templates.map((template) => (
                <option key={template.id} value={template.id}>
                  {template.name}
                </option>
              ))}
            </select>
            <button type="button" disabled={saving} onClick={beginWorkout}>
              Start workout
            </button>
          </section>
        ) : (
          <>
            <p>
              {workout.finished_at
                ? "Workout complete"
                : selectedTemplateRow?.name ?? "Custom workout"}
            </p>
            {!workout.finished_at && (
              <>
                <form onSubmit={submitSet}>
                  <label htmlFor="exercise">Exercise</label>
                  <select
                    id="exercise"
                    value={selectedExercise}
                    onChange={(event) => setSelectedExercise(event.target.value)}
                    required
                  >
                    {exercises.map((exercise) => (
                      <option key={exercise.id} value={exercise.id}>
                        {exercise.name}
                      </option>
                    ))}
                  </select>
                  <label htmlFor="reps">Reps</label>
                  <input
                    id="reps"
                    type="number"
                    min="1"
                    value={reps}
                    onChange={(event) => setReps(event.target.value)}
                    required
                  />
                  <label htmlFor="weight">Weight</label>
                  <input
                    id="weight"
                    type="number"
                    min="0"
                    step="0.01"
                    value={weight}
                    onChange={(event) => setWeight(event.target.value)}
                    required
                  />
                  <label htmlFor="rpe">RPE</label>
                  <input
                    id="rpe"
                    type="number"
                    min="1"
                    max="10"
                    step="0.5"
                    value={rpe}
                    onChange={(event) => setRpe(event.target.value)}
                    required
                  />
                  <button type="submit" disabled={saving}>
                    Log set
                  </button>
                </form>

                {selectedExerciseRow && (
                  <section aria-label="Rest timer settings">
                    <h2>Rest after {selectedExerciseRow.name}</h2>
                    <p>{restSeconds === 0 ? "Timer off" : `${restSeconds} seconds`}</p>
                    <button type="button" onClick={() => changeRest(-30)}>
                      −30 sec
                    </button>
                    <button type="button" onClick={() => changeRest(30)}>
                      +30 sec
                    </button>
                  </section>
                )}

                {timer && (
                  <section aria-live="polite" aria-label="Rest timer">
                    <h2>Rest: {formatTime(timer.remaining)}</h2>
                    <button type="button" onClick={() => setTimer(null)}>
                      Skip rest
                    </button>
                  </section>
                )}
                <button type="button" disabled={saving} onClick={completeWorkout}>
                  Finish workout
                </button>
              </>
            )}
            <h2>Logged sets</h2>
            {workout.sets.length === 0 ? (
              <p>No sets yet.</p>
            ) : (
              <ol>
                {workout.sets.map((set) => (
                  <li key={set.id}>
                    {set.exercise_name}: {set.reps} reps, weight {set.weight}, RPE {set.rpe}
                  </li>
                ))}
              </ol>
            )}
          </>
        )}
      </main>
    </>
  );
}
