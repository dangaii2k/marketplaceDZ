import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException

from .config import settings
from .errors import DomainError
from .repositories import engine, initialize
from .routes import router

log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app):
    await initialize()
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(
    title="Маркетплейс",
    version="1.0",
    description="Цены и суммы в копейках. В Authorize вставьте access_token.",
    lifespan=lifespan,
)
app.include_router(router)


def error(request, status, code, message):
    return JSONResponse(
        {"code": code, "message": message, "request_id": request.state.request_id},
        status_code=status,
        headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
    )


@app.exception_handler(DomainError)
async def domain(request, exc):
    return error(request, exc.status, exc.code, str(exc))


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    problem = exc.errors()[0]
    return error(
        request,
        422,
        "validation",
        ".".join(map(str, problem["loc"])) + " — " + problem["msg"],
    )


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return error(
        request, 409, "conflict", "Дубликат или запись используется в других таблицах"
    )


@app.exception_handler(HTTPException)
async def http(request, exc):
    return error(request, exc.status_code, "http_error", str(exc.detail))


@app.middleware("http")
async def logging_middleware(request, call_next):
    request.state.request_id = uuid4().hex
    start = time.monotonic()
    try:
        response = await call_next(request)
    except Exception as exc:  # noqa: BLE001
        log.error(
            "request_id=%s exception=%s", request.state.request_id, type(exc).__name__
        )
        response = error(request, 500, "internal", "Внутренняя ошибка")
    response.headers["X-Request-ID"] = request.state.request_id
    log.info(
        "request_id=%s %s %s %d %.1fms",
        request.state.request_id,
        request.method,
        request.url.path,
        response.status_code,
        (time.monotonic() - start) * 1000,
    )
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=[x.strip() for x in settings.cors_origins.split(",")],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["X-Request-ID"],
)
