"""Vendor-neutral object storage and processing queue interfaces.

PRD Feature 6 leaves the object-storage vendor, durable queue/worker system,
and worker identity/RLS model as open owner decisions. Defaults fail closed
instead of silently assuming a vendor or bypassing RLS.
"""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


class StorageError(Exception):
    """Base exception for object storage operations."""


class StorageUnavailableError(StorageError):
    """Raised when no object storage backend is configured or reachable."""


class StorageObjectNotFoundError(StorageError):
    """Raised when an expected object does not exist in storage."""


class QueueEnqueueError(Exception):
    """Raised when enqueuing a video analysis attempt fails."""


@dataclass(frozen=True)
class UploadTarget:
    """Target metadata returned to a client after quota reservation."""

    object_key: str
    upload_url: str
    method: str = "PUT"
    expires_in_seconds: int = 900


class ObjectStorage(Protocol):
    """Minimal object storage boundary for video uploads and cleanup."""

    @property
    def is_configured(self) -> bool: ...

    def create_upload_target(
        self, object_key: str, *, content_type: str, max_bytes: int
    ) -> UploadTarget: ...

    def head_size(self, object_key: str) -> int: ...

    def delete(self, object_key: str) -> None: ...


class UnconfiguredObjectStorage:
    """Fail-closed default storage adapter until a vendor is selected."""

    @property
    def is_configured(self) -> bool:
        return False

    def create_upload_target(
        self, object_key: str, *, content_type: str, max_bytes: int
    ) -> UploadTarget:
        raise StorageUnavailableError("Object storage backend is not configured")

    def head_size(self, object_key: str) -> int:
        raise StorageUnavailableError("Object storage backend is not configured")

    def delete(self, object_key: str) -> None:
        raise StorageUnavailableError("Object storage backend is not configured")


class ProcessingQueue(Protocol):
    """Minimal durable queue boundary for asynchronous video analysis jobs."""

    @property
    def is_configured(self) -> bool: ...

    def enqueue(self, attempt_id: UUID, *, video_id: UUID, owner_id: UUID) -> None: ...


class UnconfiguredProcessingQueue:
    """Safe default leaving attempts durably queued in PostgreSQL."""

    @property
    def is_configured(self) -> bool:
        return False

    def enqueue(self, attempt_id: UUID, *, video_id: UUID, owner_id: UUID) -> None:
        return None
