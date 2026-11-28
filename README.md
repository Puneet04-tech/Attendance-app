# QR Attendance System

Rotating-QR class attendance for VIT Bhopal, built from the design document in
`QR_Attendance_System_Design.pdf`.

A teacher opens a session and projects a QR code that **changes every 5 seconds**.
Students scan it with their phone camera and are marked instantly. Because the
code is a signed, time-stepped token, a screenshot forwarded to a friend is
already dead when it arrives.

- **Teacher portal** — create/start/end a session, full-screen rotating QR with a
  countdown ring, live counter and list, manual add/remove, late cutoff, `.xlsx`
  export, email report, session history.
- **Student portal** — Google/institute login, registration number read from the
  email address by regex, in-browser camera scanner, instant result screens,
  personal attendance history and percentage.
- **Honest limits** — rotation defeats photos and delayed forwarding. It cannot
  stop a friend in the same room scanning for an absent classmate; device binding
  flags that case for the teacher to review. See *Security* below.

## Stack

| Layer     | Choice                                                        |
| --------- | ------------------------------------------------------------- |
| Frontend  | React + TypeScript + Vite + Tailwind, installable PWA         |
| Backend   | FastAPI (Python 3.11) + SQLAlchemy, Uvicorn                    |
| Database  | SQLite by default (Postgres in production), `UNIQUE(session, reg)` |
| Cache     | Redis when `REDIS_URL` is set, otherwise in-process TTL cache  |
| QR        | `qrcode.react` (SVG) · `@zxing/browser` for scanning           |
| Export    | `openpyxl`, generated on demand + optional SMTP report        |

## Quick start

```bash
# 1. Backend
python -m venv .venv
.venv/Scripts/activate          # macOS/Linux: source .venv/bin/activate
pip install -r api/requirements-dev.txt

cp .env.example .env            # optional: edit SECRET_KEY etc.

cd api
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```bash
# 2. Frontend (either build it, or run the dev server)
cd web
bun install            # or npm install
bun run build          # emits into api/app/static, served by FastAPI
```

Then open <http://127.0.0.1:8000>. API docs: <http://127.0.0.1:8000/api/docs>.

For frontend hot reload, run `bun run dev` (port 5173) alongside Uvicorn; Vite
proxies `/api` — including the live WebSocket — to port 8000.

A fresh database is seeded with a demo teacher, two courses and a **150-student
roster** so the live counter reads `x / 150`. Sign in from the demo buttons:

| Role    | Email                                    |
| ------- | ---------------------------------------- |
| Teacher | `prof.sharma@vitbhopal.ac.in`            |
| Student | `puneet.24BCE10851@vitbhopal.ac.in`      |
| Student | `rahul.kumar.23BAI10123@vitbhopal.ac.in` |

Local sign-in by email is enabled **only** while `GOOGLE_CLIENT_ID` is empty.

## How the rotating QR works

```
step = floor(server_time / 5)
sig  = HMAC-SHA256(session_secret, "<session_id>.<step>")[:16]
QR   = "ATT1.<session_id>.<step>.<sig>"
```

- `session_secret` is generated per session and never leaves the server.
- The screen rotates every 5 s (that is what kills forwarded screenshots), and
  a token stays accepted for 4 steps → **20 s** of validity. The extra grace is
  for scans queued behind a 150-phone burst, not for relaying: 20 s is far too
  short to photograph a code, send it to an absent friend and have them scan it.
- Only server time is used; phone clocks are ignored.
- Signatures are compared with `hmac.compare_digest` (constant time).
- The token is deliberately *not* single-use: 150 students scan the same code.
  Uniqueness is enforced per `(session_id, reg_no)` instead.

Verification needs no database read (the session snapshot is cached), so 150
simultaneous scans are cheap: the design target is p95 < 300 ms and exactly 150
rows. The scan endpoint is `POST /api/scan` with an idempotent
`INSERT ... ON CONFLICT (session_id, reg_no) DO NOTHING`.

## Registration number regex

```
EMAIL_RE = ^[a-z][a-z._-]*?\.(\d{2}[a-z]{3}\d{4,5})@vitbhopal\.ac\.in$   (case-insensitive)
REG_RE   = ^\d{2}[A-Z]{3}\d{4,5}$
```

`puneet.24BCE10851@vitbhopal.ac.in` → `24BCE10851`. The whole string is anchored,
so `...@vitbhopal.ac.in.evil.com`, a missing `@`, a wrong domain or too few digits
are all rejected instead of guessed. The extracted value must also match the
signed-in account *and* exist on the course roster before a scan is accepted.

The stream part is any three letters (BAI, BCE, BCY, MIP, …) and the year part
is any two digits, so a new branch or a new admission batch needs no code
change. Case never creates a second student: `24bce10851` and `24BCE10851` are
the same account and the same row.

Lists built from attendance — the teacher's marked-student table, the live feed
and the `.xlsx` export — are sorted like the class register: batch year first
(23 → 24 → 25 → 26), then stream alphabetically inside the batch, then the
registration number numerically.

## API

| Method | Endpoint                        | Role    | Purpose                                  |
| ------ | ------------------------------- | ------- | ---------------------------------------- |
| GET    | `/api/config`                   | any     | Login screen configuration               |
| POST   | `/api/auth/google`              | any     | Verify Google ID token, enforce domain   |
| POST   | `/api/auth/dev`                 | any     | Local sign-in while Google is unset      |
| GET    | `/api/me`                       | any     | Current user                             |
| GET    | `/api/courses`                  | teacher | Courses + roster size                    |
| POST   | `/api/sessions`                 | teacher | Create + start a session                 |
| GET    | `/api/sessions`                 | teacher | Session history                          |
| GET    | `/api/sessions/{id}`            | teacher | Detail + attendance rows                 |
| GET    | `/api/sessions/{id}/qr`         | teacher | Current token, `scan_url`, `expires_in_ms` |
| POST   | `/api/sessions/{id}/end`        | teacher | Close session, export + email report     |
| GET    | `/api/sessions/{id}/attendance` | teacher | Counter snapshot (polling fallback)      |
| GET    | `/api/sessions/{id}/scan-log`   | teacher | Audit trail of scan attempts             |
| POST   | `/api/sessions/{id}/manual`     | teacher | Manual add/remove (audited)              |
| GET    | `/api/sessions/{id}/export.xlsx`| teacher | Download the workbook, sorted by class roll |
| WS     | `/api/sessions/{id}/live`       | teacher | Pushes counter + list when it changes    |
| POST   | `/api/scan`                     | student | `{token, reg_no, device_id}` → idempotent |
| GET    | `/api/me/attendance`            | student | History + percentage per course          |

Errors are meaningful on purpose: `410` expired QR (the app keeps scanning),
`403` reg-number mismatch / not enrolled, `409` session ended, `429` rate limited.

## Testing

```bash
cd api
../.venv/Scripts/python.exe -m pytest      # macOS/Linux: ../.venv/bin/python -m pytest
```

- `test_regex.py` — the full matrix from the design document (accepted and rejected).
- `test_qr_token.py` — current, previous, expired, tampered, wrong session, forged prefix.
- `test_scan_flow.py` — end-to-end: present, duplicate, expired, forged, wrong reg,
  off-roster, late cutoff, ended session, manual override, export, audit log,
  role separation, student history.
- `test_load.py` — starts a real Uvicorn server, fires **150 concurrent scans**
  and asserts zero failures and exactly 150 rows; a 12-request retry burst must
  still leave one row.

## Configuration

All settings are environment variables (see `.env.example`). The ones that matter:

| Variable                | Default                      | Notes                                        |
| ----------------------- | ---------------------------- | -------------------------------------------- |
| `DATABASE_URL`          | SQLite in the repo root      | Use `postgresql+psycopg://…` in production   |
| `SECRET_KEY`            | insecure dev value           | **Set this before deploying**                |
| `REDIS_URL`             | unset (memory cache)         | Set for multi-worker deployments             |
| `GOOGLE_CLIENT_ID`      | unset                        | Blank ⇒ local demo sign-in                   |
| `ALLOWED_DOMAIN`        | `vitbhopal.ac.in`            | Only institute accounts may sign in          |
| `TEACHER_EMAILS`        | `prof.sharma@vitbhopal.ac.in`| Comma-separated; these accounts get `/teacher` |
| `PUBLIC_BASE_URL`       | unset (request origin)       | Origin inside the scanned QR link — must be reachable by phones |
| `QR_STEP_SECONDS`       | `5`                          | QR rotation period                           |
| `QR_VALID_STEPS`        | `4`                          | 5 s on screen, 20 s accepted (burst grace)    |
| `SCAN_IP_RATE_PER_MINUTE` | `3000`                     | One class often shares one NAT address       |
| `LOGIN_RATE_PER_MINUTE` | `300`                        | Sign-ins per IP; a lab shares one address    |
| `LATE_AFTER_MINUTES`    | `10`                         | Default cutoff, overridable per session      |
| `SMTP_*`, `EMAIL_FROM`  | unset                        | Enables the email report; export works regardless |

### Google sign-in

1. Create an OAuth **Web** client in Google Cloud, authorised origin
   `http://127.0.0.1:8000` (and your deployed HTTPS origin).
2. Put the client id in `GOOGLE_CLIENT_ID`. `DEV_AUTH` then defaults to off.
3. Roles: an email in `TEACHER_EMAILS` becomes a teacher; an email matching the
   registration regex becomes a student; anything else is refused.

## Scanning from a phone (why `localhost` does nothing)

The QR encodes a **link**, `https://<origin>/s/ATT1.<session>.<step>.<sig>`, so
any phone camera app opens the attendance page and marks the student — no app,
and no camera permission. That link is built from `PUBLIC_BASE_URL`, or from the
origin the teacher's browser used when that variable is unset.

That is why scanning against a laptop does nothing:

| What you open on the laptop | What the phone gets | Result |
| --------------------------- | ------------------- | ------ |
| `http://127.0.0.1:8000`     | `http://127.0.0.1:8000/s/…` | Phone's *own* loopback — nothing there. The projector shows an amber warning. |
| `http://192.168.1.5:8000`   | `http://192.168.1.5:8000/s/…` | Works on the same Wi-Fi, **but** the in-app camera stays blocked (browsers only allow cameras on `https://` or `localhost`). |
| `https://….ngrok-free.app`  | `https://…/s/…`    | Works everywhere, including the in-app scanner. |

So you do **not** have to deploy to test on real phones — any reachable HTTPS
origin will do. Pick one:

```bash
# A. Tunnel to the running local server (easiest, HTTPS included)
cloudflared tunnel --url http://127.0.0.1:8000     # or: ngrok http 8000
# copy the https URL it prints into .env
#   PUBLIC_BASE_URL=https://that-url
# then restart uvicorn

# B. Same Wi-Fi, no tunnel — the link flow still works, the camera does not
PUBLIC_BASE_URL=http://192.168.1.5:8000 uvicorn app.main:app --host 0.0.0.0 --port 8000
# find the address with: ipconfig   (Windows) / ifconfig | grep inet (macOS/Linux)
# Windows will ask to allow Python through the firewall the first time

# C. Deploy (see below) and set PUBLIC_BASE_URL to the deployed https URL
```

Notes:

- The screen rotates every 5 s and each code stays valid for 20 s. A student's
  *first* visit on a cold cache can lose that race; ask them to open the app once
  before class (it installs as a PWA), and scanning is instant afterwards.
  Expiry shows a clear message instead of a silent failure.
- Sign-in persists for a week per phone, so the link is a single tap in class.
- If the phone opens the link while a teacher account is signed in, it is sent
  to the teacher portal instead — use a student account on student phones.

## Deploying to Render

`render.yaml` is a Render Blueprint: it creates one **free** Python web service
and needs no Docker step. The database is deliberately not declared there:
Render's free Postgres is deleted after 30 days, so the blueprint expects a free
[Neon](https://neon.tech) project instead (free plan, never expires).

1. Push this folder to a GitHub repository.
2. Create a free Neon project (any region; Singapore matches the service) and
   copy its connection string. Use the `psycopg` form and keep `sslmode=require`:
   `postgresql+psycopg://user:pass@host/db?sslmode=require`.
3. Render dashboard → **New → Blueprint** → pick the repository → **Apply**.
   Render runs `scripts/render-build.sh`, which installs Bun, builds the React
   app into `api/app/static` and installs `api/requirements.txt`, then starts
   `uvicorn app.main:app` on Render's `$PORT`. It also asks for `DATABASE_URL`
   (the Neon string) — paste it there, never into the repository.
4. Done. Render generates `SECRET_KEY`, and `PUBLIC_BASE_URL` falls back to
   Render's own `https://<service>.onrender.com` — so the QR code already encodes
   a link phones can open. Set `PUBLIC_BASE_URL` yourself only for a custom domain.

Worth knowing on the free plan:

- The service sleeps after ~15 minutes idle; the next request takes 30–60 s to
  wake it. Open the app once before class so students never see that delay.
- Neon free autosuspends after ~5 minutes idle; the first query then takes about
  a second. The scan endpoint retries, so a student sees a short wait, not an error.
- Neon free is 0.25 vCPU. The scan path is built for that: token verification
  never touches the database, the session snapshot is cached, and marking is one
  conditional `INSERT`.
- Outbound SMTP is blocked on Render's free plan, so the emailed report is
  skipped there; the `.xlsx` export still works.
- Keep **one** Uvicorn worker (the start command does): the live counter uses
  in-process WebSocket fan-out, so a second worker would split the classroom.
- Render terminates TLS, so the in-app camera scanner works without any extra
  setup, and `--proxy-headers` keeps request URLs https.

### Keeping the free instance awake (optional)

Render stops a free service after ~15 minutes without traffic; the next request
then waits 30–60 s. **The app cannot wake itself** — while it sleeps the
container is stopped, so an in-process timer would never run. The ping has to
come from outside, which is what `.github/workflows/keep-alive.yml` does: a
GitHub Actions schedule that calls `/api/health` every 10 minutes, from the same
repository you already push to, with no account or secret to set up.

- **It only runs 9:30 AM – 6:00 PM IST** (04:00–12:30 UTC), so the service is
  awake for class hours and free to sleep overnight. Runs GitHub delays past
  6:00 PM are skipped by an in-workflow IST check, so a late wake-up job does
  not keep the instance up all evening. A manual **Run workflow** always pings.
- Nothing to configure: the default target is `https://attendance-app-5jac.onrender.com`.
  For another URL, add a repository variable `APP_URL`
  (Settings → Secrets and variables → Actions → Variables).
- Test it immediately from **Actions → Keep the free Render instance awake →
  Run workflow** instead of waiting for the cron.
- It runs every 10 minutes, not 14: GitHub's scheduler is often a few minutes
  late, and 14 + a delay can cross Render's 15-minute threshold. Change both
  `cron:` lines to `*/14` if you prefer.
- The first request after 6:00 PM (or before 9:30 AM) pays Render's 30–60 s cold
  start; the app itself is unchanged.
- GitHub pauses scheduled workflows in a repository with no activity for 60
  days, and schedules can be delayed under load. If the app must never sleep,
  point a free uptime monitor (cron-job.org, UptimeRobot) at the same
  `/api/health` URL as a second pinger.
- With the 9:30–6:00 window the service runs ~8.5 h a day, about 260 of the
  750 free instance hours a month — plenty of headroom for the odd late scan.

On any other Python host, build the frontend once and serve a single process:

```bash
cd web && bun install && bun run build && cd ..
cd api && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers
```

Set `DATABASE_URL` (Postgres), `SECRET_KEY` and `GOOGLE_CLIENT_ID` there.
**HTTPS is mandatory** — browsers refuse camera access on plain HTTP outside
localhost.

## Security notes

- Only institute-domain accounts can sign in; the registration number always
  comes from the authenticated email, never from the client.
- Device binding: a device that marks two different students in one session is
  recorded and flagged for review (soft check, never a silent block).
- Every scan attempt — accepted, expired, forged, off-roster — is written to
  `scan_log`.
- Per-user and per-IP rate limits protect `/api/scan`; `/api/sessions/{id}/qr`
  and the live socket are teacher-only.
- Session JWTs live in `localStorage`. That keeps the API stateless; if you need
  stronger XSS resistance, move to httpOnly cookies plus CSRF tokens.
- The rotating QR does not stop a classmate in the same room scanning for an
  absent friend, or a live video stream of the projector. The layered flags make
  it impractical rather than impossible — the realistic goal from the design doc.

## Project layout

```
api/
  app/
    main.py           FastAPI app, SPA fallback, startup seeding
    config.py         environment settings
    models.py         users, courses, enrollments, class_sessions, attendance, scan_log
    auth.py           Google/dev identity, JWT, role guards
    qr_token.py       rotating HMAC token make/verify
    regex_utils.py    institute email → registration number
    session_cache.py  cached session snapshot for the hot path
    ratelimit.py      per-user / per-IP counters
    export.py         openpyxl workbook builder (roll order: batch → stream → number)
    mailer.py         optional SMTP report
    seed.py           demo teacher, courses, 150-student roster
    routes/           auth, sessions (+ WebSocket, export, manual), scan, me
    tests/            regex, token, end-to-end, 150-concurrent-load
web/
  src/
    pages/            Login, TeacherHome, TeacherSession, ScanPage, MyAttendance
    components/       Shell, QrDisplay, Scanner, ui primitives
    api.ts auth.tsx hooks.ts types.ts
```

## Known scope limits

- The admin portal (CSV roster upload, teacher assignment, device reset) is the
  "later" phase in the design doc and is not implemented; rosters live in the
  database (seeded here, or via CSV import at the SQL layer).
- The end-of-session email report is sent only when SMTP is configured; the
  download always works.
- Excel export is generated per request rather than by a separate worker process;
  at one class per minute this is far cheaper than running a queue.
