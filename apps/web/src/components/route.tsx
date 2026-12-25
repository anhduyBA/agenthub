import type { RunState } from "@/lib/types";

/** Đường đi của dữ liệu tác vụ: ai giữ nó, ai đọc được nó, và hiện nó đang ở đâu. */
type Place = "you" | "hub" | "wire" | "machine" | null;

const PLACE: Record<RunState, Place> = {
  created: "hub", offered: "wire", accepted: "machine", running: "machine", succeeded: "you",
  failed: null, unavailable: null, cancelled: null, timed_out: null, interrupted: null,
};
export const placeOf = (state: RunState): Place => PLACE[state];

function Stop({ name, note, here }: { name: string; note: string; here: boolean }) {
  return (
    <li aria-current={here ? "step" : undefined} className={`rounded-md border-2 p-3 sm:w-52 ${here ? "border-pine bg-pine text-white" : "border-line bg-white"}`}>
      <p className="font-semibold break-words">{name}</p>
      <p className={`text-sm ${here ? "text-mist" : "text-muted"}`}>{note}</p>
    </li>
  );
}

function Wire({ live, moving = false }: { live: boolean; moving?: boolean }) {
  return (
    <li aria-hidden className={`relative ml-6 h-6 border-l-2 sm:ml-0 sm:h-0 sm:flex-1 sm:border-t-2 sm:border-l-0 ${live ? "border-teal" : "border-dashed border-muted"}`}>
      {moving ? <span className="packet absolute -top-[0.4rem] hidden size-2.5 rounded-full bg-amber ring-2 ring-pine sm:block" /> : null}
    </li>
  );
}

export function Route({ developer, online, at = null }: { developer: string; online: boolean; at?: Place }) {
  return (
    <ol aria-label="Where your task data goes" className="flex flex-col rounded-lg bg-mist p-4 sm:flex-row sm:items-center">
      <Stop name="You" note="Send the task, get the result" here={at === "you"} />
      <Wire live />
      <Stop name="AgentHub" note="Holds the payment, checks the result" here={at === "hub"} />
      <Wire live={online} moving={at === "wire"} />
      <Stop
        name={developer}
        note={online ? "Runs the agent and can read your task data" : "Not connected"}
        here={at === "machine"}
      />
    </ol>
  );
}
