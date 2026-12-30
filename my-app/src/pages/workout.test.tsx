import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { Workout } from "./workout";
import * as workoutApi from "../workout_api";

jest.mock("../workout_api", () => ({
  addWorkoutSet: jest.fn(),
  finishWorkout: jest.fn(),
  loadWorkoutOptions: jest.fn(),
  startWorkout: jest.fn(),
}));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const exercise = {
  id: "5f000003-0000-4000-8000-000000000003",
  name: "Dip",
  load_model: "calisthenics" as const,
  is_system: true,
};
const session = {
  id: "1aa2a6b5-0243-4536-b929-d10c2254d064",
  template_id: null,
  started_at: "2026-01-01T00:00:00Z",
  finished_at: null,
  sets: [],
};

const loadOptions = workoutApi.loadWorkoutOptions as jest.Mock;
const start = workoutApi.startWorkout as jest.Mock;
const addSet = workoutApi.addWorkoutSet as jest.Mock;

beforeEach(() => {
  localStorage.clear();
  loadOptions.mockResolvedValue({ exercises: [exercise], templates: [] });
  start.mockResolvedValue(session);
  addSet.mockResolvedValue({
    id: "0672daab-a59a-409a-a114-79572ca48994",
    exercise_id: exercise.id,
    exercise_name: exercise.name,
    position: 1,
    reps: 8,
    weight: "20.00",
    rpe: "8.0",
  });
});

test("logs a set and starts its exercise rest timer", async () => {
  render(
    <MemoryRouter>
      <Workout />
    </MemoryRouter>,
  );
  fireEvent.click(await screen.findByRole("button", { name: "Start workout" }));

  fireEvent.click(await screen.findByRole("button", { name: "Log set" }));

  expect(await screen.findByRole("heading", { name: "Rest: 1:30" })).toBeInTheDocument();
  expect(addSet).toHaveBeenCalledWith(session.id, {
    exercise_id: exercise.id,
    reps: 8,
    weight: 0,
    rpe: 8,
  });
});

test("stores per-exercise rest changes in 30-second steps", async () => {
  render(
    <MemoryRouter>
      <Workout />
    </MemoryRouter>,
  );

  fireEvent.click(await screen.findByRole("button", { name: "Start workout" }));
  expect(await screen.findByRole("region", { name: "Rest timer settings" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "+30 sec" }));

  await waitFor(() => {
    expect(localStorage.getItem("final-rep.exercise-rest-seconds.v1")).toContain(
      '"' + exercise.id + '":120',
    );
  });
});
