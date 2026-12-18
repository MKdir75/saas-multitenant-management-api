from fastapi import HTTPException, status


class AppException(Exception):
    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class AuthenticationException(AppException):
    def __init__(self, message: str = "Authentication required"):
        super().__init__(
            message,
            status.HTTP_401_UNAUTHORIZED,
        )


class InvalidCredentialsException(AuthenticationException):
    def __init__(self, message: str = "Invalid email or password"):
        super().__init__(message)


class InactiveUserException(AppException):
    def __init__(self, message: str = "User account is inactive"):
        super().__init__(
            message,
            status.HTTP_403_FORBIDDEN,
        )


class PermissionDeniedException(AppException):
    def __init__(self, message: str = "Permission denied"):
        super().__init__(
            message,
            status.HTTP_403_FORBIDDEN,
        )


class ResourceNotFoundException(AppException):
    def __init__(self, message: str = "Resource not found"):
        super().__init__(
            message,
            status.HTTP_404_NOT_FOUND,
        )


class ResourceConflictException(AppException):
    def __init__(self, message: str = "Resource already exists"):
        super().__init__(
            message,
            status.HTTP_409_CONFLICT,
        )


class TenantIsolationException(AppException):
    def __init__(self, message: str = "Organization access denied"):
        super().__init__(
            message,
            status.HTTP_403_FORBIDDEN,
        )


class SubscriptionLimitException(AppException):
    def __init__(self, message: str = "Subscription limit exceeded"):
        super().__init__(
            message,
            status.HTTP_403_FORBIDDEN,
        )


def register_exception_handlers(app):
    @app.exception_handler(AppException)
    async def app_exception_handler(request, exc: AppException):
        from fastapi.responses import JSONResponse

        return JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "message": exc.message,
            },
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request, exc: HTTPException):
        from fastapi.responses import JSONResponse

        return JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "message": exc.detail,
            },
            headers=exc.headers,
        )
