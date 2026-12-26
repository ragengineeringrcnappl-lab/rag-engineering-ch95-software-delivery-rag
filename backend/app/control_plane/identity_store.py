"""Demo identity provider. Issues HMAC-signed tokens for the fixture identities.

Production replaces this with OIDC (for example Microsoft Entra ID). The claim names stay the same.
"""

from __future__ import annotations

from app.ingestion import connector
from app.security.tokens import issue_token

TOKEN_TTL_SECONDS = 3600


class IdentityStore:
    def __init__(self, fixtures_dir: str):
        self._by_sub = {i["sub"]: i for i in connector.load_identities(fixtures_dir)}

    def get(self, sub: str) -> dict | None:
        return self._by_sub.get(sub)

    def all(self) -> list[dict]:
        return list(self._by_sub.values())

    def login(self, sub: str, secret: str) -> tuple[str, dict] | None:
        identity = self.get(sub)
        if identity is None:
            return None
        claims = {"sub": sub, "tenant_id": identity["tenant_id"], "roles": identity["roles"],
                  "display_name": identity["display_name"]}
        return issue_token(claims, secret, TOKEN_TTL_SECONDS), claims
