#!/usr/bin/env sh
set -e

echo "Running Alembic migrations..."
alembic upgrade head

echo "Checking initial homestay & room seed..."
python -c "
from sqlalchemy import select
from app.db.models import Homestay
from app.db.session import db_session_scope
from app.cli import seed_demo_data

with db_session_scope() as db:
    if db.scalar(select(Homestay).limit(1)) is None:
        seed_demo_data(db, include_samples=False)
        print('Seeded initial homestay, rooms and staff accounts.')
    else:
        print('Database already initialized.')
"

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
