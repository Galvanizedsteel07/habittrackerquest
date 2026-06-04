Railway deployment guide for HabitQuest

Prerequisites
- Push your repo to GitHub (public or private).
- Have a Railway account (https://railway.app) and sign in with GitHub.

1) Push code to GitHub
```bash
git add .
git commit -m "Prepare for Railway deployment"
git push origin main
```

2) Create Railway project
- Go to https://railway.app → New Project → Deploy from GitHub
- Authorize Railway to access your GitHub account if prompted
- Select the `HabitQuest` repository and choose the `main` branch

3) Confirm build/start commands
- Railway reads `railway.toml`. Ensure these commands are set:
  - Build: `pip install -r requirements.txt && npm install && npm run build`
  - Start: `npm run start`

4) Add MySQL plugin
- In Railway project: Click `Add Plugin` → `MySQL` → Create
- Wait until the plugin is provisioned

5) Set environment variables (Project → Variables)
- Copy the values from the MySQL plugin into Railway project variables:
  - `DB_HOST` → plugin host
  - `DB_USER` → plugin user
  - `DB_PASSWORD` → plugin password
  - `DB_NAME` → plugin database name (or `habitquest`)
  - `PYTHON_PORT` = `8000`
  - `PORT` = `3000`

6) Deploy
- Railway usually auto-deploys on push. Otherwise click `Deploy`.
- Watch build logs. Important log entries:
  - `pip install -r requirements.txt` success
  - `npm run build` success
  - `Node HTTP Gateway` logs
  - Python backend logs showing MySQL initialization

7) Verify
- Visit: `https://<your-railway-app>.railway.app/api/health`
- Expected: `{"status":"ok","engine":"python-mysql",...}`

Troubleshooting
- MySQL connection failed: verify `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` are correct and copied from the Railway MySQL plugin.
- Build failures: open the Build logs in Railway for exact errors (missing packages, pip problems).
- Python process exits: check Python backend stdout/stderr logs in Railway and verify `PYTHON_PORT` is not used by other services.

Notes
- `server.ts` spawns `server.py`; Railway will run your Node process which starts Python. Ensure your start command runs Node in production (it does via `npm run start`).
- For continuous deploys, push to the `main` branch or change the branch in the Railway project settings.

If you want, I can create a GitHub Actions workflow or Dockerfile for a containerized deployment next.
