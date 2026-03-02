import Navbar from "../components/navbar";
import { useState, useEffect } from "react";
import { getSessionHistory } from "../api_endpoint";
import { Repetitions, Exercises, Sessions } from "../types";


export function History() {
  function groupSessions(sessions: Sessions[]): Record<number, Sessions[]> {
    const sorted = [...sessions].sort((a, b) => b.session_id - a.session_id)
    return sorted.reduce((curr, session) => {
      const key = session.session_id;
      curr[key] = curr[key] ?? [];
      curr[key].push(session);
      
      return curr;
    }, {} as Record<number, Sessions[]>)
  }


  const [sessions, setSessions] = useState<Sessions[]>([]);
  const [loading, setLoading] = useState(true);
  const [groupedSessions, setGroupedSessions] = useState<Record<number, Sessions[]>>([]);

  useEffect(() => {
    const userId = 1;
    getSessionHistory(userId).then(data => {
      console.log("API Response:", data);
      setSessions(data);
      setLoading(false);
      setGroupedSessions(groupSessions(data));
      console.log("Sorted and GROUPED API Response:", data);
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
      <Navbar />
      {/* </Navbar> */}
      <div>
        <h1>HISTORY!!!</h1>
        <div className="History div">
          {(sessions ?? []).map((session, index) => (
            <div key={index} className="session-history-item">
              <h1>Session #{session.session_id} - {session.date}</h1>
              {(session.exercises ?? []).map((exer: Exercises, exerIndex: number) => (
                <div key={exerIndex}>
                  <h2>{exer.exercise_name}</h2>
                  {(exer.repetitions ?? []).map((rep: Repetitions, repIndex: number) => (
                    <p key={repIndex}>
                      Rep Count: {rep.rep_count} | ROM: {rep.rom} | Valid: {rep.valid ? "✅" : "❌"}
                    </p>
                  ))}
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
    </>
  );
}
