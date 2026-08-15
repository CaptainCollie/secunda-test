class DomainError(Exception):
    pass


class DuplicateKeyError(DomainError):
    pass


class IdempotencyConflictError(DomainError):
    pass
