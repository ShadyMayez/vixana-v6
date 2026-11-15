-- Vixana accounts: the command line's one-time codes and its app sessions. Website users are Supabase Auth users
-- (auth.users); these tables only point at them. Only the accounts Edge Function (service role) touches them: row level
-- security is on with no policies, and the anon and authenticated roles have no grants.

create table if not exists public.app_sessions (
  token_hash text primary key,                -- SHA-256 of the app token; the token itself is never stored
  user_id uuid not null references auth.users (id) on delete cascade,
  label text not null default '',             -- "Vixana CLI on <computer>"
  created_at timestamptz not null default now(),
  expires_at timestamptz not null
);
create index if not exists app_sessions_user on public.app_sessions (user_id);

create table if not exists public.cli_codes (
  code text primary key,                      -- BCDF-GHJK: shown in the terminal and on the website
  secret_hash text not null unique,           -- SHA-256 of the secret only the waiting command line knows
  status text not null default 'pending' check (status in ('pending', 'approved', 'denied')),
  user_id uuid references auth.users (id) on delete cascade,
  label text not null default '',
  created_at timestamptz not null default now(),
  expires_at timestamptz not null
);

alter table public.app_sessions enable row level security;
alter table public.cli_codes enable row level security;
revoke all on public.app_sessions, public.cli_codes from anon, authenticated;
