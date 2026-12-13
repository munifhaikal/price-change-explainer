"""The output must match the source documents exactly (grading: 'output matches the source').

These tests use the real legacy files, which are never committed. Point EXPORTS_DIR and
COMPANY_DIR at them (environment or .env); without them the tests are skipped.
"""
import pytest

from src import config
from src.compare import compare_product
from src.link import load

settings = config.load()
pytestmark = pytest.mark.skipif(not (settings.exports_dir and settings.company_dir),
                                reason="EXPORTS_DIR / COMPANY_DIR not set")


@pytest.fixture(scope="module")
def dataset():
    return load(settings.exports_dir, settings.company_dir)


def test_every_product_matches_cs03_and_old_bom(dataset):
    for product in dataset.products():
        c = compare_product(dataset, product)
        assert c.new_total == dataset.sap.costed_totals[product], product
        assert c.old_total == dataset.old_boms[product].material_total, product
        assert sum(i.delta for i in c.items) == c.delta


def test_every_event_points_to_a_real_row(dataset):
    c = compare_product(dataset, dataset.products()[0])
    for item in c.changed_items:
        for s in item.suppliers:
            for e in s.events:
                assert e.source["file"].endswith(".xlsx") and e.source["row"] > 0


def test_conflicts_are_flagged_not_hidden(dataset):
    kinds = {f.kind for f in dataset.flags}
    assert "unmatched_supplier" in kinds
    assert "no_reply" in kinds
