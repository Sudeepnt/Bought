import pytest


@pytest.fixture
def small_paper_media_unit_test(monkeypatch):
    """Isolate older media/layout fixtures from the full public-edition contract.

    Opt-in only: contract tests and all production paths keep the real gates.
    These tests deliberately use one or two stories to inspect file handling.
    """
    from pipeline import edition_contract
    monkeypatch.setattr(edition_contract, 'require_count', lambda *a, **k: None)
    monkeypatch.setattr(edition_contract, 'require_explanations', lambda *a, **k: None)
