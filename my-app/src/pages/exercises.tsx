// import Navbar from '../components/navbar';

import Navbar from "../components/navbar";
import { ExerciseList } from "../types";
import { useEffect, useState } from "react";
import { getExerciseList } from "../api_endpoint";

export function Exercises() {
  const [exerciseList, setExerciseList] = useState<ExerciseList[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const userId = 1;
    getExerciseList(userId).then((data: ExerciseList[]) => {
      setExerciseList(data);
      console.log(data);
    }).catch(err => {
      console.log(err);
      setLoading(false)
    });

  }, []);

  if (loading) {
    return (
      <div>
        Loading Exrcises...
      </div>
    )
  }

  return (
    <>
      <Navbar>
      </Navbar>
      <div>
        <h1>Exercises!!!</h1>
      </div>
    </>
  );
}
