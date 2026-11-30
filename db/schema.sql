create table if not exists public.users (
  id uuid primary key references auth.users(id) on delete cascade,
  created_at timestamptz not null default now()
);
create table if not exists public.resumes (
  id uuid primary key, user_id uuid not null references public.users(id) on delete cascade,
  source bytea not null, media_type text not null,
  profile bytea, targets bytea, filters jsonb not null,
  progress jsonb not null default '{}'::jsonb,
  phase text not null default 'queued' check (phase in ('queued','running','done','failed')),
  created_at timestamptz not null default now()
);
create table if not exists public.jobs (
  id uuid primary key, resume_id uuid not null references public.resumes(id) on delete cascade,
  job jsonb not null, unique (resume_id, id)
);
create table if not exists public.applications (
  id uuid primary key references public.jobs(id) on delete cascade,
  status text not null default 'Found' check (status in ('Found','Ready','Applied','Failed','Interview')),
  draft bytea, approved_at timestamptz, approved_day date, submitted_at timestamptz, follow_up_at timestamptz
);
create index if not exists resumes_owner_created on public.resumes(user_id, created_at desc);
create index if not exists jobs_resume on public.jobs(resume_id);
alter table public.users enable row level security;
alter table public.resumes enable row level security;
alter table public.jobs enable row level security;
alter table public.applications enable row level security;
revoke all on public.users, public.resumes, public.jobs, public.applications from anon, authenticated;
alter table public.resumes add column if not exists started_at timestamptz;
