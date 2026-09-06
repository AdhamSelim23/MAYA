import { useEffect, useState } from "react";
import {
  formatElapsedMinutesSeconds,
  isResultsTeamTimerLive,
  team2ElapsedSeconds,
} from "../../utils/team2Elapsed.js";

export default function Team2Stopwatch({ display, active = true }) {
  const [tick, setTick] = useState(0);

  const started = display?.team2_started_at != null;
  const frozen = display?.phase === "done" || display?.phase === "failed";
  const live = isResultsTeamTimerLive(display);

  useEffect(() => {
    if (!active || !started || frozen || !live) return undefined;
    const id = window.setInterval(() => setTick((n) => n + 1), 1000);
    return () => window.clearInterval(id);
  }, [active, started, frozen, live, display?.team2_started_at]);

  if (!started) return null;

  const elapsed = team2ElapsedSeconds(display);
  if (elapsed == null) return null;

  return (
    <div className="maya-run-stopwatch" aria-live="polite">
      <span className="maya-run-stopwatch-label">Team 2</span>
      <span className="maya-run-stopwatch-time">
        {formatElapsedMinutesSeconds(elapsed)}
      </span>
    </div>
  );
}
