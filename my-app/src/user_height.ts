import { getSupabaseClient } from "./workout_api";

const HEIGHT_CACHE_KEY = "final-rep.user-height-cm.v1";

function validHeight(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value > 0 && value <= 300;
}

export async function loadUserHeightCm(): Promise<number | null> {
  const { data, error } = await getSupabaseClient().auth.getUser();
  if (error) throw error;
  const profileHeight = data.user.user_metadata?.height_cm;
  if (validHeight(profileHeight)) {
    localStorage.setItem(HEIGHT_CACHE_KEY, String(profileHeight));
    return profileHeight;
  }
  const cached = Number(localStorage.getItem(HEIGHT_CACHE_KEY));
  if (validHeight(cached)) {
    const { error: updateError } = await getSupabaseClient().auth.updateUser({
      data: { height_cm: cached },
    });
    if (updateError) throw updateError;
    return cached;
  }
  return null;
}

export async function saveUserHeightCm(heightCm: number): Promise<void> {
  if (!validHeight(heightCm)) throw new Error("Enter a height between 1 and 300 cm.");
  const { error } = await getSupabaseClient().auth.updateUser({
    data: { height_cm: heightCm },
  });
  if (error) throw error;
  localStorage.setItem(HEIGHT_CACHE_KEY, String(heightCm));
}
