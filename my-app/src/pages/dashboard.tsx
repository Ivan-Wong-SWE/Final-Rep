import { useState } from "react";
import { useNavigate } from 'react-router-dom';
import Navbar from "../components/navbar";
import Modal from "../components/modal";

export function Dashboard() {
  const navigate = useNavigate();
  const [showPoseTracker, setShowPoseTracker] = useState(false);
  const [mode, setMode] = useState('Live');
  const [exercise, setExercise] = useState('Squat')

  const containerStyle = {
    padding: '40px',
    backgroundColor: '#f0f0f0',
    minHeight: '100vh',
    fontFamily: 'sans-serif'
  };

  
  function StartWorkout() {
    navigate("/workout")
  }

  function StartExerciseTracker(mode: string, exercise: string) {
    alert(`You started a ${mode} pose tracker for the ${exercise}`)
  }

  return (
    <>
      <Navbar>
      </Navbar>
      <div style={containerStyle}>
            <header>
              <h1 style={{ fontSize: '32px', color: '#333' }}>Dashboard</h1>
              <p>Welcome to your fitness tracker.</p>
            </header>
            <button  onClick={() => setShowPoseTracker(true)}>Record or Upload Set</button>
            <button  onClick={() => StartWorkout() }>Start Workout</button>
            <Modal visible={showPoseTracker} setVisible={setShowPoseTracker}>
              <p>Hi link pose_tracker here for specific exercises/as an option</p>
              <br></br>
              <select name="Mode" onChange={(e) => setMode(e.target.value)} defaultValue={'Video'}>
                <option value="Video">Video</option>
                <option value="Live">Live</option>
              </select>
              <select name="Exercise" onChange={(e) => setExercise(e.target.value)}  defaultValue={'Pul Up'}>
                <option value="Pull Up">Pull Up</option>
                <option value="Dip">Dip</option>
                <option value="Squat">Squat</option>
              </select>
              <select></select>
              <br></br>
              <button  onClick={() => {
                StartExerciseTracker(mode, exercise);
                setShowPoseTracker(false)
              }}>Submit</button>
            </Modal>
          </div>
    </>
  );
}
