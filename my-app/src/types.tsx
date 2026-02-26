import React from 'react';

export type StateSetter<T> = React.Dispatch<React.SetStateAction<T>>;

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
  session_id: number;
  date: number;
  exercise: Exercises[];
}

export interface FlatSessions {
  session_id: number;
  date: number;
  exercise_name: string;
  rep_count: number;
  ROM: number;
  concentric_duration: number;
  eccentric_duration: number;
  pause_duration: number;
  valid: boolean;
}
