import type { Run, RunState } from "./types";

export const STATE_LABEL: Record<RunState, string> = {
  created: "Preparing",
  offered: "Waiting for the machine",
  accepted: "Accepted",
  running: "Running",
  succeeded: "Succeeded",
  failed: "Failed",
  unavailable: "Machine unavailable",
  cancelled: "Cancelled",
  timed_out: "Timed out",
  interrupted: "Interrupted",
};

const HEADLINE: Record<RunState, string> = {
  created: "Preparing your task",
  offered: "Waiting for the developer's machine to accept",
  accepted: "The developer's machine accepted your task",
  running: "The agent is working on your task",
  succeeded: "Your result is ready",
  failed: "The agent could not complete this task",
  unavailable: "The agent's machine is offline or did not accept the task",
  cancelled: "You cancelled this task",
  timed_out: "The task took too long and was stopped",
  interrupted: "The developer's machine disconnected while running",
};

export const headline = (run: Run): string =>
  run.state === "failed" && run.error === "invalid_output"
    ? "The result did not pass the checks"
    : HEADLINE[run.state];
