"""Domain exceptions for DriveAlert backend services."""

from __future__ import annotations


class BackendServiceError(Exception):
    """Base error raised by backend domain services."""


class NotFoundError(BackendServiceError):
    """Raised when a requested resource does not exist."""


class ConflictError(BackendServiceError):
    """Raised when a resource conflicts with an existing unique record or state."""


class ValidationError(BackendServiceError):
    """Raised when business-rule validation fails."""
