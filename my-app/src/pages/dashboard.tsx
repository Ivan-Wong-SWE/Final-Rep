import { useState } from "react";
import { useNavigate } from 'react-router-dom';
import Navbar from "../components/navbar";
import Modal from "../components/modal";

export function Dashboard() {
  const navigate = useNavigate();
  
  const containerStyle = {
    padding: '40px',
    backgroundColor: '#f0f0f0',
    minHeight: '100vh',
    fontFamily: 'sans-serif'
  };

  const [showPoseTracker, setShowPoseTracker] = useState(false);
  
  function StartWorkout() {
    navigate("/workout")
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
            </Modal>
          </div>
    </>
  );
}
