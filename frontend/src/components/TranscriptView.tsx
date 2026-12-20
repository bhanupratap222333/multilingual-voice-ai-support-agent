"use client";

import { useEffect, useRef } from "react";
import type { TranscriptMessage } from "@/types/voice";

type TranscriptViewProps = {
  messages: TranscriptMessage[];
  isConnected: boolean;
  isRecording: boolean;
};

export function TranscriptView({ messages, isConnected, isRecording }: TranscriptViewProps) {
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  if (messages.length === 0) {
    return (
      <div className="flex min-h-[280px] flex-col items-center justify-center px-6 py-12 text-center">
        <div
          className={`mb-4 flex h-14 w-14 items-center justify-center rounded-full border transition ${
            isRecording
              ? "border-rose-300 bg-rose-50 text-rose-600 animate-pulse"
              : isConnected
                ? "border-indigo-200 bg-indigo-50 text-indigo-600"
                : "border-slate-200 bg-slate-100 text-slate-400"
          }`}
        >
          <svg className="h-6 w-6" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3Z" />
            <path strokeLinecap="round" strokeLinejoin="round" d="M19 10v2a7 7 0 0 1-14 0v-2M12 19v4M8 23h8" />
          </svg>
        </div>

        <h2 className="text-base font-medium text-slate-900">
          {isRecording
            ? "Recording your message..."
            : isConnected
              ? "Session ready"
              : "Ready to connect"}
        </h2>
        <p className="mt-2 max-w-md text-sm leading-relaxed text-slate-500">
          {isRecording
            ? "Speak clearly, then click Stop & Send. Recording automatically stops at 29 seconds for REST STT."
            : isConnected
              ? "Click Speak to record a message and receive a streamed text reply with synthesized voice audio."
              : "Start a session to connect to the FastAPI backend and begin a turn-based multilingual voice conversation."}
        </p>
      </div>
    );
  }

  return (
    <div
      className="flex max-h-[380px] min-h-[280px] flex-col gap-3 overflow-y-auto px-6 py-5"
      aria-live="polite"
      aria-label="Conversation transcript"
    >
      {messages.map((message) => {
        const isUser = message.role === "user";
        return (
          <div
            key={message.id}
            className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}
          >
            <div className="mb-1 flex items-center gap-2 text-[11px] font-medium text-slate-400">
              <span>{isUser ? "You" : "Assistant"}</span>
              {message.languageCode && (
                <span className="font-mono text-[10px] text-slate-400">
                  {message.languageCode}
                </span>
              )}
              {message.interrupted && (
                <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                  Interrupted
                </span>
              )}
            </div>
            <div
              className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed shadow-xs ${
                isUser
                  ? "rounded-br-sm bg-indigo-600 text-white"
                  : "rounded-bl-sm border border-slate-200 bg-white text-slate-800"
              }`}
            >
              {message.text}
              {message.isStreaming && (
                <span className="ml-1 inline-block h-3 w-1.5 animate-pulse bg-indigo-400 align-middle" aria-hidden="true" />
              )}
            </div>
          </div>
        );
      })}
      <div ref={bottomRef} />
    </div>
  );
}
