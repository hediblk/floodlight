import asyncio
import hmac
import os
from urllib.parse import urlsplit

import jwt

DEV_USER = "dev_user"


class Auth:
    def __init__(self, origins=()):
        self.dev_token = os.environ.get("ASK_DEV_TOKEN")
        if self.dev_token and "RENDER" in os.environ:
            raise RuntimeError("ASK_DEV_TOKEN is only available for local development.")
        self.issuer = os.environ.get("CLERK_ISSUER", "").rstrip("/") or None
        if "RENDER" in os.environ and urlsplit(self.issuer or "").scheme != "https":
            raise RuntimeError("Set an HTTPS CLERK_ISSUER on Render.")
        self.origins = set(origins)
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
            if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
                return None
            key = await asyncio.to_thread(self.keys.get_signing_key, header["kid"])
            claims = jwt.decode(token, key.key, algorithms=["RS256"], issuer=self.issuer, leeway=5,
                                options={"require": ["exp", "nbf", "iss", "sub", "azp"]})
            user = claims["sub"]
            if claims["azp"] not in self.origins or not isinstance(user, str) or not user.startswith("user_"):
                return None
            return user
        except (jwt.PyJWTError, KeyError, TypeError):
            return None
