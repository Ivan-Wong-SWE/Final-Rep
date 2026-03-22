import Navbar from "../components/navbar";
import Modal from "../components/modal";
import { useState } from "react";

export function Workout() {
  const [showExerciseList, setShowExerciseList] = useState(false);
  
  const containerStyle = {
    padding: '40px',
    backgroundColor: '#f0f0f0',
    minHeight: '100vh',
    fontFamily: 'sans-serif'
  };

  return (
    <>
      <Navbar>
      </Navbar>
      <div style={containerStyle}>
        <h1>Workout!!!</h1>
        <button onClick={() => setShowExerciseList(true)}>Add Exercise</button>
        <Modal visible={showExerciseList} setVisible={setShowExerciseList}>
          <p>Hi put list of all exercises here</p>
        </Modal>
      </div>
    </>
  );
}
