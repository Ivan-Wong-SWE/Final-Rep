import React from 'react';
import './App.css';
// import { AuthUI } from './pages/login';
import AuthUI from './pages/login';
import { Dashboard } from './pages/dashboard';
import { DashboardRedirect } from './pages/dashboard_redirect';
import { History } from './pages/history'
import { Exercises } from './pages/exercises'
import { Workout } from './pages/workout';
import { ExerciseHistory } from './pages/exercise_history';
import { BrowserRouter, Routes, Route } from 'react-router-dom';

function App() {
  return (
      <BrowserRouter>
        <Routes>
          {/* <Route path="login" element={<AuthUI />}/> */}
          <Route path="dashboard" element={<Dashboard />} />
          <Route path="history" element={<History />} />
          <Route path="exercises" element={<Exercises />} />
          <Route path="workout" element={<Workout />} />
          <Route path="exercise_history/:exerciseName" element={<ExerciseHistory />} />

          <Route path="/" element={<DashboardRedirect />} />
          <Route path="" element={<DashboardRedirect />} />
        </Routes>
      </BrowserRouter>
  );
}

export default App;
