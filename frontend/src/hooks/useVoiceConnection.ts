"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  base64ToAudioBlob,
  bytesToBase64,
  getBaseContentType,
  getFilenameForMimeType,
  pickSupportedMimeType,
  splitAudioChunks,
} from "@/lib/audio";
import { DEFAULT_LANGUAGE_CODE } from "@/lib/languages";
import type {
  ConnectionState,
  InboundEvent,
  OutboundEvent,
  TranscriptMessage,
  TurnState,
} from "@/types/voice";

const DEFAULT_WS_URL = "ws://127.0.0.1:8000/ws/voice";
// Stay safely under Sarvam REST STT's 30-second audio limit per request.
const MAX_RECORDING_MS = 29_000;

function formatMicError(error: unknown): string {
  if (error instanceof DOMException) {
    if (error.name === "NotAllowedError" || error.name === "PermissionDeniedError") {
      return "Microphone permission denied. Allow microphone access in your browser settings.";
    }
    if (error.name === "NotFoundError" || error.name === "DevicesNotFoundError") {
      return "No microphone was found on this device.";
    }
    if (error.name === "NotReadableError") {
      return "Microphone is busy or unavailable.";
    }
  }
  return "Unable to start microphone recording.";
}

export function useVoiceConnection() {
  const wsUrl = process.env.NEXT_PUBLIC_WS_URL || DEFAULT_WS_URL;
  const socketRef = useRef<WebSocket | null>(null);
  const manualCloseRef = useRef(false);
  const sessionGenerationRef = useRef(0);
  const messageIdRef = useRef(0);
  const languageRef = useRef(DEFAULT_LANGUAGE_CODE);
  const isMutedRef = useRef(false);

  const mediaStreamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const discardRecordingRef = useRef(false);
  const recordingTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const audioElementRef = useRef<HTMLAudioElement | null>(null);
  const audioObjectUrlRef = useRef<string | null>(null);

  const [connectionState, setConnectionState] = useState<ConnectionState>("disconnected");
  const [turnState, setTurnState] = useState<TurnState>("listening");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [languageCode, setLanguageCode] = useState<string>(DEFAULT_LANGUAGE_CODE);
  const [isMuted, setIsMuted] = useState(false);
  const [isRecording, setIsRecording] = useState(false);
  const [messages, setMessages] = useState<TranscriptMessage[]>([]);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const nextMessageId = useCallback(() => {
    messageIdRef.current += 1;
    return `msg-${messageIdRef.current}`;
  }, []);

  const sendEvent = useCallback((event: InboundEvent): boolean => {
    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN) {
      return false;
    }
    socket.send(JSON.stringify(event));
    return true;
  }, []);

  const stopPlayback = useCallback(() => {
    const audio = audioElementRef.current;
    audioElementRef.current = null;
    if (audio) {
      audio.onended = null;
      audio.onerror = null;
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    }
    if (audioObjectUrlRef.current) {
      URL.revokeObjectURL(audioObjectUrlRef.current);
      audioObjectUrlRef.current = null;
    }
  }, []);

  const playAudioOutput = useCallback(
    (base64Audio: string, codec: string) => {
      stopPlayback();
      let objectUrl: string;
      try {
        const blob = base64ToAudioBlob(base64Audio, codec);
        objectUrl = URL.createObjectURL(blob);
      } catch (err) {
        setErrorMessage(err instanceof Error ? err.message : "Failed to decode audio response.");
        return;
      }

      const audio = new Audio(objectUrl);
      audioElementRef.current = audio;
      audioObjectUrlRef.current = objectUrl;

      audio.onended = () => {
        if (audioElementRef.current === audio) {
          stopPlayback();
        }
      };
      audio.onerror = () => {
        if (audioElementRef.current === audio) {
          stopPlayback();
          setErrorMessage("Audio playback failed in the browser.");
        }
      };

      void audio.play().catch(() => {
        if (audioElementRef.current === audio) {
          stopPlayback();
          setErrorMessage("Browser blocked audio playback. Click the page and try again.");
        }
      });
    },
    [stopPlayback]
  );

  const releaseMediaResources = useCallback(() => {
    if (recordingTimerRef.current !== null) {
      clearTimeout(recordingTimerRef.current);
      recordingTimerRef.current = null;
    }
    const stream = mediaStreamRef.current;
    mediaStreamRef.current = null;
    if (stream) {
      stream.getTracks().forEach((track) => track.stop());
    }
    recorderRef.current = null;
    audioChunksRef.current = [];
    setIsRecording(false);
  }, []);

  const cancelRecording = useCallback(() => {
    discardRecordingRef.current = true;
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      recorder.stop();
    } else {
      releaseMediaResources();
    }
  }, [releaseMediaResources]);

  const stopRecording = useCallback(() => {
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      discardRecordingRef.current = false;
      recorder.stop();
    }
  }, []);

  const finalizeStreamingAssistant = useCallback((interrupted: boolean) => {
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      if (!last || last.role !== "assistant" || !last.isStreaming) {
        return prev;
      }
      const updated = prev.slice();
      updated[updated.length - 1] = {
        ...last,
        isStreaming: false,
        interrupted: interrupted || last.interrupted,
      };
      return updated;
    });
  }, []);

  const sendAudioBlob = useCallback(
    async (blob: Blob, mimeType: string) => {
      if (blob.size === 0) {
        setErrorMessage("No audio was captured. Please try speaking again.");
        return;
      }

      const bytes = new Uint8Array(await blob.arrayBuffer());
      const chunks = splitAudioChunks(bytes);
      if (chunks.length === 0) {
        return;
      }

      const contentType = getBaseContentType(mimeType);
      const filename = getFilenameForMimeType(mimeType);
      const activeLanguage = languageRef.current;

      for (let i = 0; i < chunks.length; i += 1) {
        const sent = sendEvent({
          type: "audio.input",
          audio: bytesToBase64(chunks[i]),
          content_type: contentType,
          filename,
          language_code: activeLanguage,
          is_final: i === chunks.length - 1,
        });
        if (!sent) {
          setErrorMessage("Connection closed before audio could be sent.");
          return;
        }
      }
    },
    [sendEvent]
  );

  const startRecording = useCallback(async () => {
    if (connectionState !== "connected" || recorderRef.current) {
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setErrorMessage("This browser does not support microphone recording.");
      return;
    }

    setErrorMessage(null);
    stopPlayback();

    const startGeneration = sessionGenerationRef.current;
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      if (sessionGenerationRef.current === startGeneration) {
        setErrorMessage(formatMicError(err));
      }
      return;
    }

    // Release immediately if the user ended the session or unmounted during the permission prompt.
    if (
      sessionGenerationRef.current !== startGeneration ||
      !socketRef.current ||
      socketRef.current.readyState !== WebSocket.OPEN
    ) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }

    stream.getAudioTracks().forEach((track) => {
      track.enabled = !isMutedRef.current;
    });

    const preferredMime = pickSupportedMimeType();
    let recorder: MediaRecorder;
    try {
      recorder = preferredMime
        ? new MediaRecorder(stream, { mimeType: preferredMime })
        : new MediaRecorder(stream);
    } catch {
      stream.getTracks().forEach((track) => track.stop());
      setErrorMessage("Failed to initialize audio recorder.");
      return;
    }

    mediaStreamRef.current = stream;
    recorderRef.current = recorder;
    audioChunksRef.current = [];
    discardRecordingRef.current = false;

    recorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) {
        audioChunksRef.current.push(event.data);
      }
    };

    recorder.onerror = () => {
      releaseMediaResources();
      setErrorMessage("Microphone recording encountered an error.");
    };

    recorder.onstop = () => {
      const shouldDiscard = discardRecordingRef.current;
      const recordedMime = recorder.mimeType || preferredMime || "audio/webm";
      const chunks = audioChunksRef.current;
      releaseMediaResources();

      if (shouldDiscard) {
        return;
      }

      const blob = new Blob(chunks, { type: recordedMime });
      void sendAudioBlob(blob, recordedMime);
    };

    recorder.start();
    setIsRecording(true);
    recordingTimerRef.current = setTimeout(() => {
      if (recorderRef.current === recorder && recorder.state !== "inactive") {
        stopRecording();
      }
    }, MAX_RECORDING_MS);
  }, [connectionState, releaseMediaResources, sendAudioBlob, stopPlayback, stopRecording]);

  const disconnect = useCallback(() => {
    sessionGenerationRef.current += 1;
    manualCloseRef.current = true;
    cancelRecording();
    stopPlayback();

    const socket = socketRef.current;
    socketRef.current = null;
    if (socket && socket.readyState <= WebSocket.OPEN) {
      socket.close(1000, "Call ended");
    }

    setConnectionState("disconnected");
    setSessionId(null);
    setTurnState("listening");
    setIsMuted(false);
    isMutedRef.current = false;
    finalizeStreamingAssistant(false);
  }, [cancelRecording, finalizeStreamingAssistant, stopPlayback]);

  const connect = useCallback(() => {
    if (socketRef.current && socketRef.current.readyState <= WebSocket.OPEN) {
      return;
    }

    sessionGenerationRef.current += 1;
    manualCloseRef.current = false;
    setErrorMessage(null);
    setMessages([]);
    setConnectionState("connecting");

    let socket: WebSocket;
    try {
      socket = new WebSocket(wsUrl);
    } catch {
      setConnectionState("error");
      setErrorMessage("Invalid WebSocket endpoint configuration.");
      return;
    }

    socketRef.current = socket;

    socket.onopen = () => {
      sendEvent({ type: "session.start", language_code: languageRef.current });
    };

    socket.onmessage = (messageEvent) => {
      let event: OutboundEvent;
      try {
        event = JSON.parse(String(messageEvent.data)) as OutboundEvent;
      } catch {
        setErrorMessage("Received an unreadable message from the server.");
        return;
      }

      switch (event.type) {
        case "session.ready":
          setSessionId(event.session_id);
          setLanguageCode(event.language_code);
          languageRef.current = event.language_code;
          setTurnState("listening");
          setConnectionState("connected");
          setErrorMessage(null);
          break;
        case "session.updated":
          setLanguageCode(event.language_code);
          languageRef.current = event.language_code;
          break;
        case "transcript":
          setMessages((prev) => [
            ...prev,
            {
              id: nextMessageId(),
              role: "user",
              text: event.text,
              languageCode: event.language_code,
            },
          ]);
          break;
        case "assistant.text.delta":
          setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last && last.role === "assistant" && last.isStreaming) {
              const updated = prev.slice();
              updated[updated.length - 1] = {
                ...last,
                text: `${last.text}${event.delta}`,
              };
              return updated;
            }
            return [
              ...prev,
              {
                id: nextMessageId(),
                role: "assistant",
                text: event.delta,
                isStreaming: true,
              },
            ];
          });
          break;
        case "assistant.text.done":
          setMessages((prev) => {
            const last = prev[prev.length - 1];
            if (last && last.role === "assistant" && last.isStreaming) {
              const updated = prev.slice();
              updated[updated.length - 1] = {
                ...last,
                text: event.text,
                isStreaming: false,
              };
              return updated;
            }
            return [
              ...prev,
              {
                id: nextMessageId(),
                role: "assistant",
                text: event.text,
                isStreaming: false,
              },
            ];
          });
          break;
        case "audio.output":
          playAudioOutput(event.audio, event.output_audio_codec);
          break;
        case "turn.state":
          setTurnState(event.state);
          break;
        case "turn.interrupted":
          stopPlayback();
          finalizeStreamingAssistant(true);
          setTurnState("listening");
          break;
        case "error":
          finalizeStreamingAssistant(false);
          setErrorMessage(event.message);
          break;
      }
    };

    socket.onerror = () => {
      if (socketRef.current !== socket) return;
      setConnectionState("error");
      setErrorMessage("Unable to connect to the voice server. Check that FastAPI is running.");
    };

    socket.onclose = () => {
      if (socketRef.current !== socket) return;
      socketRef.current = null;
      sessionGenerationRef.current += 1;
      cancelRecording();
      stopPlayback();
      finalizeStreamingAssistant(false);
      setSessionId(null);
      setTurnState("listening");
      if (!manualCloseRef.current) {
        setConnectionState((prev) => (prev === "error" ? prev : "disconnected"));
      }
    };
  }, [
    cancelRecording,
    finalizeStreamingAssistant,
    nextMessageId,
    playAudioOutput,
    sendEvent,
    stopPlayback,
    wsUrl,
  ]);

  const changeLanguage = useCallback(
    (nextLanguage: string) => {
      setLanguageCode(nextLanguage);
      languageRef.current = nextLanguage;
      if (connectionState === "connected") {
        sendEvent({ type: "session.update", language_code: nextLanguage });
      }
    },
    [connectionState, sendEvent]
  );

  const sendInterrupt = useCallback(() => {
    stopPlayback();
    if (isRecording) {
      cancelRecording();
    }
    if (connectionState === "connected") {
      finalizeStreamingAssistant(true);
      sendEvent({ type: "interrupt" });
    }
  }, [cancelRecording, connectionState, finalizeStreamingAssistant, isRecording, sendEvent, stopPlayback]);

  const toggleMute = useCallback(() => {
    setIsMuted((prev) => {
      const next = !prev;
      isMutedRef.current = next;
      const stream = mediaStreamRef.current;
      if (stream) {
        stream.getAudioTracks().forEach((track) => {
          track.enabled = !next;
        });
      }
      return next;
    });
  }, []);

  const clearError = useCallback(() => {
    setErrorMessage(null);
  }, []);

  useEffect(() => {
    return () => {
      sessionGenerationRef.current += 1;
      manualCloseRef.current = true;
      const recorder = recorderRef.current;
      if (recorder && recorder.state !== "inactive") {
        discardRecordingRef.current = true;
        recorder.stop();
      }
      releaseMediaResources();
      stopPlayback();
      const socket = socketRef.current;
      socketRef.current = null;
      if (socket && socket.readyState <= WebSocket.OPEN) {
        socket.close(1000, "Unmounted");
      }
    };
  }, [releaseMediaResources, stopPlayback]);

  return {
    connectionState,
    turnState,
    sessionId,
    languageCode,
    isMuted,
    isRecording,
    messages,
    errorMessage,
    connect,
    disconnect,
    startRecording,
    stopRecording,
    changeLanguage,
    sendInterrupt,
    toggleMute,
    clearError,
  };
}
