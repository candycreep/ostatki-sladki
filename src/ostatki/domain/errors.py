"""Base of all domain errors. They name the broken rule and carry no HTTP status codes."""


class DomainError(Exception):
    """A rule of the domain was not satisfied."""


class StorageUnavailable(Exception):
    """Temporary loss of the transactional store."""
