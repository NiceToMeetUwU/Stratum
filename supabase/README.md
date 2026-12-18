# Supabase

Supabase CLI files for Stratum (shared files: call out changes in the PR, CONTRIBUTING §1):

- `migrations/`: the database schema, applied in order. Never edit a merged migration; add a new one with `npx supabase migration new <desc>` (CONTRIBUTING §5).
- `config.jsonc`: the local stack (`npx supabase start`, then `npx supabase db reset`). Demo data comes from `python -m backend.app.seed`, not from SQL seed files.

The shared hosted project only changes through `npx supabase db push` (CONTRIBUTING §5).
