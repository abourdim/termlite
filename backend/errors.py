"""
TermLite — Error Types
Structured exceptions with HTTP status codes.
"""


class TermLiteError(Exception):
    status_code = 500
    def __init__(self, detail: str = "Internal error"):
        self.detail = detail
        super().__init__(detail)


class AuthError(TermLiteError):
    status_code = 401
    def __init__(self, detail: str = "Unauthorized"):
        super().__init__(detail)


class ForbiddenError(TermLiteError):
    status_code = 403
    def __init__(self, detail: str = "Forbidden"):
        super().__init__(detail)


class NotFoundError(TermLiteError):
    status_code = 404
    def __init__(self, detail: str = "Not found"):
        super().__init__(detail)


class ValidationError(TermLiteError):
    status_code = 422
    def __init__(self, detail: str = "Validation error"):
        super().__init__(detail)


class RateLimitError(TermLiteError):
    status_code = 429
    def __init__(self, detail: str = "Too many requests"):
        super().__init__(detail)


class ConnectionError_(TermLiteError):
    status_code = 502
    def __init__(self, detail: str = "Connection failed"):
        super().__init__(detail)
