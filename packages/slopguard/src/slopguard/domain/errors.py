"""Domain-level exceptions."""


class DomainError(ValueError):
    """A value violates a domain invariant."""


class InvalidPackageNameError(DomainError):
    """A package name breaks its ecosystem's naming rules."""


class UnknownEcosystemError(DomainError):
    """No ecosystem strategy is registered under the requested id."""
