def test_buildings_index(api):
    response = api("/buildings")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2327
    first = data["items"][0]
    assert (first["town"], first["type"], first["placename"]) == ("Abbeville", "église", "église Saint-Wulfran")


def test_buildings_index_all_pages(api):
    ids = []
    for page in (1, 2, 3):
        ids += [b["id"] for b in api("/buildings", size=1000, page=page).json()["items"]]
    assert len(ids) == 2327
    assert len(set(ids)) == 2327


def test_buildings_total_architects(api):
    for building in api("/buildings", size=200).json()["items"]:
        assert building["total_architects"] == len(building["architects"])


def test_buildings_sort_by_architects(api):
    items = api("/buildings", sort="architects", order="desc", size=3).json()["items"]
    assert [b["id"] for b in items] == [16, 771, 1172]
    assert [b["total_architects"] for b in items] == [16, 9, 7]


def test_buildings_sort_by_type(api):
    items = api("/buildings", sort="type", size=1).json()["items"]
    assert items[0]["type"] == "abattoirs"
    items = api("/buildings", sort="town", order="desc", size=1).json()["items"]
    assert items[0]["town"] >= "Y"


def test_buildings_invalid_sort(api):
    assert api("/buildings", sort="foo").status_code == 422
    assert api("/buildings", order="up").status_code == 422


def test_buildings_filters(api):
    data = api("/buildings", town="Paris", type="cathédrale").json()
    assert [b["label"] for b in data["items"]] == ["Paris, cathédrale Notre-Dame"]

    assert api("/buildings", q="notre-dame").json()["total"] == 29

    data = api("/buildings", architect_id=2).json()
    assert [b["id"] for b in data["items"]] == [16]


def test_building_types(api):
    response = api("/buildings/types", limit=2)
    assert response.status_code == 200
    assert response.json() == [{"value": "abattoirs", "total": 12}, {"value": "abbaye", "total": 14}]
    types = {row["value"]: row["total"] for row in api("/buildings/types").json()}
    assert types["église"] == 752


def test_building_towns(api):
    towns = {row["value"]: row["total"] for row in api("/buildings/towns", q="aix").json()}
    assert towns["Aix-en-Provence"] == 11
    assert "Roubaix" in towns


def test_building(api):
    response = api("/buildings/16")
    assert response.status_code == 200
    data = response.json()
    assert data["label"] == "Paris, cathédrale Notre-Dame"
    assert data["total_architects"] == 16
    names = [a["name"] for a in data["architects"]]
    assert names[0] == "ABADIE Paul"
    assert "VIOLLET-LE-DUC Eugène, Emmanuel" in names


def test_building_not_found(api):
    assert api("/buildings/999999").status_code == 404
