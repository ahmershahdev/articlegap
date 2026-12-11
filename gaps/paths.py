from uuid import UUID

from django.urls.converters import UUIDConverter
from django.utils.text import slugify

MAX_SLUG_LENGTH = 64


def record_key(label: str, identifier: UUID) -> str:
    slug = slugify(label.replace("_", " "), allow_unicode=True)[
        :MAX_SLUG_LENGTH
    ].rstrip("-")
    return f"{slug or 'article-gap'}-{identifier}"


class RecordKeyConverter(UUIDConverter):
    regex = rf"(?:[\w-]{{1,{MAX_SLUG_LENGTH}}}-)?{UUIDConverter.regex}"

    def to_python(self, value: str) -> UUID:
        return super().to_python(value[-36:])
