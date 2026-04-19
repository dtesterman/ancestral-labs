"""Exception hierarchy for ancestral-graph store and validation errors."""

from __future__ import annotations

from typing import Optional


class TreeStoreError(Exception):
    """Base exception for all tree store operations."""


class DuplicatePersonError(TreeStoreError):
    """Raised when attempting to add a person that already exists."""

    def __init__(
        self,
        message: str,
        *,
        person_id: Optional[str] = None,
        ancestry_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.person_id = person_id
        self.ancestry_id = ancestry_id


class DuplicateRelationshipError(TreeStoreError):
    """Raised when attempting to add a relationship that already exists."""

    def __init__(
        self,
        message: str,
        *,
        rel_type: Optional[str] = None,
        person1_id: Optional[str] = None,
        person2_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.rel_type = rel_type
        self.person1_id = person1_id
        self.person2_id = person2_id


class PersonNotFoundError(TreeStoreError):
    """Raised when a referenced person does not exist in the store."""

    def __init__(
        self,
        message: str,
        *,
        person_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.person_id = person_id


class ValidationError(TreeStoreError):
    """Raised when data fails validation constraints."""

    def __init__(
        self,
        message: str,
        *,
        field: Optional[str] = None,
        value: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.field = field
        self.value = value
