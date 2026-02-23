const BASE_URL = "http://localhost:3000";

export interface Repetitions {
  rep_count: number;
  ROM: number;
  concentric_duration: number;
  eccentric_duration: number;
  pause_duration: number;
  valid: boolean;
}

export interface Exercises {
  exercise_name: string;
  reps: Repetitions[];
}

export interface Sessions {
  date: number;
  exercise: Exercises[];
}

export async function get_session_history(userId: number): Promise<Sessions[]> {
  const res = await fetch(`/api/sessions/${userId}`)
  if (!res.ok) {
    throw new Error(`Failed to get sessions: ${res.status}`)
  }

  return res.json();
}

export async function get_exercise_history(userId: number, exerciseId: number): Promise<Exercises[]> {
  const res = await fetch(`/api/sessions/${userId}/exercise/${exerciseId}`)
  if (!res.ok) {
    throw new Error(`Failed to get exercise history: ${res.status}`)
  }

  return res.json();
}

export async function save_session(userId: number, session: Sessions): Promise<void> {
  const res = await fetch(`/api/sessions/${userId}`)
  if (!res.ok) {
    throw new Error(`Failed to save sessions: ${res.status}`)
  }

  return res.json();
}