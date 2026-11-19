import pytest

from app.api.api_utils import (
    building_label,
    get_id_from_legacy,
    get_legacy_id,
    normalize_query,
    rewrite_legacy_links,
)
from app.api.database import SessionLocal
from app.models.models import Building


@pytest.fixture
def db(client):
    with SessionLocal() as session:
        yield session


def test_normalize_query():
    assert normalize_query("  Épailly ") == "epailly"
    assert normalize_query("Cœur") == "coeur"


@pytest.mark.parametrize(
    "town, type_, placename, expected",
    [
        ("Paris", "cathédrale", "cathédrale Notre-Dame", "Paris, cathédrale Notre-Dame"),
        ("Moulins", "cathédrale", None, "Moulins, cathédrale"),
        ("Paris", None, None, "Paris"),
    ],
)
def test_building_label(town, type_, placename, expected):
    assert building_label(Building(town=town, type=type_, placename=placename)) == expected


def test_legacy_ids(db):
    assert get_legacy_id(db, 1) == 0
    assert get_legacy_id(db, 689) == 504
    assert get_id_from_legacy(db, 504) == 689
    # persons (non-architects) have no legacy id
    assert get_legacy_id(db, 6) is None


def test_rewrite_legacy_links(db):
    html = '\n  <p>Voir <a href="432">Reynaud</a> et <a href="01">Abadie</a>.</p>'
    assert rewrite_legacy_links(db, html) == (
        '<p>Voir <a href="/architects/575" data-architect-id="575">Reynaud</a>'
        ' et <a href="/architects/2" data-architect-id="2">Abadie</a>.</p>'
    )


def test_rewrite_legacy_links_keeps_unknown_links(db):
    html = '<a href="99999">?</a> <a href="https://example.org">x</a>'
    assert rewrite_legacy_links(db, html) == html
    assert rewrite_legacy_links(db, None) is None
