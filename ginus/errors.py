"""Expected application failures with stable, machine-readable codes.

Every failure that may reach a client is an ``AppError`` subclass. The HTTP
layer maps ``status_code`` to the response status and ``code`` to ``detail``;
the WebSocket layer forwards ``code`` and ``retryable`` in an error frame.
"""


class AppError(Exception):
    status_code = 500

    def __init__(self, code: str, *, retryable: bool = False):
        self.code = code
        self.retryable = retryable
        super().__init__(code)


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409


class InvalidError(AppError):
    status_code = 422


class UnavailableError(AppError):
    status_code = 503
