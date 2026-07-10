from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from app.api import auth, proxies, system, users
from app.core.config import settings
from app.core.database import SessionLocal, init_db
from app.core.security import hash_password
from app.models.admin import Admin
from app.services import stats, traffic

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("proxy-billing")


async def ensure_admin() -> None:
    async with SessionLocal() as db:
        result = await db.execute(select(Admin).where(Admin.username == settings.admin_username))
        if result.scalar_one_or_none() is None:
            db.add(
                Admin(
                    username=settings.admin_username,
                    password_hash=hash_password(settings.admin_password),
                )
            )
            await db.commit()
            log.info("Created default admin '%s'", settings.admin_username)


async def background_jobs() -> None:
    while True:
        try:
            async with SessionLocal() as db:
                await stats.sync_balancer_stats(db)
                await traffic.collect_wg_transfer(db)
        except Exception:
            log.exception("background job failed")
        await asyncio.sleep(15)


@asynccontextmanager
async def lifespan(_: FastAPI):
    Path("./data").mkdir(parents=True, exist_ok=True)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    await init_db()
    await ensure_admin()
    task = asyncio.create_task(background_jobs())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.include_router(auth.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(proxies.router, prefix="/api")
app.include_router(system.router, prefix="/api")

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR / "static"), name="static")

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict:
    return {"ok": True, "app": settings.app_name, "dry_run": settings.dry_run}
