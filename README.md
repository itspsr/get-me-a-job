# Get Me a Job — AI Resume Matcher & Job Application Tracker

![Get Me a Job logo](web/public/mark.svg)

An open-source resume-to-application workspace for students, recent graduates, and other job seekers. Upload a PDF or DOCX, see the agent pipeline find and verify roles, then review a tailored draft and work through the employer's application.

[Get the latest release](https://github.com/itspsr/get-me-a-job/releases/latest) · [Quick install](#quick-install-with-docker-compose) · [Deployment guide](DEPLOYMENT.md)

## See it in action

![Get Me a Job demo covering agent progress, matched jobs and application drafts](docs/demo.gif)

The screenshots and demo use fictional applicant and employer data.

| Job matches and progress | Tailored application draft |
| --- | --- |
| ![Dashboard with a scored graduate job](docs/dashboard.png) | ![Resume summary, cover letter, answers, and supporting evidence](docs/application-draft.png) |

## Quick install with Docker Compose

1. Install Docker with Compose v2. Create a Supabase project, run [db/schema.sql](db/schema.sql) in SQL Editor, and allow `http://localhost:3000` in Supabase Auth. Use the project's publishable key for `SUPABASE_ANON_KEY`.
2. Clone the repository and copy the settings template.

   ```bash
   git clone https://github.com/itspsr/get-me-a-job.git
   cd get-me-a-job
   cp .env.example .env
   docker run --rm python:3.12-alpine python -c 'import os,base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())'
   ```

3. In `.env`, fill `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `OPENAI_API_KEY`. Paste the generated key into `DATA_ENCRYPTION_KEY`. Use the session pooler URL with TLS. Keep `WEB_ORIGIN=http://localhost:3000`.
4. Build and start both containers.

   ```bash
   docker compose up --build
   ```

   Open [http://localhost:3000](http://localhost:3000). The backend health endpoint is [http://localhost:8000/health](http://localhost:8000/health). Supabase and OpenAI are external services. After changing any frontend build variable, run `docker compose up --build` again. Stop with `docker compose down`.

## Build phases

| Phase | Flow |
| --- | --- |
| 1 · Search MVP | Extract resume text → parse structured profile → suggest up to ten roles → search enabled sources → verify direct apply links → display matches and progress. |
| 2 · Application assistance | Prepare a tailored application per job → review and approve preparation within the daily limit → use the employer form or optional local Playwright assistance → confirm submission and track follow-up. |

A job card's **Open employer application** action is a normal new-tab link. Approval is job-specific. The applicant performs final submission on the employer's page. A Playwright helper fills recognized contact fields and optionally attaches a local resume on supported ATS pages where the applicant has confirmed permission. It does not submit, solve CAPTCHA, or fill an unknown form.

## Folder structure

```text
get-me-a-job/
├── .env.example                Backend configuration
├── .gitignore
├── .dockerignore
├── compose.yaml                Local frontend and backend containers
├── Dockerfile                  Backend container
├── LICENSE
├── DEPLOYMENT.md
├── contracts.json              Machine-readable agent inputs and outputs
├── db/schema.sql               Supabase/Postgres tables and access boundaries
├── api/
│   ├── __init__.py
│   ├── main.py                  API, supervised worker, tracking and approval
│   ├── schemas.py               Pydantic models and JSON Schema source
│   ├── prompts.py               All six agent instructions
│   ├── extract.py               pdfplumber and python-docx
│   ├── llm.py                   OpenAI structured outputs
│   ├── jobs.py                  Provider adapters, scoring and link validation
│   ├── assist.py                Optional local Playwright helper
│   └── requirements.txt
├── tests/test_jobs.py
└── web/
    ├── .env.example             Browser-safe configuration
    ├── Dockerfile              Frontend container
    ├── package.json
    ├── package-lock.json
    ├── postcss.config.mjs
    └── app/
        ├── layout.jsx
        ├── page.jsx
        └── style.css
```

## Agent contracts

All prompts are in [api/prompts.py](api/prompts.py) and the full schemas are in [contracts.json](contracts.json). Pydantic models in [api/schemas.py](api/schemas.py) define the full input and output shape. Each exposes `model_json_schema()` for tools that need JSON Schema.

| Agent | Input → output | Execution |
| --- | --- | --- |
| Resume Parser | `ResumeInput` → `Profile` | OpenAI responses with structured output |
| Role Matcher | `Profile` → `Targets` | OpenAI responses with structured output |
| Job Hunter | `HuntInput` → `HuntOutput` | Official job APIs and configured public ATS boards |
| Link Validator | `ValidationInput` → `ValidationOutput` | Bounded GET, redirect hostname check, robots policy, expiry heuristics |
| Application Writer | `WriterInput` → `Draft` | OpenAI responses with evidence quotes checked against the profile |
| Apply & Tracker | `ApplicationInput` → `ApplicationOutput` | Per-job user approval, Postgres state transitions and optional browser helper |

The supervisor claims jobs from a DB queue and records progress after each stage. The dashboard polls while a search runs. Writer and Tracker stages progress as the applicant chooses a match. A failed provider leaves the other providers usable. The SDK retries transient LLM failures. Stale interrupted jobs are marked failed after 15 minutes.

## Run locally

Use these steps if running directly with Python and Node.js. Requires Python 3.11+, Node.js 22+, a Supabase project with email sign-in, and an OpenAI API key. Clone the repository using the command above or extract the source archive from the latest release.

1. Run [db/schema.sql](db/schema.sql) in Supabase SQL Editor. Set your site's URL and redirect allowlist to include `http://localhost:3000`.
2. From the repository root, set up the backend.

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r api/requirements.txt
   cp .env.example .env
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

   Paste the generated key into `DATA_ENCRYPTION_KEY` in the local `.env`. Set the database URL, OpenAI key, Supabase URL and publishable key. Never share the encryption key or database URL. Start the backend with `uvicorn api.main:app --port 8000`.

3. In another shell, run the frontend.

   ```bash
   cd web
   cp .env.example .env.local
   npm ci
   npm run dev
   ```

   Fill the public variables in `.env.local` before starting. Open [http://localhost:3000](http://localhost:3000), sign in and upload a text-based resume. Scanned PDFs without a text layer require OCR before upload.

4. To test provider-independent behavior, run `python -m unittest discover -s tests -v` from the repository root with the virtual environment active.

## Optional Playwright handoff

Review a draft, select **Approve application prep**, and download the private handoff. Only use this feature when the employer permits assisted form filling.

```bash
python -m playwright install chromium
python -m api.assist ~/Downloads/get-me-a-job-private-handoff.json --permitted --resume ~/Documents/resume.pdf
```

The helper runs a visible local browser. Confirm the site and the filled information, complete remaining questions, and submit yourself. Then select **Mark submitted** in the dashboard. The dashboard shows a follow-up due date seven days later and marks it as due when you return. Follow-up alerts are in-app. Delete the downloaded handoff when finished because it contains contact information.

## Coverage and privacy

- Greenhouse and Lever use operator-configured board slugs. Remotive, Adzuna and JSearch are optional and depend on provider usage terms, quotas and credentials. Aggregator-only links are excluded unless a supported direct company link is available. Confirm commercial and redistribution permissions before enabling providers.
- Validation is conservative. Employer sites can return a generic or changed page after a check, and transient network restrictions can exclude a valid role. Unknown salary, work mode, or seniority is excluded when a specific filter requires that information. Match score is heuristic overlap.
- The backend sends resume text to OpenAI under the configured account. Review the applicable OpenAI data settings before uploading personal data. Stored resume bytes are encrypted and cleared after parsing/matching or a terminal failure. Profiles, targets, and drafts remain encrypted until the user deletes the search. Use synthetic resumes for development.
- The dashboard keeps a daily approval limit in UTC. Approved preparation is not evidence of submission. The application becomes Applied only when the user confirms.
- An authenticated application can generate API charges. Configure provider budget limits, access settings, spending alerts and an upload size limit at your public ingress before public launch.

See [DEPLOYMENT.md](DEPLOYMENT.md) for Vercel plus Render or Railway.
