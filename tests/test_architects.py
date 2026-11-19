import re


# ---------------------------------------------------------------------
# Index
# ---------------------------------------------------------------------

def test_architects_index(api):
    response = api("/architects")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 513
    assert data["page"] == 1
    assert data["size"] == 50
    assert data["pages"] == 11
    assert len(data["items"]) == 50


def test_architects_index_order(api):
    items = api("/architects", size=3).json()["items"]
    assert [a["name"] for a in items] == ["ABADIE Paul", "ABADIE Paul, père", "ABRIC Pierre-Charles"]
    assert [a["legacy_id"] for a in items] == [1, 0, 2]


def test_architects_index_whole_page(api):
    data = api("/architects", size=1000).json()
    assert len(data["items"]) == 513
    assert len({a["id"] for a in data["items"]}) == 513
    assert api("/architects", size=1001).status_code == 422


def test_architects_index_buildings(api):
    items = api("/architects", size=2).json()["items"]
    abadie = items[0]
    assert len(abadie["buildings"]) == 1
    notre_dame = abadie["buildings"][0]
    assert notre_dame["id"] == 16
    assert notre_dame["label"] == "Paris, cathédrale Notre-Dame"
    assert len(notre_dame["co_architects"]) == 15
    assert abadie["id"] not in [a["id"] for a in notre_dame["co_architects"]]

    abadie_father = items[1]
    assert [b["label"] for b in abadie_father["buildings"]] == [
        "Angoulême, église Saint-Jacques de l'Houmeau",
        "Angoulême, lycée",
    ]


def test_architects_filter_by_letter_ignores_accents(api):
    data = api("/architects", letter="e").json()
    assert data["total"] == 8
    names = [a["name"] for a in data["items"]]
    assert names[:2] == ["ECK", "ÉPAILLY Alexandre, François"]


def test_architects_filter_by_name(api):
    data = api("/architects", name="viollet").json()
    assert [a["id"] for a in data["items"]] == [689]
    # accent insensitive
    assert api("/architects", name="epailly").json()["total"] == 1


def test_architects_letters(api):
    response = api("/architects/letters")
    assert response.status_code == 200
    letters = {row["letter"]: row["total"] for row in response.json()}
    assert letters["A"] == 15
    assert letters["E"] == 8
    assert "É" not in letters
    assert sum(letters.values()) == 513


# ---------------------------------------------------------------------
# Notice
# ---------------------------------------------------------------------

def test_architect_notice(api):
    response = api("/architects/2")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "ABADIE Paul"
    assert data["legacy_id"] == 1
    assert data["biography"].startswith("<p>Paris, 10 décembre 1812")
    assert data["bibliography"].startswith("<ul>")
    assert [b["id"] for b in data["buildings"]] == [16]
    assert len(data["places"]) == 10
    assert len(data["cited_by"]) == 19
    assert "Alaux" in [p["name"] for p in data["persons"]]


def test_architect_notice_see_also(api):
    data = api("/architects/2").json()
    assert [a["name"] for a in data["cites"]] == [
        "LABBÉ Pierre, Auguste",
        "MAGNE Lucien",
        "OHNET Léon",
        "REYNAUD François, Léonce",
        "VIOLLET-LE-DUC Eugène, Emmanuel",
    ]


def test_architect_notice_rewrites_legacy_links(api):
    biography = api("/architects/2").json()["biography"]
    # <a href="432">Reynaud</a> on the original site
    assert '<a href="/architects/575" data-architect-id="575">Reynaud</a>' in biography
    assert not re.search(r'<a href="\d+">', biography)


def test_architect_notice_links_to_existing_architects(api):
    data = api("/architects/2").json()
    linked_ids = {int(i) for i in re.findall(r'data-architect-id="(\d+)"', data["biography"])}
    assert linked_ids
    for architect_id in linked_ids:
        assert api(f"/architects/{architect_id}").status_code == 200


def test_architect_notice_from_legacy_id(api):
    response = api("/architects/legacy/504")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == 689
    assert data["name"] == "VIOLLET-LE-DUC Eugène, Emmanuel"


def test_architect_not_found(api):
    assert api("/architects/999999").status_code == 404
    assert api("/architects/legacy/9999").status_code == 404
    assert api("/architects/abc").status_code == 422


def test_architect_route_excludes_persons(api):
    # id 6 is a person (Bauchal), not an architect
    assert api("/architects/6").status_code == 404
