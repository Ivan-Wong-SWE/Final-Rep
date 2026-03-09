import Navbar from "../components/navbar";
import { ExerciseList } from "../types";
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

export function ExerciseHistory() {
  const { exerciseName } = useParams();
  // const [exerciseHistory, setExerciseHistory] = useState<ExerciseList[]>([]);
  const [loading, setLoading] = useState(false);

  // useEffect(() => {
  //   const userId = 1;
  //   getExerciseList(userId).then((data: ExerciseList[]) => {
  //     setExerciseList(data);
  //     setLoading(false)
  //     console.log(data);
  //   }).catch(err => {
  //     console.log(err);
  //     setLoading(false)
  //   });

  // }, []);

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
