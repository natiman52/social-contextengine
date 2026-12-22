from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


class TransientPublishError(Exception):
    """A publisher failed in a way that is safe to retry."""


@dataclass
class FetchedItem:
    external_id: str
    source_url: str
    title: str
    body: str
    content_hash: str
    metadata: dict[str, Any] = field(default_factory=dict)
    published_at: datetime | None = None


@dataclass
class PublishResult:
    success: bool
    external_post_id: str = ""
    error: str = ""


class SourcePlugin(ABC):
    @abstractmethod
    def fetch(self, config: dict) -> list[FetchedItem]:
        """Return new items for one source config. Config secrets are already resolved."""


class AIProviderPlugin(ABC):
    @abstractmethod
    def synthesize(self, config: dict, prompt: str, schema: type) -> dict:
        """Return a dict that validates against the requested schema."""


class PublisherPlugin(ABC):
    def prepare(self, account) -> dict:
        from apps.core.secrets import resolve_secrets

        return resolve_secrets(account.credentials or {})

    def validate(self, config: dict, body: str, char_limit: int) -> None:
        if char_limit and len(body) > char_limit:
            raise ValueError(f"Body is {len(body)} characters; limit is {char_limit}")

    @abstractmethod
    def publish(self, config: dict, body: str, media: dict | None = None) -> PublishResult:
        """Publish one variant body. Config secrets are already resolved."""
