from __future__ import annotations

from fastapi import Request

from app.core.config import Settings
from app.integrations.google_maps import GoogleMapsDiscoverySource
from app.integrations.google_oauth import GoogleOAuthClient
from app.integrations.groq_client import GroqClient
from app.integrations.overpass import OverpassDiscoverySource
from app.integrations.repository import RelayRepository, build_repository
from app.integrations.resend_client import ResendClient
from app.integrations.telegram_client import TelegramClient


def init_repository(settings: Settings) -> RelayRepository:
    return build_repository(settings)


def get_repository(request: Request) -> RelayRepository:
    repo = getattr(request.app.state, "repository", None)
    if repo is None:
        settings: Settings = request.app.state.settings
        repo = build_repository(settings)
        request.app.state.repository = repo
    return repo


def get_telegram_client(request: Request) -> TelegramClient:
    client = getattr(request.app.state, "telegram_client", None)
    if client is None:
        settings: Settings = request.app.state.settings
        client = TelegramClient(
            bot_token=settings.telegram_bot_token,
            api_base_url=settings.telegram_api_base_url,
            frontend_base_url=settings.frontend_base_url,
        )
        request.app.state.telegram_client = client
    return client


def get_resend_client(request: Request) -> ResendClient:
    client = getattr(request.app.state, "resend_client", None)
    if client is None:
        settings: Settings = request.app.state.settings
        client = ResendClient(
            api_key=settings.resend_api_key,
            from_email=settings.resend_from_email,
        )
        request.app.state.resend_client = client
    return client


def get_ai_client(request: Request) -> GroqClient:
    client = getattr(request.app.state, "ai_client", None)
    if client is None:
        settings: Settings = request.app.state.settings
        client = GroqClient(
            api_key=settings.groq_api_key,
            base_url=settings.groq_base_url,
            model=settings.groq_model,
        )
        request.app.state.ai_client = client
    return client


def get_discovery_source(request: Request) -> OverpassDiscoverySource:
    source = getattr(request.app.state, "discovery_source", None)
    if source is None:
        settings: Settings = request.app.state.settings
        source = OverpassDiscoverySource(
            api_url=settings.overpass_api_url,
            fallback_api_urls=settings.overpass_fallback_url_list,
            user_agent=settings.overpass_user_agent,
            min_interval_seconds=settings.discovery_min_interval_seconds,
        )
        request.app.state.discovery_source = source
    return source


def get_google_maps_source(request: Request) -> GoogleMapsDiscoverySource:
    source = getattr(request.app.state, "google_maps_source", None)
    if source is None:
        settings: Settings = request.app.state.settings
        source = GoogleMapsDiscoverySource(
            api_key=settings.google_maps_api_key,
            api_url=settings.google_maps_api_url,
        )
        request.app.state.google_maps_source = source
    return source


def get_google_oauth_client(request: Request) -> GoogleOAuthClient:
    client = getattr(request.app.state, "google_oauth_client", None)
    if client is None:
        settings: Settings = request.app.state.settings
        client = GoogleOAuthClient(
            client_id=settings.google_oauth_client_id,
            client_secret=settings.google_oauth_client_secret,
            redirect_uri=settings.google_oauth_redirect_uri,
        )
        request.app.state.google_oauth_client = client
    return client
