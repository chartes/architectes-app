"""Validation import, run on a temporary copy of the database with test files."""

import csv
import shutil

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.api.database import engine as app_engine
from app.models.models import (
    Building, BuildingEdit, ExternalLink, Localisation, Person, PersonEdit, Place, Territory, builtBy_table,
    placeArchitect_table,
)
from app.validations import import_validations

VALIDATION_COLUMNS = ["id_batiment", "commune", "type", "batiment", "architecte", "co_architectes",
                      "proposition_confiance", "proposition_insee", "proposition_motif",
                      "recherche_web_statut", "recherche_web_insee", "recherche_web_commune",
                      "recherche_web_edifice", "recherche_web_sources",
                      "insee_valide", "wikidata_lieu_valide", "wikidata_batiment_valide", "long_lat",
                      "source_validation"]


def write_tsv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(header)
        w.writerows(rows)


def validation_row(building_id, insee="", place="", buildings="", source="", confidence="", proposal="",
                   web="", web_insee="", web_commune="", web_edifice="", long_lat=""):
    row = dict.fromkeys(VALIDATION_COLUMNS, "")
    row.update(id_batiment=str(building_id), insee_valide=insee, wikidata_lieu_valide=place,
               wikidata_batiment_valide=buildings, long_lat=long_lat, source_validation=source,
               proposition_confiance=confidence, proposition_insee=proposal, proposition_motif="test",
               recherche_web_statut=web, recherche_web_insee=web_insee, recherche_web_commune=web_commune,
               recherche_web_edifice=web_edifice, recherche_web_sources="https://example.org/notice" if web else "")
    return [row[c] for c in VALIDATION_COLUMNS]


@pytest.fixture
def db(tmp_path):
    copy = tmp_path / "architectes.sqlite"
    shutil.copy(app_engine.url.database, copy)
    engine = create_engine(f"sqlite:///{copy}")
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def insee_file(tmp_path):
    path = tmp_path / "insee_commune.tsv"
    rows = [
        ["75056", "REG_11", "DEP_75", "", "", "Paris", "", "(2.3488, 48.8534)", "", "Q90", "", "", "", "", "", ""],
        ["93066", "REG_11", "DEP_93", "", "", "Saint-Denis", "", "(2.3550, 48.9362)", "", "Q160506",
         "", "", "", "", "", ""],
        ["03190", "REG_84", "DEP_03", "", "", "Moulins", "", "", "", "Q193830", "", "", "", "", "", ""],
    ]
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f, delimiter="\t").writerows(rows)
    write_tsv(tmp_path / "insee_territoire.tsv", ["code", "kind", "label", "parent_code", "wikidata", "alias"], [
        ["FR", "pays", "France", "", "Q142", ""],
        ["DZ", "pays", "Algérie", "", "", ""],
        ["REG_11", "region", "Île-de-France", "FR", "Q13917", ""],
        ["DEP_93", "departement", "Seine-Saint-Denis", "REG_11", "Q12786", ""],
        ["DEP_03", "departement", "Allier", "REG_84", "Q12554", ""],
        ["HIST_berry", "region", "Berry", "FR", "Q827169", ""],
    ])
    return str(path)


@pytest.fixture
def validations_dir(tmp_path):
    folder = tmp_path / "validations"
    folder.mkdir()
    write_tsv(folder / "batiments_validation.tsv", VALIDATION_COLUMNS, [
        validation_row(39, insee="93066", buildings="Q184407", source="basilique Saint-Denis",
                       long_lat="(2.3600, 48.9359)"),
        validation_row(39),  # autre architecte du même bâtiment, sans validation
        validation_row(2661, place="Q220", buildings="Q828143 ; Q371921", source="temples"),
        validation_row(1172, confidence="sûr", proposal="03190"),  # proposition automatique non validée
        validation_row(1173, web="confirmé", web_insee="03190", web_commune="Moulins (Allier)"),
        validation_row(1174, web="confirmé", web_commune="Rome (Italie) [Wikidata Q220]",
                       web_edifice="temple [Wikidata Q430792]"),
        validation_row(1175, web="probable", web_insee="75056"),  # non importé : seulement « confirmé »
        validation_row(16, insee="75056"),
        validation_row(16, insee="93066"),  # contradiction
        validation_row(55, place="Rome"),  # identifiant Wikidata invalide
    ])
    common = ["à confirmer", "", "Q220", "Q576929 ; Q753791", "biographie", "note"]
    french = ["validé", "03190", "", "", "inventaire", "note"]
    write_tsv(folder / "nouvelles_entrees.tsv",
              ["table", "id", "champs", "statut", "insee", "wikidata_lieu", "wikidata_batiment_candidats",
               "source", "note"], [
                  ["buildings", "2811", "town=Rome | type=temple | placename=temple de Vesta"] + common,
                  ["place", "2811", "commune=Rome | type=temple | batiment=temple de Vesta"] + common,
                  ["BuiltBy", "2811", "batiment=2811 | architecte=665 (VAN CLEEMPUTTE Lucien-Tirté)"] + common,
                  ["PlaceArchitect", "2811", "lieu=2811 | architecte=665 (VAN CLEEMPUTTE Lucien-Tirté)"] + common,
                  ["buildings", "2812", "town=Moulins | type=école primaire | placename=école de filles"] + french,
                  ["place", "2812", "commune=Moulins | type=École primaire | batiment=école de filles"] + french,
                  ["BuiltBy", "2812", "batiment=2812 | architecte=18 (AURIGNAC Guillaume)"] + french,
              ])
    write_tsv(folder / "lieux_validation.tsv",
              ["id_lieu", "commune", "lieu", "personne", "proposition_confiance", "proposition_insee",
               "insee_valide", "wikidata_lieu_valide", "source_validation", "territoire_valide"], [
                  ["5", "Paris", "", "GODDE Étienne", "sûr", "75056", "75056", "", "lieu de naissance"],
                  ["5", "Paris", "", "LASSUS Jean-Baptiste", "sûr", "75056", "75056", "", ""],  # même lieu, autre personne
                  ["7", "Paris", "École des Beaux-Arts", "ABADIE Paul", "sûr", "75056", "", "Q90", "formation"],
                  ["6", "Chatou", "", "X", "sûr", "78146", "78146", "", ""],
                  ["6", "Chatou", "", "Y", "sûr", "78146", "93066", "", ""],  # contradiction : ignorée
                  ["39", "Saint-Denis", "", "Z", "", "", "75056", "", "contredit la validation du bâtiment", ""],
                  ["3", "Charente", "", "W", "", "", "", "", "le département, pas une commune", "DEP_03"],
                  ["14", "Alger", "École des Beaux-Arts", "V", "", "", "", "Q3561", "ville étrangère", "DZ"],
              ])
    write_tsv(folder / "liens_externes.tsv",
              ["id_batiment", "ressource", "identifiant", "url", "label", "statut", "note", "entite"], [
                  ["2659", "catzarts", "Env 14-01", "https://catzarts.beauxartsparis.fr/fr/notice/env-14-01",
                   "Temple de Vesta", "validé", "", ""],
                  ["2659", "catzarts", "Env 14-01", "https://catzarts.beauxartsparis.fr/fr/notice/env-14-01",
                   "Temple de Vesta", "validé", "", ""],  # doublon : une seule ligne doit être retenue
                  ["379", "merimee", "PA00079887", "https://pop.culture.gouv.fr/notice/merimee/PA00079887",
                   "École vétérinaire", "validé", "", "personne"],
              ])
    write_tsv(folder / "personnes.tsv",
              ["id", "nom_base", "nom_corrige", "est_architecte", "source", "note", "decision"], [
                  ["379", "Diet", "DIET Arthur-Stanislas", "oui", "Mérimée PA00079887", "", "oui"],
                  ["366", "Boyer (A.)", "BOYER Aimé", "oui", "", "", ""],  # non décidé : ignoré
              ])
    write_tsv(folder / "noms_batiments.tsv",
              ["id_batiment", "commune", "type", "architecte", "nom_propose", "confiance", "wikidata", "source",
               "note", "decision"], [
                  ["1172", "Moulins", "cathédrale", "", "cathédrale Notre-Dame", "vocable", "Q1189707",
                   "recherche web", "", "oui"],
                  ["1173", "Biarritz", "maison", "", "villa Eugénie", "nom propre", "", "recherche web", "", ""],  # non décidé
              ])
    write_tsv(folder / "liens_manquants.tsv",
              ["table", "id", "commune", "type", "batiment", "architecte_propose", "statut", "justification", "decision"], [
                  ["BuiltBy", "2304", "Maisons-Alfort", "école", "", "379 DIET Arthur-Stanislas", "", "", "oui"],
                  ["PlaceArchitect", "2304", "Maisons-Alfort", "école", "", "379 DIET Arthur-Stanislas", "", "", "oui"],
                  ["BuiltBy", "2799", "Lantic", "église", "", "506 MORVAN Jules", "", "", ""],  # non décidé
              ])
    return str(folder)


def localisation(db, entity_type, entity_id):
    return db.execute(select(Localisation).where(
        Localisation.entity_type == entity_type, Localisation.entity_id == entity_id)).scalar_one_or_none()


def links(db, entity_type, entity_id):
    return db.execute(select(ExternalLink).where(
        ExternalLink.entity_type == entity_type, ExternalLink.entity_id == entity_id)
        .order_by(ExternalLink.identifier)).scalars().all()


def test_validation_applies_to_building_and_place(db, validations_dir, insee_file):
    import_validations(db, validations_dir, insee_file)
    for kind in ("building", "place"):
        loc = localisation(db, kind, 39)
        assert loc.territory_code == "93066"
        assert loc.status == "validé"
        assert loc.source == "basilique Saint-Denis"
        assert [l.identifier for l in links(db, kind, 39)] == ["Q184407"]
    commune = db.get(Territory, "93066")
    assert (commune.kind, commune.label, commune.wikidata) == ("commune", "Saint-Denis", "Q160506")
    # the upper levels of the commune are inserted along with it
    assert commune.parent_code == "DEP_93"
    assert (db.get(Territory, "DEP_93").label, db.get(Territory, "DEP_93").parent_code) == ("Seine-Saint-Denis", "REG_11")
    assert db.get(Territory, "REG_11").parent_code == "FR"


def test_foreign_validation_with_several_buildings(db, validations_dir, insee_file):
    import_validations(db, validations_dir, insee_file)
    loc = localisation(db, "building", 2661)
    assert loc.territory_code is None
    assert loc.wikidata_place == "Q220"
    found = links(db, "building", 2661)
    assert [l.identifier for l in found] == ["Q371921", "Q828143"]
    assert found[0].url == "https://www.wikidata.org/wiki/Q371921"


def test_contradictions_and_invalid_values_are_reported(db, validations_dir, insee_file):
    report = import_validations(db, validations_dir, insee_file)
    assert localisation(db, "building", 16) is None
    assert localisation(db, "building", 55) is None
    assert any("bâtiment 16" in e and "contradictoires" in e for e in report.errors)
    assert any("bâtiment 55" in e and "Wikidata invalide" in e for e in report.errors)


def test_new_entries_are_created_with_relations(db, validations_dir, insee_file):
    report = import_validations(db, validations_dir, insee_file)
    assert (report.new_buildings, report.new_places, report.new_relations) == (2, 2, 3)
    building = db.get(Building, 2811)
    assert (building.town, building.type, building.placename) == ("Rome", "temple", "temple de Vesta")
    place = db.get(Place, 2811)
    assert (place.town, place.type, place.building_name) == ("Rome", "temple", "temple de Vesta")
    assert db.execute(select(builtBy_table).where(builtBy_table.c.batiment == 2811)).first().architecte == 665
    assert db.execute(select(placeArchitect_table).where(placeArchitect_table.c.lieu == 2811)).first().architecte == 665
    loc = localisation(db, "building", 2811)
    assert (loc.status, loc.wikidata_place) == ("à confirmer", "Q220")
    assert {(l.identifier, l.status) for l in links(db, "building", 2811)} == {("Q576929", "candidat"), ("Q753791", "candidat")}


def test_new_entry_can_carry_an_insee_code(db, validations_dir, insee_file):
    import_validations(db, validations_dir, insee_file)
    for kind in ("building", "place"):
        loc = localisation(db, kind, 2812)
        assert (loc.territory_code, loc.wikidata_place, loc.status) == ("03190", None, "validé")
    assert db.get(Building, 2812).town == "Moulins"


def test_external_links_file(db, validations_dir, insee_file):
    import_validations(db, validations_dir, insee_file)
    for kind in ("building", "place"):
        (link,) = links(db, kind, 2659)
        assert (link.resource, link.identifier, link.status) == ("catzarts", "Env 14-01", "validé")


def test_duplicate_links_are_inserted_once(db, validations_dir, insee_file):
    report = import_validations(db, validations_dir, insee_file)
    assert len(links(db, "building", 2659)) == 1
    assert report.links == db.scalar(select(func.count()).select_from(ExternalLink))


def test_import_can_be_replayed(db, validations_dir, insee_file):
    import_validations(db, validations_dir, insee_file)
    db.commit()
    counts = [db.scalar(select(func.count()).select_from(m)) for m in (Localisation, ExternalLink, Territory, Building)]
    report = import_validations(db, validations_dir, insee_file)
    db.commit()
    assert report.new_buildings == 0 and report.new_relations == 0
    assert [db.scalar(select(func.count()).select_from(m)) for m in (Localisation, ExternalLink, Territory, Building)] == counts


def test_proposals_only_on_request(db, validations_dir, insee_file):
    import_validations(db, validations_dir, insee_file)
    assert localisation(db, "building", 1172) is None
    import_validations(db, validations_dir, insee_file, with_proposals=True)
    loc = localisation(db, "building", 1172)
    assert (loc.territory_code, loc.status) == ("03190", "proposition automatique")


def test_web_results_only_on_request(db, validations_dir, insee_file):
    import_validations(db, validations_dir, insee_file)
    assert localisation(db, "building", 1173) is None

    report = import_validations(db, validations_dir, insee_file, with_web=True)
    loc = localisation(db, "building", 1173)
    assert (loc.territory_code, loc.status) == ("03190", "confirmé par recherche web")
    assert loc.source == "recherche web : https://example.org/notice"
    foreign = localisation(db, "place", 1174)
    assert (foreign.territory_code, foreign.wikidata_place) == (None, "Q220")
    assert [l.identifier for l in links(db, "building", 1174)] == ["Q430792"]
    assert localisation(db, "building", 1175) is None  # « probable » n'est pas importé
    assert not [e for e in report.errors if any(str(i) in e for i in (1173, 1174, 1175))]


def test_manual_validation_wins_over_web_result(db, tmp_path, validations_dir, insee_file):
    write_tsv(tmp_path / "validations" / "batiments_validation.tsv", VALIDATION_COLUMNS,
              [validation_row(39, insee="75056", source="dossier", web="confirmé", web_insee="93066")])
    import_validations(db, validations_dir, insee_file, with_web=True)
    loc = localisation(db, "building", 39)
    assert (loc.territory_code, loc.status) == ("75056", "validé")


def test_person_promoted_to_architect_and_linked(db, validations_dir, insee_file):
    report = import_validations(db, validations_dir, insee_file)
    person = db.get(Person, 379)
    assert (person.name, bool(person.isArchi)) == ("DIET Arthur-Stanislas", True)
    edit = db.get(PersonEdit, 379)
    assert (edit.added_as_architect, edit.previous_name, edit.previous_is_archi) == (True, "Diet", False)
    for table, column in ((builtBy_table, "batiment"), (placeArchitect_table, "lieu")):
        architects = [r.architecte for r in db.execute(select(table).where(table.c[column] == 2304))]
        assert 379 in architects
    assert (report.persons, report.links_added) == (1, 2)
    assert [(l.resource, l.identifier) for l in links(db, "person", 379)] == [("merimee", "PA00079887")]


def test_undecided_person_and_link_rows_are_ignored(db, validations_dir, insee_file):
    import_validations(db, validations_dir, insee_file)
    assert db.get(Person, 366).name == "Boyer (A.)"
    assert not db.execute(select(builtBy_table).where(builtBy_table.c.batiment == 2799)).first()


def test_promotion_does_not_shift_the_legacy_numbering(db, validations_dir, insee_file):
    import app.api.api_utils as api_utils

    api_utils._legacy_ids.clear()
    before = {pid: api_utils.get_legacy_id(db, pid) for pid in (241, 576, 581, 698)}
    import_validations(db, validations_dir, insee_file)
    db.commit()
    api_utils._legacy_ids.clear()
    assert {pid: api_utils.get_legacy_id(db, pid) for pid in before} == before
    assert api_utils.get_legacy_id(db, 379) is None  # promu après coup : hors numérotation d'origine
    api_utils._legacy_ids.clear()


def test_attribution_correction_replaces_the_architect(db, tmp_path, validations_dir, insee_file):
    write_tsv(tmp_path / "validations" / "corrections_attribution.tsv",
              ["table", "id", "commune", "type", "batiment", "architecte_actuel", "architecte_propose",
               "statut", "justification", "decision"],
              [["BuiltBy", "995", "Plagny", "maison", "", "235 DESLIGNIÈRES", "241 DOMINIQUE", "", "", "oui"]])
    report = import_validations(db, validations_dir, insee_file)
    architects = [r.architecte for r in db.execute(select(builtBy_table).where(builtBy_table.c.batiment == 995))]
    assert 241 in architects and 235 not in architects
    assert (report.links_added, report.links_removed) == (3, 1)


def test_unknown_insee_code_is_rejected(db, tmp_path, validations_dir, insee_file):
    write_tsv(tmp_path / "validations" / "batiments_validation.tsv", VALIDATION_COLUMNS,
              [validation_row(39, insee="99999")])
    report = import_validations(db, validations_dir, insee_file)
    assert localisation(db, "building", 39) is None
    assert any("99999" in e for e in report.errors)


def test_place_validation_localises_biographical_place(db, validations_dir, insee_file):
    """A biographical place (birth, training) gets its commune or its Wikidata id."""
    import_validations(db, validations_dir, insee_file=insee_file)

    born = localisation(db, "place", 5)
    assert (born.territory_code, born.status, born.source) == ("75056", "validé", "lieu de naissance")
    school = localisation(db, "place", 7)
    assert (school.territory_code, school.wikidata_place, school.source) == (None, "Q90", "formation")
    assert localisation(db, "building", 5) is None  # ce lieu n'est pas un bâtiment


def test_place_validation_conflicting_rows_are_ignored(db, validations_dir, insee_file):
    report = import_validations(db, validations_dir, insee_file=insee_file)

    assert localisation(db, "place", 6) is None
    assert any("lieu 6" in error for error in report.errors)


def test_building_validation_wins_over_place_validation(db, validations_dir, insee_file):
    """Un bâtiment porte la localisation de son lieu jumeau : le fichier des lieux ne la contredit pas."""
    import_validations(db, validations_dir, insee_file=insee_file)

    assert localisation(db, "place", 39).territory_code == "93066"
    assert localisation(db, "building", 39).territory_code == "93066"


def test_place_validation_at_department_or_country_level(db, validations_dir, insee_file):
    """When the notice only gives a department, a region or a country, we locate at that level."""
    import_validations(db, validations_dir, insee_file=insee_file)

    department = localisation(db, "place", 3)
    assert (department.territory_code, department.wikidata_place) == ("DEP_03", None)
    assert db.get(Territory, "DEP_03").kind == "departement"

    abroad = localisation(db, "place", 14)
    assert (abroad.territory_code, abroad.wikidata_place) == ("DZ", "Q3561")
    assert db.get(Territory, "DZ").kind == "pays"


def test_building_names_are_applied_when_decided(db, validations_dir, insee_file):
    """The building name fills the column left empty, in buildings and in place."""
    report = import_validations(db, validations_dir, insee_file=insee_file)

    assert (db.get(Building, 1172).placename, db.get(Place, 1172).building_name) \
        == ("cathédrale Notre-Dame", "cathédrale Notre-Dame")
    edit = db.get(BuildingEdit, 1172)
    assert (edit.previous_name, edit.name, edit.source) == (None, "cathédrale Notre-Dame", "recherche web")
    assert report.buildings_named == 1

    # the Wikidata item of the decided row becomes an external link
    assert "Q1189707" in [l.identifier for l in links(db, "building", 1172)]

    # undecided row: the original name is kept
    assert db.get(Building, 1173).placename == "villa de l'Impératrice"
    assert db.get(BuildingEdit, 1173) is None


def test_coordinates_of_territory_and_building(db, validations_dir, insee_file):
    """The commune carries its centre, the building its own point: the map can place both."""
    report = import_validations(db, validations_dir, insee_file=insee_file)

    assert db.get(Territory, "93066").long_lat == "(2.3550, 48.9362)"
    for kind in ("building", "place"):
        assert localisation(db, kind, 39).long_lat == "(2.3600, 48.9359)"
    assert report.coordinates == 2

    # sans point propre, la localisation n'en invente pas
    assert localisation(db, "building", 2661).long_lat is None
