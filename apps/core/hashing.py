import hashlib


def make_content_hash(*parts: str) -> str:
    payload = "\n".join((part or "").strip() for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
