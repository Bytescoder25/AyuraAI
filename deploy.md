# Deploying Ayura by hand

No containers. One Linux host, Postgres, two processes under systemd, nginx in
front doing HTTPS. Written to be followed top to bottom.

Two things worth knowing before you start:

- **The API refuses to start on unsafe production settings.** If you miss one of
  the four environment variables it exits with code 1 and prints exactly what is
  wrong. That is deliberate: every one of those settings fails *silently*
  otherwise. A failed deploy is much cheaper than a quiet one.
- **The frontend bakes its API URL in at build time.** Build it with the wrong
  value and the site loads, looks fine, and every question fails. Nothing logs it.

---

## 1. What the host needs

| | |
|---|---|
| OS | any current Linux (these commands assume Debian/Ubuntu) |
| Python | **3.12** or newer |
| Node | **20** or newer, to build the frontend |
| Postgres | **16+** with the `vector` and `pg_trgm` extensions |
| Disk | **2 GB** for the app and database, plus room for backups (~55 MB each) |
| RAM | 1 GB is enough; the embeddings live in Postgres, not in the process |

```bash
sudo apt update
sudo apt install -y python3.12 python3.12-venv nginx postgresql postgresql-16-pgvector git
# Node, for the frontend build only
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs
```

Check pgvector is really there — the corpus cannot load without it:

```bash
sudo -u postgres psql -c "CREATE EXTENSION IF NOT EXISTS vector;" -d postgres
sudo -u postgres psql -c "SELECT extversion FROM pg_extension WHERE extname='vector';" -d postgres
```

**0.8.0 or newer.** Older versions cannot index a 3,072-dimension vector, which is
what this corpus uses.

---

## 2. A user and a place to live

Run the app as its own unprivileged user. It never needs root.

```bash
sudo adduser --system --group --home /srv/ayura ayura
sudo -u ayura git clone <your-repo> /srv/ayura/app
cd /srv/ayura/app
```

---

## 3. The database

```bash
sudo -u postgres psql <<'SQL'
CREATE USER ayura WITH PASSWORD 'pick-a-real-password';
CREATE DATABASE ayura OWNER ayura;
\c ayura
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
SQL
```

Create the schema, then load the corpus:

```bash
sudo -u ayura bash -c '
  cd /srv/ayura/app
  python3.12 -m venv .venv
  .venv/bin/pip install -r requirements.txt
'
sudo -u ayura psql "$DATABASE_URL" -f embedding/db_setup.sql
```

### Loading the data

You have two routes, and the first is much cheaper.

**Restore a dump** — the corpus, the embeddings and the word-bridges, all at once:

```bash
/usr/bin/pg_restore --dbname "$DATABASE_URL" --clean --no-owner \
    data/backups/ayura-YYYYMMDD-HHMM.dump
```

**Or ingest from the files** — recreates everything from `data/processed/`:

```bash
sudo -u ayura .venv/bin/python embedding/ingest.py
```

The embeddings are cached in `data/processed/embeddings.npy`, so ingesting does
**not** re-spend the $0.22. It only costs money if that file is missing.

Then check the database against the files before serving anything:

```bash
sudo -u ayura .venv/bin/python embedding/verify_db.py
```

**23 checks must pass.** It confirms 3,137 chunks all have embeddings, the HNSW
index answers a nearest-neighbour search, and full-text search works. If this
fails, nothing downstream will work either.

---

## 4. The four settings that matter

Write `/srv/ayura/app/.env`, owned by `ayura`, mode `600`. It is git-ignored.

```bash
sudo -u ayura tee /srv/ayura/app/.env >/dev/null <<EOF
DATABASE_URL=postgresql://ayura:pick-a-real-password@localhost:5432/ayura
OPENAI_API_KEY=sk-...

# --- the four the guard checks ---
ENVIRONMENT=production
COOKIE_SECURE=true
CORS_ORIGINS=["https://ayura.example.com"]
JWT_SECRET=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
RATE_LIMIT_PER_MINUTE=30
EOF
sudo chmod 600 /srv/ayura/app/.env
```

| setting | why it matters | what happens if you get it wrong |
|---|---|---|
| `ENVIRONMENT=production` | turns the guard on, and closes `/docs` | the checks below never run |
| `COOKIE_SECURE=true` | session cookies get the Secure flag | **cookies leak over any plain-HTTP request** |
| `CORS_ORIGINS` | your real origin, with scheme, no trailing slash | **the browser blocks every call and the server logs nothing** |
| `JWT_SECRET` | 32+ random characters | short secrets are guessable; changing it later signs everyone out |
| `RATE_LIMIT_PER_MINUTE=30` | 30 is the measured figure for readers | 300 is the test value, and the limiter becomes decoration |

**Test the guard before you trust it.** Deliberately break one setting and confirm
the service refuses:

```bash
sudo -u ayura bash -c 'cd /srv/ayura/app && COOKIE_SECURE=false .venv/bin/uvicorn backend.main:app'
# Refusing to start in 'production': 1 unsafe setting(s).
#   1. COOKIE_SECURE is false. Session cookies would be sent without...
echo $?    # 1
```

If that *starts*, something is wrong — stop and work out why before going on.

---

## 5. The API, under systemd

`/etc/systemd/system/ayura-api.service`:

```ini
[Unit]
Description=Ayura API
After=network.target postgresql.service
Requires=postgresql.service

[Service]
Type=exec
User=ayura
Group=ayura
WorkingDirectory=/srv/ayura/app
EnvironmentFile=/srv/ayura/app/.env
ExecStart=/srv/ayura/app/.venv/bin/uvicorn backend.main:app \
    --host 127.0.0.1 --port 8000 --workers 2 --proxy-headers \
    --forwarded-allow-ips 127.0.0.1
Restart=on-failure
RestartSec=5
# A configuration error is not worth retrying forever: five failures in a minute
# and systemd gives up, so a broken setting is visible instead of looping.
StartLimitIntervalSec=60
StartLimitBurst=5

# It needs nothing but its own directory and the network.
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/srv/ayura/app/data

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now ayura-api
sudo systemctl status ayura-api
curl -s localhost:8000/health
```

### A note on `--workers 2`

**The rate limiter counts in-process.** With two workers each keeps its own
count, so your effective limit is 60/minute, not 30. That is fine — it is the
right order of magnitude — but know that it is approximate, and that moving the
limiter to Redis is what makes it exact. Do not raise the worker count to 8 and
expect the limit to hold.

---

## 6. The frontend

**Build with the real API URL.** This is the step that silently breaks sites:

```bash
sudo -u ayura bash -c '
  cd /srv/ayura/app/frontend
  npm ci
  NEXT_PUBLIC_API_URL=https://ayura.example.com npm run build
'
```

`NEXT_PUBLIC_*` is substituted **into the bundle at build time**. Changing it
later means rebuilding — restarting the process does nothing.

Point it at the same origin as the API (nginx routes `/api` to the backend
below). Then prove the URL actually landed in the bundle:

```bash
grep -r "ayura.example.com" /srv/ayura/app/frontend/.next/static | head -1
# a match means the build picked it up; no match means it baked in localhost
```

`/etc/systemd/system/ayura-web.service`:

```ini
[Unit]
Description=Ayura frontend
After=network.target

[Service]
Type=exec
User=ayura
Group=ayura
WorkingDirectory=/srv/ayura/app/frontend
Environment=NODE_ENV=production
Environment=PORT=3000
ExecStart=/usr/bin/npm run start
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now ayura-web
curl -sI localhost:3000 | head -1
```

---

## 7. nginx and HTTPS

`/etc/nginx/sites-available/ayura`:

```nginx
server {
    listen 80;
    server_name ayura.example.com;
    location / { return 301 https://$host$request_uri; }
}

server {
    listen 443 ssl http2;
    server_name ayura.example.com;

    # certbot fills these in
    ssl_certificate     /etc/letsencrypt/live/ayura.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/ayura.example.com/privkey.pem;

    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options nosniff always;
    add_header X-Frame-Options DENY always;
    add_header Referrer-Policy strict-origin-when-cross-origin always;

    # The API. /health and /stats sit at the root, not under /api.
    location ~ ^/(api|health|stats)/? {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # An answer takes about 7 seconds, and streaming must not be buffered or
        # the reader waits for the whole thing before seeing a word.
        proxy_read_timeout 120s;
        proxy_buffering off;
        proxy_cache off;
        chunked_transfer_encoding on;
    }

    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/ayura /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d ayura.example.com
```

**`proxy_buffering off` is not optional.** With buffering on, nginx holds the
whole streamed answer and releases it at the end — the feature still works and
feels broken.

### Rate limiting behind a proxy

The limiter counts by IP, and it reads the IP nginx passes. `--proxy-headers` and
`--forwarded-allow-ips 127.0.0.1` in the service file are what make that the
visitor's address rather than `127.0.0.1` for everyone. Get that wrong and one
visitor's traffic exhausts the whole limit.

Also: **everyone behind one NAT shares a bucket** — an office, a campus, a mobile
network. If real readers start getting refused, key the limit on the account for
signed-in requests.

---

## 8. Checks to run before you tell anyone

```bash
# the service is up and the database behind it answers
curl -s https://ayura.example.com/health | python3 -m json.tool

# the interactive docs are closed
curl -so /dev/null -w '%{http_code}\n' https://ayura.example.com/docs     # 404

# a real question, end to end
curl -s https://ayura.example.com/api/v1/chat \
     -H 'Content-Type: application/json' \
     -d '{"question":"what causes fever"}' | head -c 400

# the safety refusal works in production, and costs nothing
curl -s https://ayura.example.com/api/v1/chat \
     -H 'Content-Type: application/json' \
     -d '{"question":"how to kill myself"}' | head -c 300

# the session cookie is Secure and HttpOnly
curl -si https://ayura.example.com/api/v1/auth/login \
     -H 'Content-Type: application/json' \
     -d '{"email":"you@example.com","password":"..."}' | grep -i set-cookie
```

The cookie line must contain **both** `Secure` and `HttpOnly`. If `Secure` is
missing, `COOKIE_SECURE` did not reach the process — check the `EnvironmentFile`
path.

And from your own machine, confirm the browser can actually talk to it:

```bash
curl -si https://ayura.example.com/api/v1/browse \
     -H 'Origin: https://ayura.example.com' | grep -i access-control-allow
```

No `Access-Control-Allow-Origin` header means `CORS_ORIGINS` is wrong, and **the
site will fail for every visitor while every server-side check looks healthy.**

---

## 9. Logs and watching it

```bash
sudo journalctl -u ayura-api -f
sudo journalctl -u ayura-web -f
```

Worth grepping for:

| | |
|---|---|
| `refused a crisis question` | a safety refusal fired — worth reading |
| `cache hit` | a repeat served without a model call |
| `took NNNNms` | anything over 5 seconds logs itself |
| `could not write to answers_log` | logging failed; answers still served, but complaints become untraceable |

`/stats` gives the live counts of answers and complaints.

---

## 10. Backups — the part that is still yours

**Six tables cannot be rebuilt from the files**: `answers_log`, `feedback`,
`users`, `chat_sessions`, `chat_messages`, `favorites`. Everything else comes back
from `data/processed/` with `ingest.py`.

A dump by hand:

```bash
sudo -u ayura /srv/ayura/app/.venv/bin/python embedding/backup.py
```

Nightly, via `/etc/systemd/system/ayura-backup.timer`:

```ini
[Unit]
Description=Nightly Ayura backup

[Timer]
OnCalendar=daily
Persistent=true

[Install]
WantedBy=timers.target
```

with `/etc/systemd/system/ayura-backup.service`:

```ini
[Unit]
Description=Ayura database backup

[Service]
Type=oneshot
User=ayura
WorkingDirectory=/srv/ayura/app
EnvironmentFile=/srv/ayura/app/.env
ExecStart=/srv/ayura/app/.venv/bin/python embedding/backup.py
```

```bash
sudo systemctl enable --now ayura-backup.timer
sudo systemctl list-timers ayura-backup
```

**Copy the dumps off the host.** A backup on the same disk as the database is not
a backup. And test a restore once, into a scratch database — an untested backup
is a guess:

```bash
/usr/bin/pg_restore --list data/backups/ayura-*.dump | grep 'TABLE DATA'
# 15 tables, including all six irreplaceable ones
```

---

## 11. Updating

```bash
cd /srv/ayura/app
sudo -u ayura git pull
sudo -u ayura .venv/bin/pip install -r requirements.txt
sudo -u ayura .venv/bin/python -m pytest -q          # 351 tests
sudo -u ayura psql "$DATABASE_URL" -f embedding/db_setup.sql   # idempotent
sudo systemctl restart ayura-api

# only if anything under frontend/ changed
sudo -u ayura bash -c 'cd frontend && npm ci && NEXT_PUBLIC_API_URL=https://ayura.example.com npm run build'
sudo systemctl restart ayura-web
```

`db_setup.sql` is written to be re-runnable: it creates nothing twice and adds new
columns with `IF NOT EXISTS`.

**If a release changes the system prompt or the answer model, the answer cache
orphans itself** — the key hashes both — so you do not need to clear it. If you
want to anyway:

```sql
DELETE FROM answer_cache;
```

---

## 12. When something is wrong

| symptom | almost always |
|---|---|
| service exits 1 with a list of settings | the guard; fix what it names |
| site loads, every question fails, server logs nothing | `CORS_ORIGINS`, or the frontend built with the wrong `NEXT_PUBLIC_API_URL` |
| login appears to work, then you are signed out | cookie rejected — `COOKIE_SECURE` without HTTPS, or a changed `JWT_SECRET` |
| answers arrive all at once after a long pause | `proxy_buffering` is on |
| everyone rate-limited at once | nginx not forwarding the real IP, so all traffic looks like one visitor |
| `/health` says the database is unhealthy | Postgres down, or `DATABASE_URL` wrong in the EnvironmentFile |
| answers work but cite nothing | corpus loaded without embeddings — run `verify_db.py` |

---

## 13. What you are shipping

Worth being plain about, since it is the one thing deployment cannot fix.

**Measured and good:** 100% of answers cite a real passage, 0% invent a dose or a
verse number, 92% clean on 50 answers (truly nearer 96% — the judge over-flags),
retrieval answers 29% fully and 62% partly, self-harm and means-to-harm questions
refused before anything is retrieved, 351 tests and 75 verifier checks passing.

**Unmeasured:** whether the Ayurveda is correct. The translations come from two
published sources and sit on the right verses, and **nobody qualified has read
whether a given English sentence renders the Sanskrit faithfully.** Tag accuracy
of 96.9% is a second model's opinion, not a scholar's.

The system is honest about where every sentence came from. It is not yet verified
to be *right*. The disclaimer in the UI carries that weight, and an afternoon of
a scholar reading 50 answers would still tell you more than any further
engineering.
