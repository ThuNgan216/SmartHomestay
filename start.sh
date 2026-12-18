#!/usr/bin/env sh
set -e

echo "Running Alembic migrations..."
alembic upgrade head

echo "Checking initial homestay & room seed..."
python -c "
import os
from sqlalchemy import select
from app.db.models import Homestay
from app.db.session import db_session_scope
from app.cli import seed_demo_data

with db_session_scope() as db:
    if db.scalar(select(Homestay).limit(1)) is None:
        environment = os.getenv('APP_ENV', 'development').strip().lower()
        include_demo_accounts = environment in ('development', 'test')
        seed_demo_data(db, include_samples=False, include_demo_accounts=include_demo_accounts)
        if include_demo_accounts:
            print('Seeded initial homestay, rooms and local demo accounts.')
        else:
            print('Seeded initial homestay and rooms without demo accounts.')
    else:
        print('Database already initialized.')
"

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
