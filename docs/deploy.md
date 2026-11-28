# Running and deploying Kotler AI (free)

Kotler AI has two programs:

| Program | Command | What it is for |
|---|---|---|
| **API server + app** | `uvicorn kotler.server:app` | Landing page, the React dashboard (all screens), Telegram/WhatsApp webhooks, website chat |
| Classic dashboard | `streamlit run app.py` | Optional: the original Streamlit version, handy for ML exploration |

The API server serves the React app itself (after `cd frontend && npm run build`), so **deploying the server
deploys the dashboard too, on the same database as the chats.** Streamlit reads the same SQLite file
(`data/kotler.db`, or `KOTLER_DB_PATH`) only when it runs on the same machine.

## Secrets

Never commit them. Locally: `.streamlit/secrets.toml` (git-ignored) or environment variables.

| Name | Needed for |
|---|---|
| `GEMINI_API_KEY` | all AI replies |
| `TELEGRAM_BOT_TOKEN` | Telegram (from @BotFather) |
| `TELEGRAM_WEBHOOK_SECRET` | Telegram webhook mode (any random string) |
| `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ACCESS_TOKEN` | WhatsApp sending |
| `WHATSAPP_APP_SECRET` | checking Meta's signature |
| `WHATSAPP_VERIFY_TOKEN` | Meta's webhook handshake (any random string) |
| `WHATSAPP_ALLOWED_NUMBERS` | comma-separated test numbers, e.g. `919812345678` |
| `KOTLER_ALLOWED_ORIGINS` | sites allowed to use the chat widget (default `*`) |
| `KOTLER_ADMIN_PASSWORD` | dashboard login. **Required in production** (login is disabled without it) |
| `KOTLER_SECRET_KEY` | optional: signs login cookies and Buy links (default: derived from the password) |
| `YOUTUBE_API_KEY` | social listening on YouTube (free: Google Cloud → enable YouTube Data API v3 → API key) |
| `PUBLIC_BASE_URL` | your public address, e.g. `https://kotler-ai.onrender.com`. Product photos on WhatsApp and Buy buttons on Telegram/WhatsApp need it (the chat apps fetch images from it) |

Generate a random secret: `python -c "import secrets; print(secrets.token_urlsafe(24))"`

## Option A: Telegram with polling (easiest, nothing to host)

Polling means *our* program asks Telegram "any new messages?" in a loop, so no public URL is needed.

1. Telegram → @BotFather → `/newbot` → copy the token.
2. On your laptop or in a GitHub Codespace:

```bash
export TELEGRAM_BOT_TOKEN=...  GEMINI_API_KEY=...
python -m kotler.channels.telegram poll
```

3. Message your bot. In another terminal run `streamlit run app.py` and open **Channels** to watch the chat.

It runs while the terminal runs. Great for learning and demos.

## Option B: GitHub Codespaces (both programs, public URL)

1. On GitHub: **Code → Codespaces → Create codespace**.
2. In its terminal:

```bash
pip install -r requirements.txt
(cd frontend && npm ci && npm run build)
uvicorn kotler.server:app --host 0.0.0.0 --port 8000 &
streamlit run app.py
```

3. In the **Ports** tab, set port 8000 to *Public* and copy its URL.
4. Dashboard: open that URL and log in. Demo store with the website chat: `/store`. Telegram webhook:

```bash
python -m kotler.channels.telegram set-webhook https://YOUR-URL/webhooks/telegram
```

Same machine, same database: the dashboard sees every conversation. Codespaces stop when idle (free hours apply).

## Option C: Render free web service (always-on URL)

1. render.com → sign up with GitHub → **New → Blueprint** → pick this repo. Render reads `render.yaml`
   (free plan, Singapore region, Dockerfile) and asks for two secrets: `KOTLER_ADMIN_PASSWORD` and
   `GEMINI_API_KEY`. (Or: **New → Web Service**, choose the Dockerfile, and add the secrets under **Environment**.)
   The image builds the React app with Node, then serves everything from Python.
2. The first build takes about 10 minutes. On first start the server creates the demo database itself.
3. Open `https://kotler-ai.onrender.com` (Render shows the exact address), log in.

**Sharing it publicly (LinkedIn, CV):**

- Share the landing page and the demo store (`/store`): they need no login.
- For the dashboard, share a demo password, not one you use anywhere else. Anyone with it can use the dashboard,
  but the data is demo data and resets whenever the service restarts.
- Use a Gemini key from a free-tier project with **no billing** attached: the worst a stranger can do is use up
  its daily quota, never cost you money.
- Don't add Telegram or WhatsApp secrets to the public demo.
- Optional: a free uptime monitor (e.g. UptimeRobot) opening `/health` every 10 minutes keeps it awake. One
  service running all month fits in Render's 750 free hours.

4. Point Telegram (`set-webhook`) and Meta (webhook URL `https://YOUR-APP.onrender.com/webhooks/whatsapp`,
   verify token = `WHATSAPP_VERIFY_TOKEN`, subscribe to **messages**) at it.

GitHub Actions builds this exact image on every push and runs it like Render's free plan (512 MB of memory,
production mode): app, store, widget, login rules and ML training are checked inside the real container. Measured:
about 176 MB of memory after training, image 1.16 GB on disk.

**Speed on the free plan** (measured with the same limit, a tenth of one CPU): the server is up about 15 s after it
starts; landing page, store and overview answer in about a second. The ML models (churn, value, COD risk) train in
the background at start-up, about 90 s, so right after a wake-up the Customers page can take up to a minute. Two
settings in the Dockerfile made this work: one thread per math library (`OMP_NUM_THREADS=1`; with more threads the
first Customers visit took 260 s) and `KOTLER_WARM_ML=1` (train at start-up, not on the first visit).

Limits of the free plan: it sleeps after ~15 min idle (the first message wakes it, ~30 s; Telegram retries, and
our de-duplication makes retries harmless), and its disk is **temporary**, so the SQLite file resets on redeploy.
The Streamlit Cloud dashboard is a different machine and won't see these chats. For a learning project that's
fine; a real business would move to a hosted database (e.g. free Postgres) shared by both programs.

## WhatsApp (Meta Cloud API, free test number)

1. developers.facebook.com → **Create app** → Business → add **WhatsApp**.
2. **API Setup**: copy the phone number ID and temporary access token; add your own number(s) as recipients.
3. **App settings → Basic**: copy the app secret.
4. Configure the webhook (Option B or C URL) and subscribe to `messages`.
5. Message the test number from your phone first: the 24-hour window opens and the bot can reply.

The code only ever sends to `WHATSAPP_ALLOWED_NUMBERS`.

## Website widget on any site

```html
<script src="https://YOUR-APP/widget.js" defer></script>
```

Set `KOTLER_ALLOWED_ORIGINS=https://your-shop.com` so other sites can't use your AI quota.
