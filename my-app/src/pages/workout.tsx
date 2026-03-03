// import { useState } from "react";
import Navbar from "../components/navbar";
// import Modal from "../components/modal";

export function Workout() {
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
      </div>
    </>
  );
}
