# Shopee OAuth Token Persistence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist the Shopee `access_token`/`refresh_token` obtained in `/auth/shopee/callback` into a Postgres database (Neon), encrypted at rest, keyed by `shop_id`, so the authorization doesn't need to be redone every ~4 hours.

**Architecture:** SQLAlchemy async engine (`asyncpg` driver) + Alembic migrations against a Neon Postgres database. A `shopee_shops` table stores one row per shop. Tokens are encrypted with Fernet before being written and decrypted on read. The existing `/auth/shopee/callback` endpoint gets one extra step: upsert the row after the token exchange succeeds. Full design rationale: `docs/superpowers/specs/2026-07-16-shopee-token-persistence-design.md`.

**Tech Stack:** FastAPI, SQLAlchemy 2.x (async), asyncpg, Alembic, `cryptography` (Fernet), Neon Postgres.

**No automated test suite exists in this repo.** Per the approved spec, verification in this plan is manual (one-off `python -c` snippets and `curl`), not pytest. Do not introduce a test framework as part of this plan.

---

### Task 1: Add new dependencies

**Files:**
- Modify: `pyproject.toml`

- [ ] **Step 1: Add the dependencies**

In `pyproject.toml`, the `dependencies` list currently reads:

```toml
dependencies = [
    "fastapi>=0.135.3",
    "httpx>=0.28.1",
    "python-dotenv>=1.0.1",
    "uvicorn[standard]>=0.34.0"
]
```

Replace it with:

```toml
dependencies = [
    "fastapi>=0.135.3",
    "httpx>=0.28.1",
    "python-dotenv>=1.0.1",
    "uvicorn[standard]>=0.34.0",
    "sqlalchemy[asyncio]>=2.0.36",
    "asyncpg>=0.30.0",
    "alembic>=1.14.0",
    "cryptography>=44.0.0"
]
```

- [ ] **Step 2: Install into the existing venv**

Run: `./.venv/Scripts/python.exe -m pip install --quiet --disable-pip-version-check sqlalchemy[asyncio] asyncpg alembic cryptography`

Expected: command exits with no error output.

- [ ] **Step 3: Verify the imports resolve**

Run: `./.venv/Scripts/python.exe -c "import sqlalchemy, asyncpg, alembic, cryptography; print('imports OK')"`

Expected: `imports OK`

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml
git commit -m "Add SQLAlchemy, asyncpg, Alembic and cryptography dependencies"
```

---

### Task 2: Encryption helper (`crypto.py`)

**Files:**
- Create: `crypto.py`
- Modify: `.env` (local only, not committed)
- Modify: `.env.example`

- [ ] **Step 1: Generate a Fernet key**

Run: `./.venv/Scripts/python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`

Expected: a single line looking like `xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx=` (44 characters, ends with `=`).

- [ ] **Step 2: Add it to `.env`**

Append this line to `.env` (replace `<generated-key>` with the value from Step 1):

```
ENCRYPTION_KEY=<generated-key>
```

- [ ] **Step 3: Document it in `.env.example`**

`.env.example` currently reads:

```
# Credenciais do app Shopee Open Platform (sandbox)
# Copie este arquivo para .env e preencha com os valores reais.
# NUNCA commite o .env.

SHOPEE_PARTNER_ID=
SHOPEE_PARTNER_KEY=
SHOPEE_REDIRECT_URL=
```

Replace it with:

```
# Credenciais do app Shopee Open Platform (sandbox)
# Copie este arquivo para .env e preencha com os valores reais.
# NUNCA commite o .env.

SHOPEE_PARTNER_ID=
SHOPEE_PARTNER_KEY=
SHOPEE_REDIRECT_URL=

# Postgres (Neon) usado para persistir os tokens da Shopee
DATABASE_URL=

# Chave Fernet para criptografar access_token/refresh_token em repouso.
# Gerar com: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
ENCRYPTION_KEY=
```

- [ ] **Step 4: Create `crypto.py`**

```python
import os

from cryptography.fernet import Fernet
from dotenv import load_dotenv

load_dotenv()

_fernet = Fernet(os.environ["ENCRYPTION_KEY"].encode())


def encrypt(value: str) -> str:
    return _fernet.encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet.decrypt(value.encode()).decode()
```

- [ ] **Step 5: Verify the roundtrip**

Run:

```bash
./.venv/Scripts/python.exe -c "
from crypto import encrypt, decrypt
token = 'test_value_123'
enc = encrypt(token)
print('encrypted:', enc)
assert decrypt(enc) == token
print('roundtrip OK')
"
```

Expected: prints the encrypted value, then `roundtrip OK`. If it raises `KeyError: 'ENCRYPTION_KEY'`, Step 2 didn't save correctly — check `.env`.

- [ ] **Step 6: Commit**

```bash
git add crypto.py .env.example
git commit -m "Add Fernet-based encryption helper for token storage"
```

(`.env` is gitignored and won't be staged — that's expected.)

---

### Task 3: Provision the Neon database

**This task requires the human user** — an agent cannot sign up for a third-party service. If you are an agentic worker executing this plan, stop here and ask the user to complete these steps, then continue once they provide the connection string.

- [ ] **Step 1: Create a Neon project**

Go to https://neon.tech, sign up/log in, create a new project (any region close to you, e.g. `sa-east-1` for Brazil if available).

- [ ] **Step 2: Get the async-compatible connection string**

Neon gives you a connection string like:

```
postgresql://<user>:<password>@<host>/<dbname>?sslmode=require
```

For SQLAlchemy's async engine with `asyncpg`, the scheme must be `postgresql+asyncpg://` instead of `postgresql://`, and `asyncpg` doesn't accept the `?sslmode=require` query param (it negotiates SSL automatically over TLS-only Neon endpoints). So rewrite it to:

```
postgresql+asyncpg://<user>:<password>@<host>/<dbname>
```

- [ ] **Step 3: Add it to `.env`**

Append to `.env`:

```
DATABASE_URL=postgresql+asyncpg://<user>:<password>@<host>/<dbname>
```

- [ ] **Step 4: Verify connectivity**

Run:

```bash
./.venv/Scripts/python.exe -c "
import asyncio, os
from dotenv import load_dotenv
load_dotenv()
import asyncpg

async def check():
    conn = await asyncpg.connect(os.environ['DATABASE_URL'].replace('postgresql+asyncpg://', 'postgresql://'))
    version = await conn.fetchval('SELECT version()')
    print(version)
    await conn.close()

asyncio.run(check())
"
```

Expected: prints a line starting with `PostgreSQL 1x.x ...`. If it hangs or errors with a connection failure, double check the host/password in the connection string.

No commit for this task (`.env` is gitignored).

---

### Task 4: Database engine (`db.py`)

**Files:**
- Create: `db.py`

- [ ] **Step 1: Create `db.py`**

```python
import os

from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

load_dotenv()

DATABASE_URL = os.environ["DATABASE_URL"]

engine = create_async_engine(DATABASE_URL)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)
```

- [ ] **Step 2: Verify the engine builds without connecting**

Run: `./.venv/Scripts/python.exe -c "import db; print(db.engine.url.drivername)"`

Expected: `postgresql+asyncpg`

- [ ] **Step 3: Commit**

```bash
git add db.py
git commit -m "Add async SQLAlchemy engine and session factory"
```

---

### Task 5: `shopee_shops` model (`models.py`)

**Files:**
- Create: `models.py`

- [ ] **Step 1: Create `models.py`**

```python
import datetime

from sqlalchemy import BigInteger, DateTime, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


class ShopeeShop(Base):
    __tablename__ = "shopee_shops"

    shop_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    partner_id: Mapped[int] = mapped_column(BigInteger)
    access_token: Mapped[str] = mapped_column(String)
    refresh_token: Mapped[str] = mapped_column(String)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
```

- [ ] **Step 2: Verify it imports cleanly**

Run: `./.venv/Scripts/python.exe -c "from models import ShopeeShop; print(ShopeeShop.__tablename__)"`

Expected: `shopee_shops`

- [ ] **Step 3: Commit**

```bash
git add models.py
git commit -m "Add ShopeeShop SQLAlchemy model"
```

---

### Task 6: Alembic migrations

**Files:**
- Create: `alembic.ini`
- Create: `alembic/env.py` (overwritten after `alembic init`)
- Create: `alembic/versions/<generated>_create_shopee_shops.py` (autogenerated)

- [ ] **Step 1: Initialize Alembic**

Run: `./.venv/Scripts/python.exe -m alembic init alembic`

Expected: creates `alembic.ini` and an `alembic/` directory with `env.py`, `script.py.mako`, `versions/`.

- [ ] **Step 2: Remove the hardcoded URL from `alembic.ini`**

`alembic.ini` has a line:

```ini
sqlalchemy.url = driver://user:pass@localhost/dbname
```

Delete that line entirely (the URL will come from `DATABASE_URL` via `env.py` in the next step, not from this file).

- [ ] **Step 3: Replace `alembic/env.py` with the async version**

Overwrite `alembic/env.py` completely with:

```python
import asyncio
import os
import sys
from logging.config import fileConfig

from dotenv import load_dotenv
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

load_dotenv()

from models import Base  # noqa: E402

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=os.environ["DATABASE_URL"],
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations():
    connectable = async_engine_from_config(
        {"sqlalchemy.url": os.environ["DATABASE_URL"]},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

- [ ] **Step 4: Generate the initial migration**

Run: `./.venv/Scripts/python.exe -m alembic revision --autogenerate -m "create shopee_shops"`

Expected: creates a file in `alembic/versions/` and prints something like `Generating .../alembic/versions/<hash>_create_shopee_shops.py ... done`.

- [ ] **Step 5: Read the generated migration and confirm it creates exactly one table**

Open the new file in `alembic/versions/`. The `upgrade()` function should contain a single `op.create_table("shopee_shops", ...)` with columns `shop_id`, `partner_id`, `access_token`, `refresh_token`, `expires_at`, `created_at`, `updated_at`. If autogenerate produced anything else (e.g. it picked up unrelated tables), stop and investigate before continuing — do not run Step 6 against an unreviewed migration.

- [ ] **Step 6: Apply the migration**

Run: `./.venv/Scripts/python.exe -m alembic upgrade head`

Expected: prints a line ending in `-> <revision>, create shopee_shops`.

- [ ] **Step 7: Verify the table exists in Neon**

Run:

```bash
./.venv/Scripts/python.exe -c "
import asyncio, os
from dotenv import load_dotenv
load_dotenv()
import asyncpg

async def check():
    conn = await asyncpg.connect(os.environ['DATABASE_URL'].replace('postgresql+asyncpg://', 'postgresql://'))
    row = await conn.fetchval(\"SELECT to_regclass('public.shopee_shops')\")
    print('table:', row)
    await conn.close()

asyncio.run(check())
"
```

Expected: `table: shopee_shops` (not `None`).

- [ ] **Step 8: Commit**

```bash
git add alembic.ini alembic/
git commit -m "Add Alembic migration for shopee_shops table"
```

---

### Task 7: Repository functions (`shopee_repository.py`)

**Files:**
- Create: `shopee_repository.py`

- [ ] **Step 1: Create `shopee_repository.py`**

```python
import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from crypto import decrypt, encrypt
from models import ShopeeShop


async def upsert_shop_tokens(
    session: AsyncSession,
    shop_id: int,
    partner_id: int,
    access_token: str,
    refresh_token: str,
    expires_at: datetime.datetime,
) -> None:
    shop = await session.get(ShopeeShop, shop_id)
    if shop is None:
        shop = ShopeeShop(shop_id=shop_id)
        session.add(shop)

    shop.partner_id = partner_id
    shop.access_token = encrypt(access_token)
    shop.refresh_token = encrypt(refresh_token)
    shop.expires_at = expires_at

    await session.commit()


async def get_shop_tokens(session: AsyncSession, shop_id: int) -> dict | None:
    shop = await session.get(ShopeeShop, shop_id)
    if shop is None:
        return None

    return {
        "shop_id": shop.shop_id,
        "partner_id": shop.partner_id,
        "access_token": decrypt(shop.access_token),
        "refresh_token": decrypt(shop.refresh_token),
        "expires_at": shop.expires_at,
    }
```

- [ ] **Step 2: Verify upsert + read roundtrip against the real Neon database**

Run:

```bash
./.venv/Scripts/python.exe -c "
import asyncio, datetime
from db import AsyncSessionLocal
from shopee_repository import upsert_shop_tokens, get_shop_tokens

async def check():
    async with AsyncSessionLocal() as session:
        await upsert_shop_tokens(
            session,
            shop_id=999999,
            partner_id=1234006,
            access_token='fake_access_token',
            refresh_token='fake_refresh_token',
            expires_at=datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=4),
        )

    async with AsyncSessionLocal() as session:
        result = await get_shop_tokens(session, 999999)
        print(result)
        assert result['access_token'] == 'fake_access_token'
        assert result['refresh_token'] == 'fake_refresh_token'
        print('roundtrip OK')

asyncio.run(check())
"
```

Expected: prints the dict (with the decrypted fake tokens, not ciphertext), then `roundtrip OK`.

- [ ] **Step 3: Clean up the test row**

Run:

```bash
./.venv/Scripts/python.exe -c "
import asyncio, os
from dotenv import load_dotenv
load_dotenv()
import asyncpg

async def cleanup():
    conn = await asyncpg.connect(os.environ['DATABASE_URL'].replace('postgresql+asyncpg://', 'postgresql://'))
    await conn.execute('DELETE FROM shopee_shops WHERE shop_id = 999999')
    await conn.close()

asyncio.run(cleanup())
"
```

Expected: no output, no error.

- [ ] **Step 4: Commit**

```bash
git add shopee_repository.py
git commit -m "Add upsert_shop_tokens and get_shop_tokens repository functions"
```

---

### Task 8: Wire persistence into the OAuth callback

**Files:**
- Modify: `shopee_auth.py`

- [ ] **Step 1: Add imports**

At the top of `shopee_auth.py`, the imports currently read:

```python
import hashlib
import hmac
import os
import time

import httpx
from dotenv import load_dotenv
from fastapi import APIRouter
from fastapi.responses import RedirectResponse
```

Replace with:

```python
import datetime
import hashlib
import hmac
import os
import time

import httpx
from dotenv import load_dotenv
from fastapi import APIRouter
from fastapi.responses import RedirectResponse

from db import AsyncSessionLocal
from shopee_repository import upsert_shop_tokens
```

- [ ] **Step 2: Persist the token after exchange**

The `shopee_callback` function currently ends with:

```python
    async with httpx.AsyncClient() as client:
        response = await client.post(f"{SHOPEE_HOST}{path}", params=params, json=body)

    return response.json()
```

Replace it with:

```python
    async with httpx.AsyncClient() as client:
        response = await client.post(f"{SHOPEE_HOST}{path}", params=params, json=body)

    token_data = response.json()

    expires_at = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        seconds=token_data["expire_in"]
    )

    async with AsyncSessionLocal() as session:
        await upsert_shop_tokens(
            session,
            shop_id=shop_id,
            partner_id=int(PARTNER_ID),
            access_token=token_data["access_token"],
            refresh_token=token_data["refresh_token"],
            expires_at=expires_at,
        )

    return token_data
```

- [ ] **Step 3: Restart the local server**

Kill whatever is listening on port 8000 and restart it:

```bash
PID=$(netstat -ano | grep ':8000' | grep LISTENING | awk '{print $5}' | head -1)
if [ -n "$PID" ]; then powershell -Command "Stop-Process -Id $PID -Force"; fi
./.venv/Scripts/python.exe -m uvicorn main:app --port 8000 > uvicorn.log 2>&1 &
sleep 2
cat uvicorn.log
```

Expected: `Application startup complete.` with no traceback.

- [ ] **Step 4: Commit**

```bash
git add shopee_auth.py
git commit -m "Persist Shopee tokens to the database after OAuth callback"
```

---

### Task 9: End-to-end verification with a real sandbox authorization

A previously-used `code` cannot be reused (Shopee codes are single-use), so this requires a fresh authorization.

- [ ] **Step 1: Get a fresh code**

Open `http://localhost:8000/auth/shopee/login` in a browser, log in with the sandbox Test Account (Shop ID `227561683`, from the Shopee Open Platform Console → Test Account-Sandbox), and authorize. Copy the final redirect URL (it will contain `?code=...&shop_id=227561683`).

- [ ] **Step 2: Hit the callback**

Run (replace `<code>` with the fresh value from Step 1):

```bash
curl -s "http://127.0.0.1:8000/auth/shopee/callback?code=<code>&shop_id=227561683"
```

Expected: a JSON body with `access_token`, `refresh_token`, `expire_in`, and `"error": ""`, same shape as before.

- [ ] **Step 3: Confirm the row landed in Neon**

Run:

```bash
./.venv/Scripts/python.exe -c "
import asyncio, os
from dotenv import load_dotenv
load_dotenv()
import asyncpg

async def check():
    conn = await asyncpg.connect(os.environ['DATABASE_URL'].replace('postgresql+asyncpg://', 'postgresql://'))
    row = await conn.fetchrow('SELECT shop_id, partner_id, expires_at, updated_at FROM shopee_shops WHERE shop_id = 227561683')
    print(dict(row) if row else None)
    await conn.close()

asyncio.run(check())
"
```

Expected: prints a dict with `shop_id: 227561683`, `partner_id: 1234006`, and `expires_at` roughly 4 hours in the future.

- [ ] **Step 4: Confirm the stored tokens decrypt back to the real values**

Run (replace `<access_token>` with the value returned in Step 2):

```bash
./.venv/Scripts/python.exe -c "
import asyncio
from db import AsyncSessionLocal
from shopee_repository import get_shop_tokens

async def check():
    async with AsyncSessionLocal() as session:
        result = await get_shop_tokens(session, 227561683)
        print(result['access_token'] == '<access_token>')

asyncio.run(check())
"
```

Expected: `True`.

No commit for this task — it's verification only, no file changes.

---

## Self-Review Notes

- **Spec coverage:** upsert by `shop_id` (Task 7/8), encryption at rest (Task 2/7), `get_shop_tokens` for future consumers (Task 7), Neon + SQLAlchemy + Alembic (Tasks 3–6), callback wiring without changing the response contract (Task 8), manual verification only, no pytest introduced (Tasks 2, 3, 4, 5, 7, 9) — all covered.
- **Out of scope confirmed absent:** no automatic refresh-token logic, no multi-tenant auth/permissions layer anywhere in this plan.
- **Type consistency:** `shop_id`/`partner_id` are `int` end-to-end (query params in `shopee_auth.py` are already typed `shop_id: int`; `PARTNER_ID` is cast with `int(PARTNER_ID)` exactly as the existing code already does for the token-exchange body). `upsert_shop_tokens` and `get_shop_tokens` signatures match their call sites in Task 8 and Task 9.
