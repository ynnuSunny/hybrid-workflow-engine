from contextlib import asynccontextmanager

from fastapi import FastAPI

try:
    from .modules.email_receiver.manager import listener_manager
    from .modules.email_receiver.repository import init_db
    from .modules.email_receiver.router import router as email_router
except ImportError:
    from modules.email_receiver.manager import listener_manager
    from modules.email_receiver.repository import init_db
    from modules.email_receiver.router import router as email_router


@asynccontextmanager
async def lifespan(_app):
    init_db()
    try:
        yield
    finally:
        listener_manager.stop_all()


app = FastAPI(title="Hybrid Automation Engine", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


app.include_router(email_router)
