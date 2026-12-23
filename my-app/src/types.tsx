import React from 'react';

export type StateSetter<T> = React.Dispatch<React.SetStateAction<T>>;

export interface Repetitions {
  rep_count: number;
  rom: number;
  concentric_duration: number;
  eccentric_duration: number;
  pause_duration: number;
  valid: boolean;
}

export interface Exercises {
  exercise_name: string;
  repetitions: Repetitions[];
}

export interface Sessions {
  session_id: number;
  date: number;
  exercises: Exercises[];
}

export interface FlatSessions {
  session_id: number;
  date: number;
  exercise_name: string;
  rep_count: number;
  rom: number;
  concentric_duration: number;
  eccentric_duration: number;
  pause_duration: number;
  valid: boolean;
}

export interface ExerciseList {
  exercise_id: number;
  exercise_name: string;
}

export interface RepData {
  workout_date: number,
  rep_count: number,
  rom: number,
  concentric_duration: number,
  eccentric_duration: number,
  is_valid: boolean
}