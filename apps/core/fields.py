import json

from cryptography.fernet import Fernet, InvalidToken
from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


def _fernet() -> Fernet:
    key = settings.FIELD_ENCRYPTION_KEY
    if isinstance(key, str):
        key = key.encode()
    return Fernet(key)


class EncryptedJSONField(models.TextField):
    """JSON stored as a Fernet token. ``env:VAR`` values stay literal until use."""

    description = "Encrypted JSON object"

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("blank", True)
        kwargs.setdefault("default", dict)
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        if kwargs.get("blank") is True:
            kwargs.pop("blank", None)
        if kwargs.get("default") is dict:
            kwargs.pop("default", None)
        return name, "apps.core.fields.EncryptedJSONField", args, kwargs

    def from_db_value(self, value, expression, connection):
        if value in (None, ""):
            return {}
        return self._decrypt(value)

    def to_python(self, value):
        if isinstance(value, dict):
            return value
        if value in (None, ""):
            return {}
        if isinstance(value, str):
            try:
                return self._decrypt(value)
            except (InvalidToken, ValueError):
                try:
                    parsed = json.loads(value)
                except json.JSONDecodeError as exc:
                    raise ValidationError("Invalid JSON") from exc
                if not isinstance(parsed, dict):
                    raise ValidationError("Encrypted JSON must be an object")
                return parsed
        raise ValidationError("Invalid encrypted JSON")

    def get_prep_value(self, value):
        if value in (None, ""):
            value = {}
        if isinstance(value, str):
            value = self.to_python(value)
        if not isinstance(value, dict):
            raise ValidationError("Encrypted JSON must be an object")
        payload = json.dumps(value, separators=(",", ":"), sort_keys=True).encode()
        return _fernet().encrypt(payload).decode()

    def formfield(self, **kwargs):
        kwargs.setdefault("form_class", forms.JSONField)
        return super().formfield(**kwargs)

    def _decrypt(self, value: str) -> dict:
        raw = _fernet().decrypt(value.encode()).decode()
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValidationError("Encrypted JSON must be an object")
        return parsed
