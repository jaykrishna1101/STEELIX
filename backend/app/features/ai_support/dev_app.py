"""Isolated development FastAPI entrypoint mounting A01-A05 ai_support routes.

Does NOT modify backend/app/main.py. Run locally from backend/:
    uvicorn app.features.ai_support.dev_app:app --host 127.0.0.1 --port 8000 --reload
"""

from __future__ import annotations

from app.features.ai_support.router import router as ai_support_router
from app.main import create_app

app = create_app()
app.include_router(ai_support_router, prefix="/api/v1")
