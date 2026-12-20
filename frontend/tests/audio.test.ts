import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  base64ToAudioBlob,
  bytesToBase64,
  getBaseContentType,
  getFilenameForMimeType,
  splitAudioChunks,
} from "../src/lib/audio.ts";

describe("audio helpers", () => {
  it("normalizes MIME types and maps filenames", () => {
    assert.equal(getBaseContentType("audio/webm;codecs=opus"), "audio/webm");
    assert.equal(getBaseContentType("AUDIO/OGG; codecs=opus"), "audio/ogg");
    assert.equal(getFilenameForMimeType("audio/webm;codecs=opus"), "utterance.webm");
    assert.equal(getFilenameForMimeType("audio/mp4"), "utterance.mp4");
  });

  it("splits binary audio into valid chunk boundaries", () => {
    assert.deepEqual(splitAudioChunks(new Uint8Array([])), []);

    const bytes = new Uint8Array([1, 2, 3, 4, 5]);
    const chunks = splitAudioChunks(bytes, 2);
    assert.equal(chunks.length, 3);
    assert.deepEqual([...chunks[0]], [1, 2]);
    assert.deepEqual([...chunks[1]], [3, 4]);
    assert.deepEqual([...chunks[2]], [5]);
  });

  it("round-trips bytes through base64 and decodes playable audio blobs", async () => {
    const raw = new Uint8Array([82, 73, 70, 70, 1, 2, 3, 4]);
    const encoded = bytesToBase64(raw);
    const blob = base64ToAudioBlob(encoded, "wav");

    assert.equal(blob.type, "audio/wav");
    assert.deepEqual(new Uint8Array(await blob.arrayBuffer()), raw);

    const opusBlob = base64ToAudioBlob(encoded, "opus");
    assert.equal(opusBlob.type, "audio/ogg; codecs=opus");
  });

  it("rejects empty, malformed, and unplayable audio payloads", () => {
    assert.throws(() => base64ToAudioBlob("   ", "wav"), /empty/);
    assert.throws(() => base64ToAudioBlob("%%%invalid%%%", "wav"), /malformed/);
    assert.throws(() => base64ToAudioBlob("YWJj", "linear16"), /cannot be played/);
  });
});
