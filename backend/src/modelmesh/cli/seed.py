"""Idempotent seed script registering default providers and model pricing metadata."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from modelmesh.core.config import get_settings
from modelmesh.core.logging import configure_logging
from modelmesh.db import models as _orm_models  # noqa: F401  # Register all SQLAlchemy mappers.
from modelmesh.db.session import DatabaseManager
from modelmesh.modules.catalog.models import Model, Provider

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ModelSeed:
    model_key: str
    display_name: str
    context_window: int
    input_cost_micro_usd_per_1k: int
    output_cost_micro_usd_per_1k: int
    capabilities: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ProviderSeed:
    slug: str
    display_name: str
    base_url: str
    is_local: bool
    models: tuple[ModelSeed, ...]


DEFAULT_CATALOG: tuple[ProviderSeed, ...] = (
    ProviderSeed(
        slug="mock",
        display_name="Mock Provider (Deterministic Testing)",
        base_url="http://localhost:0/mock",
        is_local=True,
        models=(
            ModelSeed(
                model_key="mock-gpt-4o-mini",
                display_name="Mock GPT-4o Mini",
                context_window=128_000,
                input_cost_micro_usd_per_1k=150,
                output_cost_micro_usd_per_1k=600,
                capabilities={"chat": True, "json_mode": True},
            ),
            ModelSeed(
                model_key="mock-fallback-fast",
                display_name="Mock Fallback Fast",
                context_window=32_000,
                input_cost_micro_usd_per_1k=50,
                output_cost_micro_usd_per_1k=150,
                capabilities={"chat": True},
            ),
        ),
    ),
    ProviderSeed(
        slug="openai",
        display_name="OpenAI",
        base_url="https://api.openai.com/v1",
        is_local=False,
        models=(
            ModelSeed(
                model_key="gpt-4o-mini",
                display_name="GPT-4o Mini",
                context_window=128_000,
                input_cost_micro_usd_per_1k=150,
                output_cost_micro_usd_per_1k=600,
                capabilities={"chat": True, "json_mode": True, "tools": True},
            ),
            ModelSeed(
                model_key="gpt-4o",
                display_name="GPT-4o",
                context_window=128_000,
                input_cost_micro_usd_per_1k=2_500,
                output_cost_micro_usd_per_1k=10_000,
                capabilities={"chat": True, "json_mode": True, "tools": True},
            ),
        ),
    ),
    ProviderSeed(
        slug="gemini",
        display_name="Google Gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        is_local=False,
        models=(
            ModelSeed(
                model_key="gemini-2.0-flash",
                display_name="Gemini 2.0 Flash",
                context_window=1_000_000,
                input_cost_micro_usd_per_1k=100,
                output_cost_micro_usd_per_1k=400,
                capabilities={"chat": True, "json_mode": True},
            ),
        ),
    ),
    ProviderSeed(
        slug="anthropic",
        display_name="Anthropic",
        base_url="https://api.anthropic.com/v1",
        is_local=False,
        models=(
            ModelSeed(
                model_key="claude-3-5-haiku-latest",
                display_name="Claude 3.5 Haiku",
                context_window=200_000,
                input_cost_micro_usd_per_1k=800,
                output_cost_micro_usd_per_1k=4_000,
                capabilities={"chat": True, "tools": True},
            ),
        ),
    ),
    ProviderSeed(
        slug="ollama",
        display_name="Ollama (Local)",
        base_url="http://localhost:11434",
        is_local=True,
        models=(
            ModelSeed(
                model_key="llama3.2",
                display_name="Llama 3.2 (Local)",
                context_window=128_000,
                input_cost_micro_usd_per_1k=0,
                output_cost_micro_usd_per_1k=0,
                capabilities={"chat": True},
            ),
        ),
    ),
)


async def seed_default_catalog(session: AsyncSession) -> tuple[int, int]:
    """Insert missing default providers and models idempotently.

    Returns (providers_created, models_created).
    """
    providers_created = 0
    models_created = 0

    for p_seed in DEFAULT_CATALOG:
        provider = await session.scalar(select(Provider).where(Provider.slug == p_seed.slug))
        if provider is None:
            provider = Provider(
                slug=p_seed.slug,
                display_name=p_seed.display_name,
                base_url=p_seed.base_url,
                is_local=p_seed.is_local,
                is_enabled=True,
                config_json={},
            )
            session.add(provider)
            await session.flush()
            providers_created += 1

        for m_seed in p_seed.models:
            existing_model = await session.scalar(
                select(Model).where(
                    Model.provider_id == provider.id,
                    Model.model_key == m_seed.model_key,
                )
            )
            if existing_model is None:
                session.add(
                    Model(
                        provider_id=provider.id,
                        model_key=m_seed.model_key,
                        display_name=m_seed.display_name,
                        context_window=m_seed.context_window,
                        input_cost_micro_usd_per_1k=m_seed.input_cost_micro_usd_per_1k,
                        output_cost_micro_usd_per_1k=m_seed.output_cost_micro_usd_per_1k,
                        capabilities=dict(m_seed.capabilities),
                        is_enabled=True,
                    )
                )
                models_created += 1

    return providers_created, models_created


async def _main() -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, log_format=settings.log_format)
    db_manager = DatabaseManager(settings)
    try:
        async with db_manager.session_factory() as session:
            providers_created, models_created = await seed_default_catalog(session)
            await session.commit()
            logger.info(
                "Catalog seed completed",
                extra={
                    "providers_created": providers_created,
                    "models_created": models_created,
                },
            )
    finally:
        await db_manager.dispose()


if __name__ == "__main__":
    asyncio.run(_main())
