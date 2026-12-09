import re
from dataclasses import dataclass

import jwt

IDENTIFIER = re.compile(r"[a-zA-Z0-9_-]{1,80}\Z")
KNOWLEDGE_ROLE = re.compile(r"fixture-[a-z0-9][a-z0-9-]{0,63}\Z")
ISSUER = "his-ai-sandbox-gateway"
AUDIENCE = "his-ai-sandbox-agent"


class AuthenticationError(Exception):
    pass


class PermissionDenied(Exception):
    pass


@dataclass(frozen=True)
class Actor:
    tenant: str
    subject: str
    session: str
    knowledge_role: str | None = None


def authenticate(authorization: str, secret: str, *, scope: str = "ai:use") -> Actor:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token or len(token) > 4096:
        raise AuthenticationError
    try:
        claims = jwt.decode(
            token, secret, algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE,
            options={"require": ["iat", "exp", "sub", "tenant", "sid", "scope", "jti"], "strict_aud": True},
        )
    except (jwt.InvalidTokenError, TypeError, ValueError) as error:
        raise AuthenticationError from error
    if (type(claims["iat"]) is not int or type(claims["exp"]) is not int
            or not 0 < claims["exp"] - claims["iat"] <= 30):
        raise AuthenticationError
    fields = [claims[key] for key in ("tenant", "sub", "sid")]
    if any(not isinstance(value, str) or not IDENTIFIER.fullmatch(value) for value in fields):
        raise AuthenticationError
    if claims["scope"] != scope:
        raise PermissionDenied
    role = claims.get("knowledge_role")
    if role is not None and (not isinstance(role, str) or not KNOWLEDGE_ROLE.fullmatch(role)):
        raise AuthenticationError
    tenant, subject, session = fields
    return Actor(tenant, subject, session, role)
