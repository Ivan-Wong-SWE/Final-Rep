import { Repetitions, Exercises, Sessions, ExerciseList, RepData } from "./types"
const BASE_URL = "http://127.0.0.1:8000";

export async function getSessionHistory(userId: number): Promise<Sessions[]> {
  const res = await fetch(`${BASE_URL}/api/sessions/${userId}`)
  if (!res.ok) {
    throw new Error(`Failed to get sessions: ${res.status}`)
  }

  return res.json();
}

export async function getExerciseHistory(userId: number, exercise_name: string): Promise<RepData[]> {
  const res = await fetch(`${BASE_URL}/api/sessions/${userId}/exercise/${exercise_name}`)
  if (!res.ok) {
    throw new Error(`Failed to get exercise history: ${res.status}`)
  }

  return res.json();
}

export async function saveSession(userId: number, session: Sessions): Promise<void> {
  const res = await fetch(`${BASE_URL}/api/sessions/${userId}`)
  if (!res.ok) {
    throw new Error(`Failed to save sessions: ${res.status}`)
  }
}

export async function getExerciseList(userId: number): Promise<ExerciseList[]> {
  const res = await fetch(`${BASE_URL}/api/exercises/${userId}`)
  if (!res.ok) {
    throw new Error(`Failed to get exercise list: ${res.status}`)
  }

  return res.json();
}

export async function startExerciseTracker(mode: string, exercise_name: string): Promise<any[]> {
  const res = await fetch(`${BASE_URL}/api/start-exercise-tracker`)
  if (!res.ok) {
    throw new Error(`Failed to start exercise tracker`)
  }

  return res.json();
}