from enum import StrEnum


class UserRole(StrEnum):
    SUPER_ADMIN = "SUPER_ADMIN"
    ORGANIZATION_ADMIN = "ORGANIZATION_ADMIN"
    MEMBER = "MEMBER"


class TokenType(StrEnum):
    ACCESS = "access"
    REFRESH = "refresh"


class SubscriptionStatus(StrEnum):
    ACTIVE = "active"
    TRIALING = "trialing"
    PAST_DUE = "past_due"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class InvitationStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    EXPIRED = "expired"
    REVOKED = "revoked"


class UsageMetric(StrEnum):
    USERS = "users"
    STORAGE = "storage"
    API_REQUESTS = "api_requests"


class PermissionAction(StrEnum):
    CREATE = "create"
    READ = "read"
    UPDATE = "update"
    DELETE = "delete"
    MANAGE = "manage"


DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

PASSWORD_MIN_LENGTH = 8

REQUEST_ID_HEADER = "X-Request-ID"
TENANT_HEADER = "X-Organization-ID"
