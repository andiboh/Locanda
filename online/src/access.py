"""Who may manage the shops: whoever Cloudflare Access let in, checked a second time here.

Access stops strangers before they reach this program. If one day it were removed by
mistake, or did not cover an address, every management page would still ask for its
token: a JWT signed by Cloudflare (RS256), checked with the public keys of the team.
Same method as in SpesApp, with the standard library only.
"""

import base64
import hashlib
import json

HEADER = "Cf-Access-Jwt-Assertion"
# What RS256 puts in front of a SHA-256 digest before signing it (RFC 8017).
SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def _bytes(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def public_keys(certificates: dict) -> dict[str, tuple[int, int]]:
    return {key["kid"]: (int.from_bytes(_bytes(key["n"])), int.from_bytes(_bytes(key["e"])))
            for key in certificates.get("keys", []) if key.get("kty") == "RSA"}


def _signed_by(signed: bytes, signature: bytes, n: int, e: int) -> bool:
    length = (n.bit_length() + 7) // 8
    number = int.from_bytes(signature)
    if len(signature) != length or number >= n:
        return False
    digest = SHA256_PREFIX + hashlib.sha256(signed).digest()
    expected = b"\x00\x01" + b"\xff" * (length - len(digest) - 3) + b"\x00" + digest
    return pow(number, e, n).to_bytes(length) == expected


def problem(token: str, keys: dict[str, tuple[int, int]], audience: str, team: str, now: float) -> str:
    """Why the token is not good, or an empty string if it is."""
    try:
        head, content, signature = token.split(".")
        header, claims = json.loads(_bytes(head)), json.loads(_bytes(content))
        signature = _bytes(signature)
        # Only RS256: "alg": "none" is the oldest trick in the book.
        if header["alg"] != "RS256":
            return "algorithm"
        key = keys.get(header["kid"])
        if key is None:
            return "unknown key"
        if not _signed_by(f"{head}.{content}".encode(), signature, *key):
            return "signature"
        audiences = claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
        if audience not in audiences:
            return "another application"
        if claims["iss"] != f"https://{team}":
            return "another team"
        if not claims.get("nbf", 0) <= now < claims["exp"]:
            return "expired"
    except (ValueError, KeyError, TypeError, AttributeError):
        return "unreadable"
    return ""
