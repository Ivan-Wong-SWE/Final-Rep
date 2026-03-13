import { getExerciseHistory } from "../api_endpoint";
import Navbar from "../components/navbar";
import { Exercises, RepData } from "../types";
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import ReactECharts from 'echarts-for-react';

const METRICS = [
  { key: 'rep_count',          label: 'Reps' },
  { key: 'rom',                label: 'ROM (°)' },
  { key: 'concentric_duration',label: 'Concentric (s)' },
  { key: 'eccentric_duration', label: 'Eccentric (s)' },
];

// 
function ExerciseChart({ data}: { data: RepData[] }) {
  // Label each entry as "Feb 1 #1", "Feb 1 #2" etc
  const counts: Record<string, number> = {};
  const labels = data.map(d => {
    const key = d.workout_date;
    counts[key] = (counts[key] || 0) + 1;
    const shortDate = new Date(d.workout_date).toLocaleDateString('en-AU', { day: 'numeric', month: 'short' });
    return `${shortDate} Rep #${counts[key]}`;
  });

  const option = {
    legend: { data: METRICS.map(m => m.label) },
    tooltip: { trigger: 'axis' },
    dataZoom: [
      { type: 'inside', start: 60, end: 100 },  // start scrolled to latest
      { type: 'slider' }
    ],
    xAxis: { type: 'category', data: labels },
    yAxis: { type: 'value' },
    series: METRICS.map(m => ({
      name: m.label,
      type: 'line',
      data: data.map(d => d[m.key as keyof RepData]),
    })),
  };

  return <ReactECharts option={option} style={{ height: 400 }} />;
}

export function ExerciseHistory() {
  const { exerciseName } = useParams();
  const [exerciseHistory, setExerciseHistory] = useState<RepData[]>([]);
  const [loading, setLoading] = useState(true);
  
  // const location = useLocation();
  // const state = location.state as { exerciseId: number } | null;
  // const exerciseId = state?.exerciseId;

  
  useEffect(() => {
    if (!exerciseName) return;

    const userId = 1;
    getExerciseHistory(userId, exerciseName).then((data: RepData[]) => {
      setExerciseHistory(data);
      setLoading(false)
      console.log(data);
    }).catch(err => {
      console.log(err);
      setLoading(false)
    });

  }, []);
  
  if (!exerciseName) return <div>No exercise selected.</div>;

  if (loading) {
    return (
      <div>
        Loading Exercises...
      </div>
    )
  }

  return (
    <>
      <Navbar>
      </Navbar>
      <div>
        <h1>{exerciseName}'s History!!!</h1>
        <ExerciseChart data={exerciseHistory}></ExerciseChart>
      </div>
    </>
  );
}
