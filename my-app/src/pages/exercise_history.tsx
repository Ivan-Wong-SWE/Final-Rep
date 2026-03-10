import { getExerciseHistory } from "../api_endpoint";
import Navbar from "../components/navbar";
import { Exercises } from "../types";
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

export function ExerciseHistory() {
  const { exerciseName } = useParams();
  const [exerciseHistory, setExerciseHistory] = useState<Exercises[]>([]);
  const [loading, setLoading] = useState(true);
  
  // const location = useLocation();
  // const state = location.state as { exerciseId: number } | null;
  // const exerciseId = state?.exerciseId;

  
  useEffect(() => {
    if (!exerciseName) return;

    const userId = 1;
    getExerciseHistory(userId, exerciseName).then((data: Exercises[]) => {
      setExerciseHistory(data);
      setLoading(false)
      console.log(data);
    }).catch(err => {
      console.log(err);
      setLoading(false)
    });

  }, []);
  
  if (!exerciseName) return <div>No exercise selected.</div>;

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
        <h1>{exerciseName}'s History!!!</h1>
      </div>
    </>
  );
}
