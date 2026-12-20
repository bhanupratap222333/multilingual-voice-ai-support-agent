export type TurnState = "listening" | "thinking" | "speaking";

export type ConnectionState = "disconnected" | "connecting" | "connected" | "error";

export type SessionStartEvent = {
  type: "session.start";
  session_id?: string;
  language_code?: string;
};

export type SessionUpdateEvent = {
  type: "session.update";
  language_code: string;
};

export type AudioInputEvent = {
  type: "audio.input";
  audio: string;
  content_type?: string;
  filename?: string;
  input_audio_codec?: string;
  language_code?: string;
  is_final?: boolean;
};

export type InterruptEvent = {
  type: "interrupt";
};

export type InboundEvent =
  | SessionStartEvent
  | SessionUpdateEvent
  | AudioInputEvent
  | InterruptEvent;

export type SessionReadyEvent = {
  type: "session.ready";
  session_id: string;
  language_code: string;
};

export type SessionUpdatedEvent = {
  type: "session.updated";
  session_id: string;
  language_code: string;
};

export type TranscriptEvent = {
  type: "transcript";
  session_id: string;
  text: string;
  language_code?: string | null;
  language_probability?: number | null;
  request_id?: string | null;
};

export type AssistantTextDeltaEvent = {
  type: "assistant.text.delta";
  session_id: string;
  delta: string;
};

export type AssistantTextDoneEvent = {
  type: "assistant.text.done";
  session_id: string;
  text: string;
};

export type AudioOutputEvent = {
  type: "audio.output";
  session_id: string;
  audio: string;
  output_audio_codec: string;
  sample_rate: number;
  language_code: string;
  request_id?: string | null;
};

export type TurnStateEvent = {
  type: "turn.state";
  session_id: string;
  state: TurnState;
  turn_id?: number | null;
};

export type TurnInterruptedEvent = {
  type: "turn.interrupted";
  session_id: string;
  turn_id: number;
};

export type ErrorEvent = {
  type: "error";
  code: string;
  message: string;
  session_id?: string | null;
};

export type OutboundEvent =
  | SessionReadyEvent
  | SessionUpdatedEvent
  | TranscriptEvent
  | AssistantTextDeltaEvent
  | AssistantTextDoneEvent
  | AudioOutputEvent
  | TurnStateEvent
  | TurnInterruptedEvent
  | ErrorEvent;

export type TranscriptMessage = {
  id: string;
  role: "user" | "assistant";
  text: string;
  languageCode?: string | null;
  isStreaming?: boolean;
  interrupted?: boolean;
};
