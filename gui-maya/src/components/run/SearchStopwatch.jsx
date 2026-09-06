import { useEffect, useState } from "react";
import { formatElapsedMinutesSeconds } from "../../utils/team2Elapsed.js";
import {
  isSearchTimerLive,
  searchElapsedSeconds,
} from "../../utils/searchElapsed.js";

export default function SearchStopwatch({ display, active = true }) {
  const [tick, setTick] = useState(0);

  const started = display?.search_started_at != null;
  const live = isSearchTimerLive(display);

  useEffect(() => {
    if (!active || !started || !live) return undefined;
    const id = window.setInterval(() => setTick((n) => n + 1), 1000);
    return () => window.clearInterval(id);
  }, [active, started, live, display?.search_started_at]);

  if (!started) return null;

  const elapsed = searchElapsedSeconds(display);
  if (elapsed == null) return null;

  return (
    <div className="maya-run-stopwatch" aria-live="polite">
      <span className="maya-run-stopwatch-label">Search timer</span>
      <span className="maya-run-stopwatch-time">
        {formatElapsedMinutesSeconds(elapsed)}
      </span>
    </div>
  );
}
