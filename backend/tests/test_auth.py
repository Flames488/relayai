from __future__ import annotations

import pyotp
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.security.passwords import hash_password
from tests.conftest import TEST_EMAIL, TEST_PASSWORD


def _csrf_headers(client: TestClient, origin: str = "http://localhost:5173") -> dict[str, str]:
    res = client.get("/api/v1/auth/csrf")
    assert res.status_code == 200
    token = res.json()["csrf_token"]
    return {"X-CSRF-Token": token, "Origin": origin}


def test_protected_routes_reject_unauthenticated_requests(client: TestClient) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/system/readiness").status_code == 401


def test_csrf_required_on_state_changing_auth_calls(client: TestClient) -> None:
    no_csrf = client.post("/api/v1/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert no_csrf.status_code == 403

    bad_origin = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=_csrf_headers(client, origin="https://evil.example"),
    )
    assert bad_origin.status_code == 403


def test_login_readiness_and_logout_flow(client: TestClient) -> None:
    headers = _csrf_headers(client)
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    )
    assert login_res.status_code == 200
    assert login_res.json() == {
        "authenticated": True,
        "requires_totp": False,
        "owner_email": TEST_EMAIL,
    }

    me_res = client.get("/api/v1/auth/me")
    assert me_res.status_code == 200
    assert me_res.json()["owner_email"] == TEST_EMAIL

    readiness_res = client.get("/api/v1/system/readiness")
    assert readiness_res.status_code == 200
    readiness = readiness_res.json()
    assert readiness["phase"] == "phase_10_measurement_and_pilot"
    assert readiness["storage_backend"] == "sqlite_dev"
    assert set(readiness["integrations"].keys()) == {
        "supabase_configured",
        "groq_configured",
        "resend_configured",
        "telegram_configured",
    }

    logout_res = client.post("/api/v1/auth/logout", headers=headers)
    assert logout_res.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_login_throttles_after_repeated_failures(client: TestClient) -> None:
    headers = _csrf_headers(client)
    for _ in range(3):
        bad = client.post(
            "/api/v1/auth/login",
            json={"email": TEST_EMAIL, "password": "wrong-password"},
            headers=headers,
        )
        assert bad.status_code == 401

    throttled = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    )
    assert throttled.status_code == 429
    assert "Retry-After" in throttled.headers


def test_login_accepts_configured_username_and_returns_display_name(tmp_path) -> None:
    settings = Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        cors_origins="http://localhost:5174",
        owner_email=TEST_EMAIL,
        owner_display_name="Emmanuel Nwobodo",
        owner_username="Emmanuel Nwobodo",
        owner_password_hash=hash_password(TEST_PASSWORD),
        dev_sqlite_path=str(tmp_path / "username_login.db"),
    )
    client = TestClient(create_app(settings_override=settings))
    headers = _csrf_headers(client, origin="http://localhost:5174")

    response = client.post(
        "/api/v1/auth/login",
        json={"identifier": "Emmanuel Nwobodo", "password": TEST_PASSWORD},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["authenticated"] is True

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["display_name"] == "Emmanuel Nwobodo"
    assert me.json()["username"] == "Emmanuel Nwobodo"


def test_recovery_code_consumption_survives_restart(
    tmp_path, totp_bundle: tuple[str, list[str], list[str]]
) -> None:
    secret, plain_codes, hashed_codes = totp_bundle
    settings = Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        owner_email=TEST_EMAIL,
        owner_password_hash=hash_password(TEST_PASSWORD),
        totp_enabled=True,
        owner_totp_secret=secret,
        owner_recovery_code_hashes=",".join(hashed_codes),
        dev_sqlite_path=str(tmp_path / "recovery_restart.db"),
    )

    first = TestClient(create_app(settings_override=settings))
    first_headers = _csrf_headers(first)
    assert first.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=first_headers,
    ).status_code == 200
    assert first.post(
        "/api/v1/auth/verify-2fa",
        json={"code": plain_codes[0], "is_recovery_code": True},
        headers=first_headers,
    ).status_code == 200

    second = TestClient(create_app(settings_override=settings))
    second_headers = _csrf_headers(second)
    assert second.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=second_headers,
    ).status_code == 200
    reused = second.post(
        "/api/v1/auth/verify-2fa",
        json={"code": plain_codes[0], "is_recovery_code": True},
        headers=second_headers,
    )
    assert reused.status_code == 401


def test_totp_2fa_and_single_use_recovery_code(
    totp_bundle: tuple[str, list[str], list[str]],
) -> None:
    secret, plain_codes, hashed_codes = totp_bundle
    settings = Settings(
        environment="development",
        session_secret="test-session-secret-minimum-32-characters-long",
        csrf_secret="test-csrf-secret-minimum-32-characters-long",
        cookie_secure=False,
        cookie_samesite="lax",
        cors_origins="http://localhost:5173",
        owner_email=TEST_EMAIL,
        owner_password_hash=hash_password(TEST_PASSWORD),
        totp_enabled=True,
        owner_totp_secret=secret,
        owner_recovery_code_hashes=",".join(hashed_codes),
    )
    client = TestClient(create_app(settings_override=settings))
    headers = _csrf_headers(client)

    step1 = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    )
    assert step1.status_code == 200
    assert step1.json() == {"authenticated": False, "requires_totp": True, "owner_email": None}
    assert client.get("/api/v1/auth/me").status_code == 401

    invalid_totp = client.post(
        "/api/v1/auth/verify-2fa",
        json={"code": "000000", "is_recovery_code": False},
        headers=headers,
    )
    assert invalid_totp.status_code == 401

    valid_code = pyotp.TOTP(secret).now()
    step2 = client.post(
        "/api/v1/auth/verify-2fa",
        json={"code": valid_code, "is_recovery_code": False},
        headers=headers,
    )
    assert step2.status_code == 200
    assert step2.json()["authenticated"] is True
    assert client.get("/api/v1/auth/me").status_code == 200

    # Logout and authenticate using a single-use recovery code
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    ).status_code == 200

    rec_ok = client.post(
        "/api/v1/auth/verify-2fa",
        json={"code": plain_codes[0], "is_recovery_code": True},
        headers=headers,
    )
    assert rec_ok.status_code == 200

    # Reusing the same recovery code must fail
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.post(
        "/api/v1/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        headers=headers,
    ).status_code == 200
    rec_reuse = client.post(
        "/api/v1/auth/verify-2fa",
        json={"code": plain_codes[0], "is_recovery_code": True},
        headers=headers,
    )
    assert rec_reuse.status_code == 401
