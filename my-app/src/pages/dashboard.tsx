// import Navbar from '../components/navbar';

import Navbar from "../components/navbar";

export function Dashboard() {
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
            <header>
              <h1 style={{ fontSize: '32px', color: '#333' }}>Dashboard</h1>
              <p>Welcome to your fitness tracker.</p>
            </header>
            
            <main style={{ marginTop: '20px' }}>
              <div style={{ padding: '20px', background: 'white', borderRadius: '8px' }}>
                <h2>Rep Counter Status</h2>
                <p>MediaPipe Tracker: Ready</p>
              </div>
            </main>
          </div>
    </>
  );
}
