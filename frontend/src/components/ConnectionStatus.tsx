import type { ConnectionState, TurnState } from "@/types/voice";

type ConnectionStatusProps = {
  connectionState: ConnectionState;
  turnState: TurnState;
};

const CONNECTION_STYLES: Record<ConnectionState, { label: string; dot: string; bg: string }> = {
  disconnected: {
    label: "Disconnected",
    dot: "bg-slate-400",
    bg: "bg-slate-100 text-slate-700 border-slate-200",
  },
  connecting: {
    label: "Connecting",
    dot: "bg-amber-500 animate-pulse",
    bg: "bg-amber-50 text-amber-800 border-amber-200",
  },
  connected: {
    label: "Connected",
    dot: "bg-emerald-500",
    bg: "bg-emerald-50 text-emerald-800 border-emerald-200",
  },
  error: {
    label: "Connection Error",
    dot: "bg-rose-500",
    bg: "bg-rose-50 text-rose-800 border-rose-200",
  },
};

const TURN_LABELS: Record<TurnState, string> = {
  listening: "Listening",
  thinking: "Thinking",
  speaking: "Speaking",
};

export function ConnectionStatus({ connectionState, turnState }: ConnectionStatusProps) {
  const status = CONNECTION_STYLES[connectionState];

  return (
    <div className="flex flex-wrap items-center gap-2" role="status" aria-live="polite">
      <span
        className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${status.bg}`}
      >
        <span className={`h-2 w-2 rounded-full ${status.dot}`} aria-hidden="true" />
        {status.label}
      </span>

      {connectionState === "connected" && (
        <span className="inline-flex items-center rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700">
          {TURN_LABELS[turnState]}
        </span>
      )}
    </div>
  );
}
