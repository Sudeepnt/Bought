import pytest


@pytest.fixture(autouse=True)
def no_real_fact_checkers(monkeypatch):
    """No test reads a real fact-checker's feed. A test that wants verdicts hands verify.run or verify.collect its own fetch."""
    from pipeline import verify
    monkeypatch.setattr(verify, 'NETWORK', False)


@pytest.fixture
def small_paper_media_unit_test(monkeypatch):
    """Isolate older media/layout fixtures from the full public-edition contract.

    Opt-in only: contract tests and all production paths keep the real gates.
    These tests deliberately use one or two stories to inspect file handling.
    """
    from pipeline import edition_contract
    monkeypatch.setattr(edition_contract, 'require_count', lambda *a, **k: None)
    monkeypatch.setattr(edition_contract, 'require_explanations', lambda *a, **k: None)
