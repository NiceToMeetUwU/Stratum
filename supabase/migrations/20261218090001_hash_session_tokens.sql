-- Sessions store sha256(token) instead of the token (core/security.py hash_token), so a
-- copy of the database holds no usable session tokens. Hash the rows that exist now;
-- their owners stay signed in (API clients keep sending the same token).
-- Runs once (migrations are tracked); afterwards the server only ever writes hashes.
update public.sessions set token = encode(sha256(convert_to(token, 'UTF8')), 'hex');
