def test_infos_totals(api):
    response = api("/infos")
    assert response.status_code == 200
    data = response.json()
    assert data["total_architects"] == 513
    assert data["total_persons"] == 355
    assert data["total_buildings"] == 2327
    assert data["total_places"] == 2750


def test_infos_most_cited_architects(api):
    data = api("/infos").json()
    most_cited = data["most_cited_architects"]
    assert len(most_cited) == 15
    assert most_cited[0] == {
        "id": 689,
        "name": "VIOLLET-LE-DUC Eugène, Emmanuel",
        "legacy_id": 504,
        "total": 53,
    }
    assert [a["total"] for a in most_cited[:3]] == [53, 33, 32]
    totals = [a["total"] for a in most_cited]
    assert totals == sorted(totals, reverse=True)


def test_infos_most_cited_buildings(api):
    data = api("/infos").json()
    most_cited = data["most_cited_buildings"]
    assert len(most_cited) == 15
    assert most_cited[0]["id"] == 16
    assert most_cited[0]["label"] == "Paris, cathédrale Notre-Dame"
    assert most_cited[0]["total"] == 16
    # without placename, the label uses the building type
    moulins = next(b for b in most_cited if b["id"] == 1172)
    assert moulins["label"] == "Moulins, cathédrale"


def test_infos_limit(api):
    data = api("/infos", limit=3).json()
    assert len(data["most_cited_architects"]) == 3
    assert len(data["most_cited_buildings"]) == 3
    assert api("/infos", limit=0).status_code == 422
