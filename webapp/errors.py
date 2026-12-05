"""Errors and checks of the JSON API, shared by every handler."""


class HTTPError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def text(value, field, low=0, high=200):
    value = str(value if value is not None else "").strip()
    if not (low <= len(value) <= high):
        raise HTTPError(400, f"« {field} » doit faire entre {low} et {high} caractères.")
    return value


def number(value, field, low, high):
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise HTTPError(400, f"« {field} » doit être un nombre.")
    if not (low <= n <= high):
        raise HTTPError(400, f"« {field} » doit être entre {low:g} et {high:g}.")
    return n
