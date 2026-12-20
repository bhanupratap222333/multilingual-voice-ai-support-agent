const PREFERRED_MIME_TYPES = [
  "audio/webm;codecs=opus",
  "audio/webm",
  "audio/ogg;codecs=opus",
  "audio/ogg",
  "audio/mp4",
] as const;

const MIME_EXTENSION_MAP: Record<string, string> = {
  "audio/webm": "webm",
  "audio/ogg": "ogg",
  "audio/opus": "opus",
  "audio/mp4": "mp4",
  "audio/m4a": "m4a",
  "audio/wav": "wav",
  "audio/x-wav": "wav",
};

const CODEC_PLAYBACK_MIME: Record<string, string> = {
  wav: "audio/wav",
  mp3: "audio/mpeg",
  aac: "audio/aac",
  flac: "audio/flac",
  opus: "audio/ogg; codecs=opus",
};

// Keeps each WebSocket audio.input frame comfortably sized while preserving valid base64 boundaries.
export const MAX_AUDIO_CHUNK_BYTES = 256 * 1024;

export function pickSupportedMimeType(): string | undefined {
  if (typeof MediaRecorder === "undefined" || typeof MediaRecorder.isTypeSupported !== "function") {
    return undefined;
  }
  return PREFERRED_MIME_TYPES.find((mime) => MediaRecorder.isTypeSupported(mime));
}

export function getBaseContentType(mimeType: string): string {
  const base = mimeType.split(";", 1)[0]?.trim().toLowerCase();
  return base || "audio/webm";
}

export function getFilenameForMimeType(mimeType: string): string {
  const base = getBaseContentType(mimeType);
  const ext = MIME_EXTENSION_MAP[base] || "webm";
  return `utterance.${ext}`;
}

export function splitAudioChunks(bytes: Uint8Array, chunkSize = MAX_AUDIO_CHUNK_BYTES): Uint8Array[] {
  if (bytes.byteLength === 0) {
    return [];
  }
  const chunks: Uint8Array[] = [];
  for (let offset = 0; offset < bytes.byteLength; offset += chunkSize) {
    chunks.push(bytes.subarray(offset, Math.min(offset + chunkSize, bytes.byteLength)));
  }
  return chunks;
}

export function bytesToBase64(bytes: Uint8Array): string {
  const step = 0x8000;
  const parts: string[] = [];
  for (let i = 0; i < bytes.length; i += step) {
    parts.push(String.fromCharCode(...bytes.subarray(i, i + step)));
  }
  return btoa(parts.join(""));
}

export function base64ToAudioBlob(base64Audio: string, codec: string): Blob {
  const normalizedCodec = codec.trim().toLowerCase();
  const mimeType = CODEC_PLAYBACK_MIME[normalizedCodec];
  if (!mimeType) {
    throw new Error(`Audio format '${normalizedCodec || "unknown"}' cannot be played in the browser.`);
  }

  const trimmed = base64Audio.trim();
  if (!trimmed) {
    throw new Error("Received empty audio data from the server.");
  }

  let binary: string;
  try {
    binary = atob(trimmed);
  } catch {
    throw new Error("Received malformed audio data from the server.");
  }

  if (binary.length === 0) {
    throw new Error("Received empty audio data from the server.");
  }

  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Blob([bytes], { type: mimeType });
}
