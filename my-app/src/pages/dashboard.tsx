import { useEffect, useRef, useState } from "react";
import { useNavigate } from 'react-router-dom';
import Navbar from "../components/navbar";
import Modal from "../components/modal";
import { loadUserHeightCm, saveUserHeightCm } from "../user_height";

export function Dashboard() {
  const navigate = useNavigate();
  const [showPoseTracker, setShowPoseTracker] = useState(false);
  const [mode, setMode] = useState('Live');
  const [exercise, setExercise] = useState('Squat')
  const [heightCm, setHeightCm] = useState("");
  const [showHeightOnboarding, setShowHeightOnboarding] = useState(false);
  const [heightError, setHeightError] = useState("");
  const [videoUrl, setVideoUrl] = useState("");
  const uploadRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    loadUserHeightCm()
      .then((value) => {
        if (value === null) setShowHeightOnboarding(true);
        else setHeightCm(String(value));
      })
      .catch((error: unknown) => setHeightError(error instanceof Error ? error.message : "Could not load profile height."));
  }, []);

  const containerStyle = {
    padding: '40px',
    backgroundColor: '#f0f0f0',
    minHeight: '100vh',
    fontFamily: 'sans-serif'
  };

  
  function StartWorkout() {
    navigate("/workout")
  }

  async function saveHeight() {
    try {
      await saveUserHeightCm(Number(heightCm));
      setShowHeightOnboarding(false);
      setHeightError("");
    } catch (error) {
      setHeightError(error instanceof Error ? error.message : "Could not save height.");
    }
  }

  function chooseUpload(file?: File) {
    if (!file) return;
    if (videoUrl) URL.revokeObjectURL(videoUrl);
    setVideoUrl(URL.createObjectURL(file));
  }

  function downloadTrackerData() {
    const payload = { exercise, mode, user_height_cm: Number(heightCm), reps: [], note: "Pose capture is local. Rep measurements are not yet connected to analysis submission." };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `final-rep-${exercise.toLowerCase().replaceAll(" ", "-")}.json`;
    link.click();
    URL.revokeObjectURL(url);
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
            <Modal visible={showHeightOnboarding} setVisible={setShowHeightOnboarding}>
              <h2>Set up your profile</h2>
              <label htmlFor="height-cm">Height (cm)</label>
              <input id="height-cm" type="number" min="1" max="300" step="0.1" value={heightCm} onChange={(event) => setHeightCm(event.target.value)} />
              {heightError && <p role="alert">{heightError}</p>}
              <button type="button" onClick={saveHeight}>Save height</button>
            </Modal>
            <Modal visible={showPoseTracker} setVisible={setShowPoseTracker}>
              <h2>Pose tracker</h2>
              <label htmlFor="tracker-mode">Tracker mode</label>
              <select id="tracker-mode" name="Mode" onChange={(e) => setMode(e.target.value)} defaultValue={'Live'}>
                <option value="Video">Video</option>
                <option value="Live">Live</option>
              </select>
              <select name="Exercise" onChange={(e) => setExercise(e.target.value)}  defaultValue={'Pul Up'}>
                <option value="Pull Up">Pull Up</option>
                <option value="Dip">Dip</option>
                <option value="Squat">Squat</option>
              </select>
              {mode === "Video" && <>
                <input ref={uploadRef} aria-label="Upload exercise video" type="file" accept="video/*" onChange={(event) => chooseUpload(event.target.files?.[0])} />
                {videoUrl && <video controls src={videoUrl} style={{ width: "100%", maxHeight: 360 }} />}
              </>}
              {mode === "Live" && <p>Allow camera access to track a live set. Live pose detection is not connected yet.</p>}
              <p>Profile height: {heightCm || "not set"} cm</p>
              <button type="button" disabled={!heightCm} onClick={downloadTrackerData}>Save / download tracker data</button>
            </Modal>
          </div>
    </>
  );
}
