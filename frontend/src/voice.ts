// Voice ordering (bonus): Gradium through our backend, with the browser's own speech APIs as fallback.
// Browsers record WebM/Ogg; Gradium accepts WAV, so we decode the recording and re-encode it as 16-bit mono WAV.

import { API_URL, getToken } from "./api";

export class Recorder {
  private rec: MediaRecorder | null = null;
  private chunks: Blob[] = [];
  private stream: MediaStream | null = null;

  async start() {
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    this.rec = new MediaRecorder(this.stream);
    this.chunks = [];
    this.rec.ondataavailable = (e) => e.data.size && this.chunks.push(e.data);
    this.rec.start();
  }

  stop(): Promise<Blob> {
    return new Promise((resolve) => {
      if (!this.rec) return resolve(new Blob());
      this.rec.onstop = () => {
        this.stream?.getTracks().forEach((t) => t.stop());
        resolve(new Blob(this.chunks, { type: this.rec?.mimeType || "audio/webm" }));
      };
      this.rec.stop();
    });
  }
}

async function toWav(blob: Blob, sampleRate = 24000): Promise<Blob> {
  const ctx = new AudioContext();
  const decoded = await ctx.decodeAudioData(await blob.arrayBuffer());
  await ctx.close();
  // Resample to mono at the target rate.
  const offline = new OfflineAudioContext(1, Math.ceil(decoded.duration * sampleRate), sampleRate);
  const src = offline.createBufferSource();
  src.buffer = decoded;
  src.connect(offline.destination);
  src.start();
  const pcm = (await offline.startRendering()).getChannelData(0);
  const buf = new ArrayBuffer(44 + pcm.length * 2);
  const v = new DataView(buf);
  const w = (o: number, s: string) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  w(0, "RIFF"); v.setUint32(4, 36 + pcm.length * 2, true); w(8, "WAVE"); w(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, sampleRate, true);
  v.setUint32(28, sampleRate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, "data");
  v.setUint32(40, pcm.length * 2, true);
  for (let i = 0; i < pcm.length; i++) {
    const s = Math.max(-1, Math.min(1, pcm[i]));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buf], { type: "audio/wav" });
}

/** Speech -> text through Gradium. Throws if the backend has no Gradium key (503) so the caller can fall back. */
export async function transcribe(blob: Blob): Promise<string> {
  const wav = await toWav(blob);
  const res = await fetch(`${API_URL}/api/voice/stt`, {
    method: "POST",
    headers: { "Content-Type": "audio/wav", Authorization: `Bearer ${getToken()}` },
    body: wav,
  });
  if (!res.ok) throw new Error(`stt ${res.status}`);
  return (await res.json()).text as string;
}

/** Browser fallback for speech -> text (Chrome/Edge). Resolves with the transcript. */
export function browserListen(lang = "en-IN"): Promise<string> {
  const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
  if (!SR) return Promise.reject(new Error("No speech recognition in this browser"));
  return new Promise((resolve, reject) => {
    const r = new SR();
    r.lang = lang;
    r.interimResults = false;
    r.onresult = (e: any) => resolve(e.results[0][0].transcript);
    r.onerror = (e: any) => reject(new Error(e.error));
    r.start();
  });
}

export const hasBrowserListen = () => !!((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition);

let current: HTMLAudioElement | null = null;

/** Text -> speech: Gradium first, browser voice if that fails. */
export async function speak(text: string) {
  stopSpeaking();
  try {
    const res = await fetch(`${API_URL}/api/voice/tts`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${getToken()}` },
      body: JSON.stringify({ text: text.slice(0, 1400) }),
    });
    if (!res.ok) throw new Error(`tts ${res.status}`);
    current = new Audio(URL.createObjectURL(await res.blob()));
    await current.play();
  } catch {
    if ("speechSynthesis" in window) {
      const u = new SpeechSynthesisUtterance(text.replace(/[*_#`|]/g, " ").replace(/₹/g, "rupees ").slice(0, 600));
      u.lang = "en-IN";
      window.speechSynthesis.speak(u);
    }
  }
}

export function stopSpeaking() {
  current?.pause();
  current = null;
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
}
