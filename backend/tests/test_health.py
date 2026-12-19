"""Health and configuration baseline tests."""

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_api_v1_health_returns_ok() -> None:
    """Verify /api/v1/health reports service availability and metadata."""
    app = create_app(Settings(app_env="test"))
    client = TestClient(app)

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "hackfusion-api",
        "environment": "test",
        "version": "0.1.0",
    }


def test_root_health_returns_ok() -> None:
    """Verify /health alias reports service availability."""
    app = create_app(Settings(app_env="test"))
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "hackfusion-api"


def test_cors_allows_local_frontend_origin() -> None:
    """Verify local Vite origin receives expected CORS preflight headers."""
    app = create_app(Settings(cors_origins=["http://localhost:5173"]))
    client = TestClient(app)

    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_cors_origins_parses_comma_separated_string() -> None:
    """Verify comma-separated CORS_ORIGINS values parse into a clean list."""
    settings = Settings(cors_origins="http://localhost:5173, http://127.0.0.1:5173")
    assert settings.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]
