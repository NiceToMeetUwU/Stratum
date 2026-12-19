-- Curator accounts (docs/ARCHITECTURE.md §1 "Curators"): the team accounts that recommend
-- places for everyone. A curator counts as a local everywhere, so its reviews are local
-- reviews and the spots it adds are verified wherever they are. Everyone else, including
-- every new account, is not a curator; the seed's admin account is (seed/curated.py).
alter table public.users add column if not exists is_curator boolean not null default false;
