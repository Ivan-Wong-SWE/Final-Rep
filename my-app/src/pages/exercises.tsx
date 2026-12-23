// import Navbar from '../components/navbar';

import Navbar from "../components/navbar";
import { ExerciseList } from "../types";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getExerciseList } from "../api_endpoint";

export function Exercises() {
  const [exerciseList, setExerciseList] = useState<ExerciseList[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const userId = 1;
    getExerciseList(userId).then((data: ExerciseList[]) => {
      setExerciseList(data);
      setLoading(false)
      console.log(data);
    }).catch(err => {
      console.log(err);
      setLoading(false)
    });

  }, []);

  if (loading) {
    return (
      <div>
        Loading Exercises...
      </div>
    )
  }

  return (
    <>
      <Navbar>
      </Navbar>
      <div>
        <h1>Exercises!!!</h1>
        <ul>
          {(exerciseList ?? []).map((exercise, index) => (
            <li key={index}>
              <Link to={`/exercise_history/${exercise.exercise_name}`} state={{ exerciseId: exercise.exercise_id }}>{exercise.exercise_name}</Link>
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}
