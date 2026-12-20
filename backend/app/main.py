"""FastAPI application entry point."""

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from app.config import get_config
from app.db import open_session, session_factory
from app.migrate import ensure_schema
from app.routers import ai, auth, data, finance, habits, journal, settings, tasks, widget
from app.services import auth as auth_service
from app.timeutil import utc_now

# Request bodies (journal text, task titles) are never logged.
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

app = FastAPI(title="Steady API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(get_config().cors_origins),
    allow_methods=["*"],
    allow_headers=["*"],
)


# Everything under /api needs a signed-in user, except these.
PUBLIC_PATHS = {"/api/health", "/api/auth/session", "/api/auth/signup", "/api/auth/login", "/api/auth/logout",
                "/api/auth/reset-password"}


@app.middleware("http")
async def authenticate(request: Request, call_next):
    """Resolve the session cookie to a user; refuse /api requests without one."""
    await run_in_threadpool(ensure_schema)  # no-op unless MIGRATE_ON_START (serverless)
    token = request.cookies.get(auth_service.SESSION_COOKIE)
    user_id = None
    if token:
        def lookup():
            with open_session(session_factory(request), None) as db:
                return auth_service.user_for_token(db, token, utc_now())
        user_id = await run_in_threadpool(lookup)
    path = request.url.path
    # Widget keys ("Authorization: Bearer stdy_…") are read-only and work only for /api/widget/.
    bearer = request.headers.get("authorization", "")
    if user_id is None and path.startswith("/api/widget/") and bearer.lower().startswith("bearer "):
        key = bearer[7:].strip()

        def lookup_key():
            with open_session(session_factory(request), None) as db:
                return auth_service.user_for_api_token(db, key, utc_now())
        user_id = await run_in_threadpool(lookup_key)
        if user_id is None:
            return JSONResponse(status_code=401, content={"detail": {"code": "bad_widget_key",
                                "message": "This widget key isn't valid any more. Create a new one in Steady's Settings."}})
    request.state.user_id = user_id
    if path.startswith("/api/") and path not in PUBLIC_PATHS and user_id is None:
        return JSONResponse(status_code=401, content={"detail": {"code": "auth_required", "message": "Please log in."}})
    return await call_next(request)


@app.exception_handler(IntegrityError)
def integrity_error(_: Request, exc: IntegrityError) -> JSONResponse:
    # Usually two identical requests racing each other. Nothing was saved by this one.
    constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
    return JSONResponse(status_code=409, content={"detail": {
        "code": "duplicate",
        "message": "That change conflicts with a record that already exists. Refresh and try again.",
        "constraint": constraint,
    }})


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


for module in (auth, settings, tasks, habits, journal, finance, data, ai, widget):
    app.include_router(module.router)
