"use client";

import { CallControls } from "@/components/CallControls";
import { ConnectionStatus } from "@/components/ConnectionStatus";
import { LanguageSelector } from "@/components/LanguageSelector";
import { TranscriptView } from "@/components/TranscriptView";
import { useVoiceConnection } from "@/hooks/useVoiceConnection";

export function VoiceConsole() {
  const {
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
  } = useVoiceConnection();

  const isConnected = connectionState === "connected";

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-3xl flex-col justify-center px-4 py-10 sm:px-6">
      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <header className="flex flex-col gap-4 border-b border-slate-200 px-6 py-5 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-900">
              Multilingual Voice AI Support
            </h1>
            <p className="mt-0.5 text-sm text-slate-500">
              Hindi &amp; Indian languages · FastAPI, Sarvam AI &amp; Gemini
            </p>
          </div>
          <ConnectionStatus connectionState={connectionState} turnState={turnState} />
        </header>

        <div className="flex flex-col gap-3 border-b border-slate-100 bg-slate-50/70 px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
          <LanguageSelector
            value={languageCode}
            onChange={changeLanguage}
            disabled={connectionState === "connecting" || isRecording}
          />
          <div className="flex items-center gap-3 text-xs text-slate-500">
            {isRecording && (
              <span className="inline-flex items-center gap-1.5 font-medium text-rose-600">
                <span className="h-2 w-2 rounded-full bg-rose-500 animate-pulse" aria-hidden="true" />
                Recording (max 29s)
              </span>
            )}
            {sessionId ? (
              <span className="font-mono text-slate-700">Session: {sessionId.slice(0, 12)}</span>
            ) : (
              <span>Turn-based REST STT/TTS mode</span>
            )}
          </div>
        </div>

        {errorMessage && (
          <div
            role="alert"
            className="mx-6 mt-5 flex items-start justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
          >
            <span>{errorMessage}</span>
            <button
              type="button"
              onClick={clearError}
              className="text-xs font-semibold text-rose-700 underline-offset-2 hover:underline"
            >
              Dismiss
            </button>
          </div>
        )}

        <div className="bg-slate-50/40">
          <TranscriptView
            messages={messages}
            isConnected={isConnected}
            isRecording={isRecording}
          />
        </div>

        <footer className="border-t border-slate-200 bg-slate-50/70 px-6 py-5">
          <CallControls
            connectionState={connectionState}
            isMuted={isMuted}
            isRecording={isRecording}
            onConnect={connect}
            onDisconnect={disconnect}
            onStartRecording={() => void startRecording()}
            onStopRecording={stopRecording}
            onToggleMute={toggleMute}
            onInterrupt={sendInterrupt}
          />
        </footer>
      </section>
    </main>
  );
}
