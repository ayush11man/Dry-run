// Camera, microphone level meter, answer recording, and the interviewer's voice.

export async function openDevices() {
  return navigator.mediaDevices.getUserMedia({
    video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: "user" },
    audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
  });
}

export function stopStream(stream) {
  stream?.getTracks().forEach((t) => t.stop());
}

export function micMeter(stream, onLevel) {
  const Ctx = window.AudioContext || window.webkitAudioContext;
  const ctx = new Ctx();
  const src = ctx.createMediaStreamSource(stream);
  const an = ctx.createAnalyser();
  an.fftSize = 512;
  src.connect(an);
  const buf = new Float32Array(an.fftSize);
  let raf = 0;
  const tick = () => {
    an.getFloatTimeDomainData(buf);
    let s = 0;
    for (const v of buf) s += v * v;
    onLevel(Math.min(1, Math.sqrt(s / buf.length) * 8));
    raf = requestAnimationFrame(tick);
  };
  tick();
  return () => {
    cancelAnimationFrame(raf);
    ctx.close();
  };
}

const TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];

export function startRecording(stream) {
  const audioOnly = new MediaStream(stream.getAudioTracks());
  const mimeType = TYPES.find((t) => window.MediaRecorder?.isTypeSupported?.(t)) || "";
  const rec = new MediaRecorder(audioOnly, mimeType ? { mimeType, audioBitsPerSecond: 64000 } : undefined);
  const chunks = [];
  rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  rec.start(1000);
  return () =>
    new Promise((resolve) => {
      rec.onstop = () => resolve(new Blob(chunks, { type: rec.mimeType || "audio/webm" }));
      rec.state !== "inactive" ? rec.stop() : resolve(new Blob(chunks, { type: rec.mimeType }));
    });
}

// The interviewer reads the question aloud with the browser's built-in voice.
export function speak(text, { onEnd } = {}) {
  const synth = window.speechSynthesis;
  let done = false;
  const finish = () => {
    if (!done) {
      done = true;
      onEnd?.();
    }
  };
  if (!synth) {
    const t = setTimeout(finish, 1500);
    return () => { clearTimeout(t); done = true; };
  }
  synth.cancel();
  const u = new SpeechSynthesisUtterance(text);
  const voices = synth.getVoices();
  u.voice = voices.find((v) => v.lang === "en-IN") || voices.find((v) => v.lang?.startsWith("en-GB"))
    || voices.find((v) => v.lang?.startsWith("en")) || null;
  u.rate = 0.98;
  u.onend = finish;
  u.onerror = finish;
  synth.speak(u);
  // Safety net: some browsers never fire onend
  const words = text.split(/\s+/).length;
  const guard = setTimeout(finish, 2500 + words * 450);
  // Cancelling stops the voice without counting as "finished speaking"
  return () => {
    clearTimeout(guard);
    done = true;
    synth.cancel();
  };
}
