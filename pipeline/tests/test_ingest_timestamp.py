from datetime import datetime, timezone

import pytest

from pipeline.ingest import parse_iso


def test_fractional_utc_timestamp_can_be_ranked():
    assert parse_iso("2026-12-29T02:38:23.958000Z") == datetime(
        2026, 12, 29, 2, 38, 23, 958000, tzinfo=timezone.utc
    )
    assert parse_iso("2026-12-29T08:08:23+05:30") == parse_iso("2026-12-29T02:38:23Z")


def test_timestamp_requires_timezone():
    with pytest.raises(ValueError):
        parse_iso("2026-12-29T02:38:23")
