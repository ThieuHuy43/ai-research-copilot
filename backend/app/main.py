import asyncio
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import artifacts, chat, documents, experiments, integrity, paper, projects, research
from app.config import get_settings
from app.database import init_db
from app.logging_config import configure_logging, get_logger

if sys.platform == "win32":
    # The Claude Agent SDK spawns the bundled CLI as a subprocess; asyncio's
    # default SelectorEventLoop on Windows can't create subprocesses
    # (NotImplementedError), and uvicorn's --reload mode doesn't always pick
    # the ProactorEventLoop on its own. Force it explicitly.
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

configure_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Starting up: ensuring database schema exists")
    try:
        await init_db()
    except Exception:
        logger.exception("Database initialization failed - is PostgreSQL running and DATABASE_URL correct?")
        raise
    yield
    logger.info("Shutting down")


app = FastAPI(title="AI Research Copilot API", version="0.1.0", lifespan=lifespan)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok"}


app.include_router(projects.router)
app.include_router(documents.router)
app.include_router(research.router)
app.include_router(experiments.router)
app.include_router(paper.router)
app.include_router(integrity.router)
app.include_router(artifacts.router)
app.include_router(chat.router)
