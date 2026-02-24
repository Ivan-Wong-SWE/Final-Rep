import { Repetitions, Exercises, Sessions } from "../my-app/src/types"
const BASE_URL = "http://localhost:8000";

export async function getSessionHistory(userId: number): Promise<Sessions[]> {
  const res = await fetch(`/api/sessions/${userId}`)
  if (!res.ok) {
    throw new Error(`Failed to get sessions: ${res.status}`)
  }

  return res.json();
}

export async function getExerciseHistory(userId: number, exerciseId: number): Promise<Exercises[]> {
  const res = await fetch(`/api/sessions/${userId}/exercise/${exerciseId}`)
  if (!res.ok) {
    throw new Error(`Failed to get exercise history: ${res.status}`)
  }

  return res.json();
}

export async function saveSession(userId: number, session: Sessions): Promise<void> {
  const res = await fetch(`/api/sessions/${userId}`)
  if (!res.ok) {
    throw new Error(`Failed to save sessions: ${res.status}`)
  }

  
}