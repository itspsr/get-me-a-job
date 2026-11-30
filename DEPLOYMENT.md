# Deployment

## 1. Supabase

1. Create a project. Run `db/schema.sql` from the SQL Editor in that project. Use a dedicated database for this app.
2. In Auth, enable the Email provider. For public traffic, configure your own SMTP sender and review sign-up restrictions. Keep anonymous sign-ins disabled.
3. Copy the project URL and publishable key. Obtain the Postgres session pooler connection string from **Connect**. Substitute the database password and require TLS with `sslmode=require`. Keep the database connection and data encryption key on the backend.
4. After the frontend is assigned a URL, set Supabase Auth **Site URL** and add the exact HTTPS frontend origin to the redirect allowlist. Keep a separate development configuration.

## 2. Backend on Render

1. Push this project to a repository that your deployment provider can read. In Render, create a **Web Service**, connect the repo, choose **Docker**, and use the repository root with the supplied `Dockerfile`.
2. Set `DATABASE_URL`, `DATA_ENCRYPTION_KEY`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `WEB_ORIGIN` and applicable provider values from `.env.example`. Generate a unique Fernet key using the command in the README, and keep a protected backup. The encryption key must remain stable across deployments.
3. Add `/health` as the health check path. Deploy and record the HTTPS backend URL. Choose an always-on service for reliable queued work. The container starts Uvicorn and one queue worker.
4. Use an HTTPS ingress that enforces a request body cap slightly above the 5 MB resume limit. This limits oversized multipart uploads before the app reads them.

## 3. Backend on Railway (alternative)

1. Create a project from the same repository. Set the service root to the repository root so Railway uses `Dockerfile`.
2. Add the same backend variables and set `/health` as the health check path. Deploy, then generate a public domain for the service.
3. Keep the service running for queued work and apply the same access and body-size limits as the Render deployment.

## 4. Frontend on Vercel

1. Create a Vercel project from the repository. Set **Root Directory** to `web`, the framework to Next.js, and Node.js to 22 or later.
2. Set `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` (publishable key) and `NEXT_PUBLIC_API_URL` (the HTTPS backend origin, no trailing slash).
3. Deploy and capture the production hostname. Set `WEB_ORIGIN` on the backend to exactly that origin and redeploy. Set the same origin in the Supabase Auth redirect configuration.
4. Open the deployed frontend and sign in with a test email. Upload a synthetic text-based PDF. Confirm the four search agents finish, open a validated job in a separate tab, generate a draft and approve preparation. Verify your tracker and deletion with the synthetic search. A separate test account should be unable to read its search or application IDs.

Playwright assistance runs on the applicant's computer. Hosted deployments do not expose a shared browser or run employer interactions server-side.

## Documentation

- [Supabase connection options](https://supabase.com/docs/guides/database/connecting-to-postgres)
- [Supabase redirect URLs](https://supabase.com/docs/guides/auth/redirect-urls)
- [Vercel monorepo root directory](https://vercel.com/docs/monorepos)
- [Render Docker deployments](https://render.com/docs/docker)
- [Railway Dockerfiles](https://docs.railway.com/guides/dockerfiles)
- [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)
