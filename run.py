"""Start the dev server: python run.py -> http://127.0.0.1:8000

Env (shell or a .env file in the repo root, which is gitignored):
     DATABASE_URL       Postgres connection string (default: local `supabase start` stack)
The server never seeds: fill the database first with `python -m backend.app.seed`
(add --reset to wipe and reseed a local database).
"""
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent

if __name__ == "__main__":
    uvicorn.run(
        "backend.app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
        app_dir=str(ROOT),                       # makes `backend` importable from any cwd
        reload_dirs=[str(ROOT / "backend")],     # web/ is static; no restart needed
        env_file=str(ROOT / ".env") if (ROOT / ".env").is_file() else None,
    )
