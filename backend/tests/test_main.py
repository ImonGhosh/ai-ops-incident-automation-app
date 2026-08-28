from fastapi.middleware.cors import CORSMiddleware

from app.main import create_app


def test_create_app_configures_cors_for_local_nuxt_origins():
    app = create_app()

    cors_entries = [
        middleware for middleware in app.user_middleware if middleware.cls is CORSMiddleware
    ]

    assert len(cors_entries) == 1
    assert cors_entries[0].options["allow_origins"] == [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    assert cors_entries[0].options["allow_credentials"] is True
    assert cors_entries[0].options["allow_methods"] == ["*"]
    assert cors_entries[0].options["allow_headers"] == ["*"]
