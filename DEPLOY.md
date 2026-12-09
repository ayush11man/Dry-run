# Deploying Dry Run

## How it's built

```
 Browser (React)                               Server (one Python process)
 ─────────────────────────────                 ─────────────────────────────────────
 webcam ─► MediaPipe (WebAssembly)             FastAPI
           face + posture numbers ─────────►     /api/interviews      questions (Gemini)
 mic ────► MediaRecorder (Opus audio) ─────►     /api/.../answers     queue ─► Whisper (CPU)
 speech synthesis reads questions                 /api/.../finish      Gemini grading ─► scores
 report page ◄──────────────────────────────     SQLite (interviews, results)
```

Video never leaves the browser. The server gets the face/posture numbers, the answer audio (deleted after transcription unless `KEEP_AUDIO=1`) and sends transcripts to Gemini.

## Option A: on your laptop (for the demo and viva)

```powershell
pip install -r requirements.txt
python 3_run_web.py
```

This opens http://localhost:8000. Camera and microphone work on `localhost` without HTTPS.

**Sharing it with others for a demo:** browsers only allow the camera on **https** pages. The quickest free way to get an https link to your laptop is a Cloudflare quick tunnel:

```powershell
winget install Cloudflare.cloudflared
cloudflared tunnel --url http://localhost:8000
```

It prints an `https://….trycloudflare.com` link that anyone can open while your laptop is running.

## Option B: Render (from GitHub)

The repository includes `render.yaml`, a Render Blueprint for one Docker web service.

1. Sign in at https://dashboard.render.com with GitHub.
2. Choose **New → Blueprint**, pick this repository and confirm.
3. When asked, paste your `GEMINI_API_KEY`. Render builds the Docker image (the first build takes several minutes) and gives you an `https://….onrender.com` link. Camera and microphone work there because it's HTTPS.

The Blueprint starts on the **free** plan (0.1 CPU, 512 MB RAM) with `WHISPER_MODEL=tiny.en` so it fits in memory. On the free plan:

- the service sleeps after 15 minutes without visitors, and the first visit after that takes about a minute to wake it;
- transcription is slow on 0.1 CPU, so the report takes noticeably longer than on a laptop;
- the disk isn't kept, so practice history is wiped whenever the service restarts or redeploys.

For a smooth demo, switch the service to the `1c-2g` plan in the Render dashboard, set `WHISPER_MODEL` to `base.en` and redeploy. For history that survives restarts, add a persistent disk mounted at `/var/lib/dryrun` (paid plans only).

Vercel isn't suitable for this server: it runs short-lived functions, while Dry Run needs one long-running process for the Whisper queue and its SQLite file.

## Option C: any server with Docker

Any machine with Docker, at least **2 vCPU and 4 GB RAM** (Whisper `base.en` uses roughly 1 GB):

```bash
docker build -t dryrun .
docker run -d --name dryrun -p 8000:8000 \
  -e GEMINI_API_KEY=your_key \
  -v dryrun-data:/var/lib/dryrun \
  --restart unless-stopped dryrun
```

Put it behind HTTPS. On a VM, the simplest option is Caddy (`caddy reverse-proxy --from yourdomain.in --to localhost:8000`), which gets a certificate automatically. Platforms that run Docker images with HTTPS built in (Render, Railway, Fly.io, Google Cloud Run, Azure Container Apps) also work. Check whether your college or the GitHub Student Developer Pack gives cloud credits.

Settings (environment variables):

| Variable | Default | What it does |
|---|---|---|
| `GEMINI_API_KEY` | – | Without it, questions come from the built-in bank and grading is keyword-based |
| `GEMINI_MODEL` / `GEMINI_FALLBACK_MODEL` | gemini-3.6-flash / gemini-3.5-flash-lite | Update when Google renames models |
| `WHISPER_MODEL` | base.en | `small.en` is more accurate but about 3× slower |
| `TRANSCRIBE_WORKERS` | 1 | Parallel transcriptions; about 1 per 2 vCPU |
| `MAX_INTERVIEWS_PER_DAY` | 15 | Per browser |
| `MAX_INTERVIEWS_GLOBAL_PER_DAY` | 200 | Whole server, protects your Gemini quota |
| `KEEP_AUDIO` | 0 | `1` keeps answer audio (needed for the Chapter 8 dataset) |
| `DRYRUN_DB` | data/app.db | SQLite location; put it on a persistent volume |

## Is it deployable? Honest assessment

**Ready for:** a college demo, a class or placement-cell pilot, and a small public beta (tens of users a day) on one server. The architecture suits this: the heavy video work runs in each user's browser, so the server only transcribes audio and makes 2 Gemini calls per interview.

**Already in place:** one-container deploy, health check, input limits (audio size, question count, text lengths), per-browser and global daily limits, audio deleted after use, interviews private to the browser that made them, and graceful fallbacks when Gemini, Whisper or the face model are unavailable.

**Fix before opening it to the public:**

1. **Gemini plan.** The free tier allows only a few dozen requests a day, which means a handful of interviews. Use a paid key. Also check Google's terms for the free tier, which may allow Google to use the data, so it isn't suitable for real users' answers.
2. **Accounts.** History is tied to a random ID in the browser. Clearing site data loses it, and anyone holding the link and that ID could read the report. Add real sign-in (Google sign-in or college email) if strangers will use it.
3. **Abuse limits by IP.** Daily limits are per browser ID, which a script can fake. Add per-IP rate limiting at the proxy (Caddy and Nginx both do this).
4. **Privacy notice and consent.** You're processing people's voice and transcripts. Show a short consent screen and a privacy page, and keep data only as long as needed. India's DPDP Act 2023 applies to this kind of personal data.
5. **Backups.** Copy the SQLite file daily, or move to PostgreSQL (only `server/store.py` changes).

**Scaling limits:** transcription on CPU is the bottleneck. One worker on 2 vCPU handles roughly one answer at a time, at several seconds per minute of audio. Measure it with a load test before promising numbers. For hundreds of simultaneous users, run transcription workers separately (a job queue such as RQ or Celery), use a GPU, or switch to a hosted speech-to-text API.

**Browser support:** built for desktop Chrome and Edge, and tested in Chrome. Safari records audio as MP4/AAC, which the server's decoder handles in tests but hasn't been tried on a real Mac or iPhone. Phones work but are cramped for a video interview.
