import Navbar from "../components/navbar";
import { useState, useEffect } from "react";
import { getSessionHistory } from "../../../backend/api_endpoint";
import { Repetitions, Exercises, Sessions } from "../types";


export function History() {
  const [sessions, setSessions] = useState<Sessions[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const userId = 1;
    getSessionHistory(userId).then(data => {
      console.log("API Response:", data);
      setSessions(data);
      setLoading(false);
    }).catch(err => {
      console.log(err);
      setLoading(false);
    });
  }, []);

  if (loading) {
    return (
      <div>
        Loading History...
      </div>
    )
  }

  return (
    <>
      <Navbar>
      </Navbar>
      <div>
        <h1>HISTORY!!!</h1>
        <div className="History div">
          {sessions.map((session) => (
            <div key={session.session_id } className="session-history-item">
              <h1>Session #{session.session_id} - {session.date}</h1>
            </div>
          ))}
        </div>
      </div>
    </>
  );
}
