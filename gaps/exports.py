import csv
import json
from collections.abc import Iterable, Iterator
from decimal import Decimal
from typing import NamedTuple
from unicodedata import normalize

from .models import GapRun
from .ranking import RankedGap

WIKI_TEXT_ENTITIES = str.maketrans(
    {character: f"&#{ord(character)};" for character in "&<>[]{}|'!=_*#;:"}
)


type CsvCell = str | int | Decimal | None


class ExportRecord(NamedTuple):
    rank: int
    page_id: int
    title: str
    article_url: str
    importance: str
    quality: str
    length_bytes: int | None
    pageviews: int | None
    observed_days: int | None
    requested_days: int | None
    importance_score: Decimal
    quality_score: Decimal
    pageviews_score: Decimal
    score: Decimal


def _record(row: RankedGap) -> ExportRecord:
    article = row.candidate
    stats = row.pageviews
    parts = row.score_parts
    return ExportRecord(
        row.rank,
        article.page_id,
        article.title,
        f"https://en.wikipedia.org/?curid={article.page_id}",
        article.importance,
        article.quality,
        article.length_bytes,
        stats.total_views if stats is not None else None,
        stats.observed_days if stats is not None else None,
        stats.requested_days if stats is not None else None,
        parts.importance,
        parts.quality,
        parts.pageviews,
        parts.total,
    )


class CsvBuffer:
    def write(self, value: str) -> str:
        return value


def csv_rows(rows: Iterable[RankedGap]) -> Iterator[str]:
    return csv_table(ExportRecord._fields, map(_record, rows))


def csv_table(
    fields: Iterable[str], rows: Iterable[Iterable[CsvCell]]
) -> Iterator[str]:
    writer = csv.writer(CsvBuffer(), quoting=csv.QUOTE_ALL)
    yield "\ufeff"
    yield writer.writerow(fields)
    for row in rows:
        yield writer.writerow(_csv_cell(value) for value in row)


def _csv_cell(value: CsvCell) -> CsvCell:
    if isinstance(value, str):
        start = normalize("NFKC", value).lstrip("\ufeff \t\r\n").lstrip()
        if start.startswith(("=", "+", "-", "@")) or value.startswith(
            ("\r", "\n", "\t")
        ):
            return "'" + value
    return value


def run_metadata(run: GapRun) -> dict[str, str | dict[str, str] | dict[str, int]]:
    return {
        "id": str(run.pk),
        "project": run.project,
        "language": run.language,
        "pageview_window": {
            "start": run.window_start.isoformat(),
            "end": run.window_end.isoformat(),
        },
        "weights": {
            "importance": run.importance_weight,
            "quality": run.quality_weight,
            "pageviews": run.pageviews_weight,
        },
    }


def result_record(row: RankedGap) -> dict[str, str | int | float | None]:
    return {
        field: float(value) if isinstance(value, Decimal) else value
        for field, value in _record(row)._asdict().items()
    }


def json_rows(run: GapRun, rows: Iterable[RankedGap]) -> Iterator[str]:
    yield (
        '{"run": '
        + json.dumps(run_metadata(run), ensure_ascii=False)
        + ', "results": ['
    )
    for index, row in enumerate(rows):
        yield (",\n" if index else "\n") + json.dumps(
            result_record(row), ensure_ascii=False
        )
    yield "]}\n"


def wikitext_rows(rows: Iterable[RankedGap]) -> Iterator[str]:
    yield '{| class="wikitable sortable"\n'
    yield (
        "! Rank !! English article !! Importance !! Quality !! Length (bytes) !! Pageviews "
        "!! Days observed !! Importance score !! Quality score !! Pageviews score !! Score\n"
    )
    for row in rows:
        record = _record(row)
        views: str | int = "Skipped" if record.requested_days is None else "Unavailable"
        if record.pageviews is not None:
            views = record.pageviews
        coverage = (
            ""
            if record.requested_days is None
            else f"{record.observed_days}/{record.requested_days}"
        )
        cells = (
            record.rank,
            f"[{record.article_url} {_wiki_text(record.title)}]",
            _wiki_text(record.importance),
            _wiki_text(record.quality),
            record.length_bytes if record.length_bytes is not None else "Unavailable",
            views,
            coverage,
            record.importance_score,
            record.quality_score,
            record.pageviews_score,
            record.score,
        )
        yield "|-\n" + "".join(f"| {cell}\n" for cell in cells)
    yield "|}\n"


def _wiki_text(value: str) -> str:
    return " ".join(value.splitlines()).translate(WIKI_TEXT_ENTITIES)
