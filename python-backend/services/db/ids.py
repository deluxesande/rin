from uuid import UUID


def valid_uuid(value: str) -> bool:
    # A malformed id is treated like an unknown one (404), never a database error
    try:
        UUID(value)
    except ValueError:
        return False
    return True
