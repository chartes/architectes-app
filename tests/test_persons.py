def test_persons_index(api):
    response = api("/persons", size=1000)
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 355
    assert len(data["items"]) == 355
    assert all(person["architects"] for person in data["items"])


def test_persons_index_order(api):
    names = [p["name"] for p in api("/persons", size=4).json()["items"]]
    assert names == ["Abraham (Paul)", "Adam (Edmond)", "Adam (Edouard)", "Adhémar"]


def test_persons_filter_by_architect(api):
    data = api("/persons", architect_id=2).json()
    assert data["total"] == 6
    assert "Alaux" in [p["name"] for p in data["items"]]
    for person in data["items"]:
        assert 2 in [a["id"] for a in person["architects"]]


def test_persons_filter_by_name_and_letter(api):
    assert [p["name"] for p in api("/persons", name="bauchal").json()["items"]] == ["Bauchal"]
    letters = {row["letter"]: row["total"] for row in api("/persons/letters").json()}
    assert sum(letters.values()) == 355
    assert api("/persons", letter="b").json()["total"] == letters["B"]


def test_person(api):
    response = api("/persons/6")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Bauchal"
    assert [a["name"] for a in data["architects"]] == [
        "ABADIE Paul, père",
        "DEDAUX Dominique",
        "LACROIX Joseph, Eugène",
        "RENOU Ludovic",
    ]
    assert data["architects"][0]["legacy_id"] == 0


def test_person_not_found(api):
    assert api("/persons/999999").status_code == 404


def test_person_endpoint_serves_architects_too(api):
    """Architects and cited persons share a table, so they share this endpoint."""
    archi = api("/persons/2").json()
    assert archi["is_architect"] is True
    assert archi["name"] == "ABADIE Paul"
    assert archi["biography"]
    assert archi["buildings"]

    cited = api("/persons/862").json()
    assert cited["is_architect"] is False
    assert cited["biography"] is None
    assert cited["architects"]
