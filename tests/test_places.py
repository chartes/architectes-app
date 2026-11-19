def test_places_index(api):
    response = api("/places")
    assert response.status_code == 200
    assert response.json()["total"] == 2750


def test_places_filters(api):
    data = api("/places", architect_id=2).json()
    assert data["total"] == 10
    for place in data["items"]:
        assert 2 in [a["id"] for a in place["architects"]]

    data = api("/places", q="houmeau").json()
    assert 2 in [p["id"] for p in data["items"]]


def test_place(api):
    response = api("/places/2")
    assert response.status_code == 200
    assert response.json() == {
        "id": 2,
        "town": "Angoulême",
        "type": "Église",
        "building_name": "Saint-Jacques de l'Houmeau",
        "architects": [{"id": 1, "name": "ABADIE Paul, père", "legacy_id": 0}],
    }


def test_place_not_found(api):
    assert api("/places/999999").status_code == 404
