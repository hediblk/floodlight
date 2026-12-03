import asyncio
import hmac
import os
from urllib.parse import urlsplit
from uuid import UUID

import jwt

DEV_USER = UUID(int=1)
ALGORITHMS = ("ES256", "RS256")


class Auth:
    def __init__(self):
        self.dev_token = os.environ.get("ASK_DEV_TOKEN")
        if self.dev_token and "RENDER" in os.environ:
            raise RuntimeError("ASK_DEV_TOKEN is only available for local development.")
        project = os.environ.get("SUPABASE_URL", "").rstrip("/")
        if "RENDER" in os.environ and urlsplit(project).scheme != "https":
            raise RuntimeError("Set an HTTPS SUPABASE_URL on Render.")
        self.issuer = f"{project}/auth/v1" if project else None
        self.keys = jwt.PyJWKClient(f"{self.issuer}/.well-known/jwks.json", lifespan=300,
                                   timeout=5, cooldown_duration=0) if self.issuer else None

    async def user(self, header):
        scheme, _, token = (header or "").partition(" ")
        if scheme.lower() != "bearer" or not token or any(c.isspace() for c in token):
            return None
        if self.dev_token and hmac.compare_digest(token.encode(), self.dev_token.encode()):
            return DEV_USER
        if self.keys is None:
            return None
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") not in ALGORITHMS or not isinstance(header.get("kid"), str):
                return None
            key = await asyncio.to_thread(self.keys.get_signing_key, header["kid"])
            if key.algorithm_name != header["alg"]:
                return None
            claims = jwt.decode(token, key.key, algorithms=[key.algorithm_name], issuer=self.issuer,
                                audience="authenticated",
                                options={"require": ["exp", "aud", "iss", "sub"]})
            return UUID(claims["sub"])
        except (jwt.PyJWTError, ValueError, TypeError):
            return None
