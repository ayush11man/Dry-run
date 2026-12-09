// Talks to the Python server. Each browser gets an anonymous id (no login needed);
// your practice history is tied to it.
function clientId() {
  let id = null;
  try {
    id = localStorage.getItem("dryrun-client");
    if (!id) {
      id = crypto.randomUUID();
      localStorage.setItem("dryrun-client", id);
    }
  } catch {
    id = window.__dryrunClient || (window.__dryrunClient = crypto.randomUUID());
  }
  return id;
}

async function call(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { "X-Client-Id": clientId(), ...(options.headers || {}) },
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch { /* not JSON */ }
    throw new Error(msg);
  }
  return res.json();
}

const json = (body) => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  health: () => call("/api/health"),
  create: (setup) => call("/api/interviews", json(setup)),
  calibrate: (id, observations) => call(`/api/interviews/${id}/calibration`, json({ observations })),
  upload(id, index, audioBlob, frames, duration) {
    const fd = new FormData();
    const ext = audioBlob.type.includes("ogg") ? "ogg" : audioBlob.type.includes("mp4") ? "m4a" : "webm";
    fd.append("audio", audioBlob, `answer.${ext}`);
    fd.append("vision_data", JSON.stringify({ frames }));
    fd.append("duration", String(duration));
    return call(`/api/interviews/${id}/answers/${index}`, { method: "POST", body: fd });
  },
  finish: (id) => call(`/api/interviews/${id}/finish`, { method: "POST" }),
  get: (id) => call(`/api/interviews/${id}`),
  list: () => call("/api/interviews"),
  remove: (id) => call(`/api/interviews/${id}`, { method: "DELETE" }),
  reportUrl: (id) => `/api/interviews/${id}/report.html?client=${encodeURIComponent(clientId())}`,
};
