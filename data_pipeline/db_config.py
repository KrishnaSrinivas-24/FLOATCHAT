"""Database URL from the environment (DATABASE_URL, or DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD)."""

import os


def database_url() -> str:
    url = os.getenv("DATABASE_URL")
    if url:
        return url
    password = os.getenv("DB_PASSWORD")
    if not password:
        raise RuntimeError("Set DATABASE_URL or DB_PASSWORD in .env")
    user = os.getenv("DB_USER", "postgres")
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "5432")
    name = os.getenv("DB_NAME", "float")
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{name}"
