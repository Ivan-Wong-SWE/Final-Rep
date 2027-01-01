import { createClient, SupabaseClient } from "@supabase/supabase-js";

const API_BASE = process.env.REACT_APP_API_URL || "http://127.0.0.1:8000";
let supabase: SupabaseClient | null = null;

export function getSupabaseClient(): SupabaseClient {
  if (supabase) return supabase;
  const url = process.env.REACT_APP_SUPABASE_URL;
  const key = process.env.REACT_APP_SUPABASE_KEY;
  if (!url || !key) throw new Error("Authentication is not configured.");
  supabase = createClient(url, key);
  return supabase;
}

export interface ExerciseOption {
  id: string;
  name: string;
  load_model: "calisthenics" | "weights";
  is_system: boolean;
}

export interface TemplateOption {
  id: string;
  name: string;
  exercises: Array<{ id: string; name: string; position: number }>;
}

export interface WorkoutSet {
  id: string;
  exercise_id: string;
  exercise_name: string;
  position: number;
  reps: number;
  weight: string;
  rpe: string;
}

export interface WorkoutSession {
  id: string;
  template_id: string | null;
  started_at: string;
  finished_at: string | null;
  sets: WorkoutSet[];
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const { data } = await getSupabaseClient().auth.getSession();
  const accessToken = data.session?.access_token;
  if (!accessToken) {
    throw new Error("Sign in to use workout tracking.");
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
      ...init.headers,
    },
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as
      | { detail?: string }
      | null;
    throw new Error(body?.detail || `Workout request failed (${response.status}).`);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function loadWorkoutOptions(): Promise<{
  exercises: ExerciseOption[];
  templates: TemplateOption[];
}> {
  const [exercises, templates] = await Promise.all([
    request<ExerciseOption[]>("/exercises"),
    request<TemplateOption[]>("/templates"),
  ]);
  return { exercises, templates };
}

export function startWorkout(templateId: string | null): Promise<WorkoutSession> {
  return request<WorkoutSession>("/workouts", {
    method: "POST",
    body: JSON.stringify({ template_id: templateId }),
  });
}

export function addWorkoutSet(
  workoutId: string,
  set: { exercise_id: string; reps: number; weight: number; rpe: number },
): Promise<WorkoutSet> {
  return request<WorkoutSet>(`/workouts/${workoutId}/sets`, {
    method: "POST",
    body: JSON.stringify(set),
  });
}

export function finishWorkout(workoutId: string): Promise<WorkoutSession> {
  return request<WorkoutSession>(`/workouts/${workoutId}/finish`, {
    method: "POST",
  });
}

export function loadWorkoutHistory(): Promise<WorkoutSession[]> {
  return request<WorkoutSession[]>("/workouts");
}

export interface PixelPath {
  start_x_px: number;
  start_y_px: number;
  end_x_px: number;
  end_y_px: number;
  body_height_px: number;
  duration_seconds: number;
}

export interface PoseRepMeasurement {
  start_primary_angle_deg: number;
  bottom_primary_angle_deg: number;
  end_primary_angle_deg: number;
  secondary_angle_deg: number;
  confidence: number;
  joint_pixel_paths: Record<string, PixelPath>;
  hip_travel?: number;
  chin_over_bar?: boolean;
  shoulder_below_elbow?: boolean;
  hip_below_knee?: boolean;
  transition_completed?: boolean;
  excessive_swing?: boolean;
  chest_pause_detected?: boolean;
  bench_contact_maintained?: boolean;
  no_downward_motion?: boolean;
  shoulders_back_at_lockout?: boolean;
  hitching_detected?: boolean;
}

export function evaluateSetAnalysis(
  workoutId: string,
  setId: string,
  userHeightCm: number,
  reps: PoseRepMeasurement[],
): Promise<unknown> {
  return request(`/workouts/${workoutId}/sets/${setId}/analysis/evaluate`, {
    method: "POST",
    body: JSON.stringify({ user_height_cm: userHeightCm, reps }),
  });
}
