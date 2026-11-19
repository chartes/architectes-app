"""
Imports the manual validations (data/validations/) into the database.

File and column names stay French: they are the data contract with the editors.

Files read:
- batiments_validation.tsv: one row per building × architect; columns insee_valide,
  wikidata_lieu_valide, wikidata_batiment_valide (several QIDs separated by ";"),
  source_validation
- lieux_validation.tsv: one row per place × person, for the biographical places (birth, training,
  career) that are not buildings; columns insee_valide, territoire_valide (when the notice only
  gives a department, a region or a country) and wikidata_lieu_valide
- nouvelles_entrees.tsv: entries to create in buildings, place, BuiltBy, PlaceArchitect, with
  their location (columns insee or wikidata_lieu)
- liens_externes.tsv: links to other resources (CatZArts, Mérimée…), for a building, a place or a
  person (column "entite")
- personnes.tsv: corrections on persons (name, architect status)
- liens_manquants.tsv: architect × building links to create
- corrections_attribution.tsv: architect × building links to replace
- noms_batiments.tsv: name (dedication or proper name) of the buildings whose "batiment" column is
  empty, with the Wikidata item of the building when known (column wikidata)

The last four are applied only for rows whose "decision" column says yes.

Three files are not read here, because they bear on the civil status of persons, which lives in
the text of the notices and not in a column: etat_civil_certain.tsv, etat_civil_validation.tsv and
carrieres_f19.tsv. The first two are applied by apply_civil_status.py, which writes the dates into
person.csv and routes the name corrections through personnes.tsv.

Unlike the derived tables, these modify the published tables (person, BuiltBy, PlaceArchitect):
the import is idempotent, but removing a row does not undo the change (db-recreate then reimport).

The recherche_web_* columns of batiments_validation.tsv carry the results of web research; they
are imported on demand only (with_web).

The territoire, localisation and external_link tables are rebuilt in full at each import, so the
import can be replayed after any change to the files or after db-recreate. Buildings also exist in
the place table under the same id: a building validation applies to the place of the same id.
"""

import csv
import os
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.models.constants import departments_INSEE_code
from app.models.models import (
    Building, BuildingEdit, ExternalLink, Localisation, Person, PersonEdit, Place, Territory, builtBy_table,
    placeArchitect_table,
)

VALIDATION_FILE = "batiments_validation.tsv"
PLACES_FILE = "lieux_validation.tsv"
TERRITORY_FILE = "insee_territoire.tsv"
NEW_ENTRIES_FILE = "nouvelles_entrees.tsv"
LINKS_FILE = "liens_externes.tsv"
PERSONS_FILE = "personnes.tsv"
MISSING_LINKS_FILE = "liens_manquants.tsv"
ATTRIBUTION_FILE = "corrections_attribution.tsv"
NAMES_FILE = "noms_batiments.tsv"

DECIDED = {"oui", "o", "valide", "validé", "valider", "yes"}
ENTITY_BY_LABEL = {"batiment": "building", "bâtiment": "building", "building": "building",
                   "lieu": "place", "place": "place", "personne": "person", "person": "person"}
LINK_TABLES = {"builtby": ("building", builtBy_table, "batiment"),
               "placearchitect": ("place", placeArchitect_table, "lieu")}

STATUS_VALIDATED = "validé"
STATUS_PROPOSAL = "proposition automatique"
STATUS_WEB = "confirmé par recherche web"

WEB_CONFIRMED = ("confirmé", "confirmé (validation manuelle)")
WIKIDATA_IN_LABEL_RE = re.compile(r"\[Wikidata (Q\d+)\]")

QID_RE = re.compile(r"^Q\d+$")
INSEE_RE = re.compile(r"^\d[\dAB]\d{3}$")
TERRITORY_RE = re.compile(r"^(DEP_[\dAB]{2,3}|REG_\d{2}|HIST_[a-z-]+|[A-Z]{2})$")
DEPARTMENT_LABELS = {code.replace("DEP_", ""): label for label, code in departments_INSEE_code.items() if label != "Default"}

# columns of the INSEE file (headerless)
INSEE_COLUMNS = ["insee_code", "REG_id", "DEP_id", "AR_id", "CT_id", "NCCENR", "ARTMIN", "longlat", "geoname_id",
                 "wikidata_item_id", "wikipedia_url", "databnf_ark", "viaf_id", "siaf_id", "osm_id", "inha_uuid"]


def decided(value: Optional[str]) -> bool:
    """Does the "decision" column say yes?"""
    return (value or "").strip().lower() in DECIDED


def person_id_of(value: Optional[str]) -> Optional[int]:
    """"241 DOMINIQUE Jean, Michel" -> 241"""
    m = re.match(r"\s*(\d+)", value or "")
    return int(m.group(1)) if m else None


@dataclass
class ImportReport:
    new_buildings: int = 0
    new_places: int = 0
    new_relations: int = 0
    localisations: Dict[str, int] = field(default_factory=lambda: defaultdict(int))
    links: int = 0
    territories: Dict[str, int] = field(default_factory=lambda: defaultdict(int))
    coordinates: int = 0
    persons: int = 0
    links_added: int = 0
    buildings_named: int = 0
    links_removed: int = 0
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    # keys of the links already set: one entity × resource pair must not be inserted twice
    seen_links: Set[Tuple[str, int, str, str]] = field(default_factory=set)


def read_tsv(path: str) -> List[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def split_values(value: Optional[str]) -> List[str]:
    return [v.strip() for v in (value or "").split(";") if v.strip()]


def load_insee(path: Optional[str]) -> Dict[str, dict]:
    if not path or not os.path.exists(path):
        return {}
    communes = {}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.reader(f, delimiter="\t"):
            r = dict(zip(INSEE_COLUMNS, row))
            dep = r["DEP_id"].replace("DEP_", "")
            communes[r["insee_code"]] = {
                "label": f"{r['NCCENR']} {r['ARTMIN']}".strip() if r["ARTMIN"] else r["NCCENR"],
                "departement_code": dep,
                "departement_label": DEPARTMENT_LABELS.get(dep),
                "wikidata": r["wikidata_item_id"] or None,
                "long_lat": r["longlat"] or None,
            }
    return communes


def load_territories(path: Optional[str]) -> Dict[str, dict]:
    """Departments, regions or provinces and countries: insee_territoire.tsv."""
    if not path or not os.path.exists(path):
        return {}
    territories = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            territories[row["code"]] = {"kind": row["kind"], "label": row["label"],
                                        "parent": row["parent_code"] or None, "wikidata": row["wikidata"] or None,
                                        "long_lat": (row.get("long_lat") or None),
                                        "alias": row.get("alias") or ""}
    return territories


def territory_file(insee_file: Optional[str]) -> Optional[str]:
    return os.path.join(os.path.dirname(insee_file), TERRITORY_FILE) if insee_file else None


def read_validations(path: str, report: ImportReport) -> Dict[int, dict]:
    """One validation per building; contradictory rows for a building are ignored."""
    by_building = defaultdict(set)
    for n, row in enumerate(read_tsv(path), start=2):
        values = (row.get("insee_valide", "").strip(), row.get("wikidata_lieu_valide", "").strip(),
                  row.get("wikidata_batiment_valide", "").strip())
        if not any(values):
            continue
        try:
            building_id = int(row["id_batiment"])
        except (KeyError, ValueError):
            report.errors.append(f"{os.path.basename(path)}, ligne {n} : identifiant de bâtiment invalide")
            continue
        by_building[building_id].add(values + (row.get("source_validation", "").strip(),
                                               (row.get("long_lat") or "").strip()))

    validations = {}
    for building_id, values in by_building.items():
        if len({v[:3] for v in values}) > 1:
            report.errors.append(f"bâtiment {building_id} : validations contradictoires {sorted(v[:3] for v in values)}")
            continue
        insee, wikidata_place, wikidata_buildings, source, long_lat = sorted(values, key=lambda v: -len(v[3]))[0]
        problems = []
        if insee and not INSEE_RE.match(insee):
            problems.append(f"code INSEE invalide « {insee} »")
        for qid in ([wikidata_place] if wikidata_place else []) + split_values(wikidata_buildings):
            if not QID_RE.match(qid):
                problems.append(f"identifiant Wikidata invalide « {qid} »")
        if problems:
            report.errors.append(f"bâtiment {building_id} : " + ", ".join(problems))
            continue
        validations[building_id] = {"insee": insee or None, "wikidata_place": wikidata_place or None,
                                   "long_lat": long_lat or None,
                                    "wikidata_buildings": split_values(wikidata_buildings),
                                    "source": source or "validation manuelle"}
    return validations


def read_place_validations(path: str, report: ImportReport) -> Dict[int, dict]:
    """One validation per biographical place; contradictory rows for a place are ignored."""
    by_place = defaultdict(set)
    for n, row in enumerate(read_tsv(path), start=2):
        # territoire_valide porte le niveau atteint quand la commune est inconnue : DEP_18, REG_24, DZ, HIST_berry
        values = ((row.get("insee_valide") or "").strip() or (row.get("territoire_valide") or "").strip(),
                  (row.get("wikidata_lieu_valide") or "").strip())
        if not any(values):
            continue
        try:
            place_id = int(row["id_lieu"])
        except (KeyError, ValueError):
            report.errors.append(f"{os.path.basename(path)}, ligne {n} : identifiant de lieu invalide")
            continue
        by_place[place_id].add(values + ((row.get("source_validation") or "").strip(),
                                         (row.get("long_lat") or "").strip()))

    validations = {}
    for place_id, values in by_place.items():
        if len({v[:2] for v in values}) > 1:
            report.errors.append(f"lieu {place_id} : validations contradictoires {sorted(v[:2] for v in values)}")
            continue
        code, wikidata_place, source, long_lat = sorted(values, key=lambda v: -len(v[2]))[0]
        problems = []
        if code and not (INSEE_RE.match(code) or TERRITORY_RE.match(code)):
            problems.append(f"invalid geographic code '{code}'")
        if wikidata_place and not QID_RE.match(wikidata_place):
            problems.append(f"identifiant Wikidata invalide « {wikidata_place} »")
        if problems:
            report.errors.append(f"lieu {place_id} : " + ", ".join(problems))
            continue
        validations[place_id] = {"insee": code or None, "wikidata_place": wikidata_place or None,
                                 "long_lat": long_lat or None, "source": source or "validation manuelle"}
    return validations


def read_proposals(path: str) -> Dict[int, dict]:
    """Automatic matches rated "sûr" (used only with with_proposals)."""
    proposals = {}
    for row in read_tsv(path):
        if row.get("proposition_confiance") == "sûr" and row.get("proposition_insee"):
            proposals.setdefault(int(row["id_batiment"]), {
                "insee": row["proposition_insee"],
                "source": f"proposition automatique : {row.get('proposition_motif', '')}".strip(),
            })
    return proposals


def read_web_results(path: str, report: ImportReport) -> Dict[int, dict]:
    """Web research results rated "confirmé" (used only with with_web)."""
    results = {}
    for n, row in enumerate(read_tsv(path), start=2):
        if row.get("recherche_web_statut", "").strip() not in WEB_CONFIRMED:
            continue
        building_id = int(row["id_batiment"])
        if building_id in results:
            continue
        insee = row.get("recherche_web_insee", "").strip()
        place_qid = WIKIDATA_IN_LABEL_RE.search(row.get("recherche_web_commune", ""))
        building_qid = WIKIDATA_IN_LABEL_RE.search(row.get("recherche_web_edifice", ""))
        if insee and not INSEE_RE.match(insee):
            report.errors.append(f"{os.path.basename(path)}, ligne {n} : code INSEE invalide « {insee} »")
            continue
        if not insee and not place_qid:
            continue  # confirmation sans localisation exploitable
        sources = row.get("recherche_web_sources", "").strip()
        results[building_id] = {
            "insee": insee or None,
            "wikidata_place": place_qid.group(1) if place_qid else None,
            "wikidata_buildings": [building_qid.group(1)] if building_qid else [],
            "source": f"recherche web : {sources}" if sources else "recherche web",
        }
    return results


def apply_person_edits(session: Session, path: str, report: ImportReport):
    """Corrections on persons: name, architect status (decided rows only)."""
    for row in read_tsv(path):
        if not decided(row.get("decision")):
            continue
        try:
            person_id = int(row["id"])
        except (KeyError, ValueError):
            report.errors.append(f"{PERSONS_FILE} : identifiant de personne invalide « {row.get('id')} »")
            continue
        person = session.get(Person, person_id)
        if person is None:
            report.errors.append(f"{PERSONS_FILE} : personne {person_id} introuvable")
            continue
        edit = session.get(PersonEdit, person_id)
        if edit is None:
            edit = PersonEdit(person_id=person_id, added_as_architect=False,
                              previous_name=person.name, previous_is_archi=bool(person.isArchi))
            session.add(edit)
        edit.source, edit.note = row.get("source") or None, row.get("note") or None
        new_name = (row.get("nom_corrige") or "").strip()
        if new_name and person.name != new_name:
            person.name = new_name
        if decided(row.get("est_architecte")) and not person.isArchi:
            person.isArchi = True
            edit.added_as_architect = True
        report.persons += 1


def apply_building_names(session: Session, path: str, report: ImportReport):
    """Name of the buildings whose "batiment" column is empty (decided rows only)."""
    for row in read_tsv(path):
        if not decided(row.get("decision")):
            continue
        try:
            building_id = int(row["id_batiment"])
        except (KeyError, ValueError):
            report.errors.append(f"{NAMES_FILE} : identifiant de bâtiment invalide « {row.get('id_batiment')} »")
            continue
        name = (row.get("nom_propose") or "").strip()
        building, place = session.get(Building, building_id), session.get(Place, building_id)
        if not name or (building is None and place is None):
            report.errors.append(f"{NAMES_FILE} : bâtiment {building_id} introuvable ou nom vide")
            continue
        edit = session.get(BuildingEdit, building_id)
        if edit is None:
            previous = (building.placename if building else None) or (place.building_name if place else None)
            edit = BuildingEdit(building_id=building_id, previous_name=previous)
            session.add(edit)
        edit.name, edit.source, edit.note = name, row.get("source") or None, row.get("note") or None
        if building is not None:
            building.placename = name
        if place is not None:
            place.building_name = name
        qid = (row.get("wikidata") or "").strip()
        if qid and QID_RE.match(qid):  # the Wikidata item of the building, when the row carries it
            for kind, entity in (("building", building), ("place", place)):
                if entity is not None:
                    add_link(session, report, kind, building_id, "wikidata", qid, STATUS_VALIDATED,
                             label=name, note=row.get("source") or None)
        report.buildings_named += 1


def set_link(session: Session, report: ImportReport, table_label: str, building_id: int, architect_id: int,
             remove: bool = False):
    """Creates or removes an architect × building link in BuiltBy or PlaceArchitect."""
    key = table_label.strip().lower()
    if key not in LINK_TABLES:
        report.errors.append(f"table inconnue « {table_label} » (attendu BuiltBy ou PlaceArchitect)")
        return
    _, table, column = LINK_TABLES[key]
    where = (table.c[column] == building_id) & (table.c.architecte == architect_id)
    exists = session.execute(select(table).where(where)).first() is not None
    if remove:
        if exists:
            session.execute(delete(table).where(where))
            report.links_removed += 1
    elif not exists:
        session.execute(insert(table).values({column: building_id, "architecte": architect_id}))
        report.links_added += 1


def apply_missing_links(session: Session, path: str, report: ImportReport):
    """liens_manquants.tsv: links to create (decided rows only)."""
    for row in read_tsv(path):
        if not decided(row.get("decision")):
            continue
        architect_id = person_id_of(row.get("architecte_propose"))
        if architect_id is None:
            report.errors.append(f"{MISSING_LINKS_FILE} : architecte illisible « {row.get('architecte_propose')} »")
            continue
        set_link(session, report, row.get("table", ""), int(row["id"]), architect_id)


def apply_attribution_corrections(session: Session, path: str, report: ImportReport):
    """corrections_attribution.tsv: one architect replaced by another (decided rows only)."""
    for row in read_tsv(path):
        if not decided(row.get("decision")):
            continue
        old_id, new_id = person_id_of(row.get("architecte_actuel")), person_id_of(row.get("architecte_propose"))
        building_id = int(row["id"])
        if new_id is None:
            report.errors.append(f"{ATTRIBUTION_FILE}: unreadable proposed architect for building {building_id}")
            continue
        set_link(session, report, row.get("table", ""), building_id, new_id)
        if old_id is not None and old_id != new_id:
            set_link(session, report, row.get("table", ""), building_id, old_id, remove=True)


def parse_fields(value: str) -> Dict[str, str]:
    """'town=Rome | type=temple | placename=temple de Vesta' -> dict"""
    fields = {}
    for part in value.split("|"):
        if "=" in part:
            key, _, val = part.partition("=")
            fields[key.strip()] = val.strip()
    return fields


def apply_new_entries(session: Session, path: str, report: ImportReport) -> Dict[int, dict]:
    """Creates the missing entries; returns the metadata (status, place, candidates) per id."""
    entries = {}
    for row in read_tsv(path):
        table, entity_id = row["table"].strip(), int(row["id"])
        values = parse_fields(row["champs"])
        entries.setdefault(entity_id, {"status": row.get("statut") or "à confirmer",
                                       "insee": (row.get("insee") or "").strip() or None,
                                       "wikidata_place": row.get("wikidata_lieu") or None,
                                       "candidates": split_values(row.get("wikidata_batiment_candidats")),
                                       "source": row.get("source") or None})
        if table == "buildings":
            if session.get(Building, entity_id) is None:
                session.add(Building(id=entity_id, town=values["town"], type=values.get("type"),
                                     placename=values.get("placename")))
                report.new_buildings += 1
        elif table == "place":
            if session.get(Place, entity_id) is None:
                session.add(Place(id=entity_id, town=values["commune"], type=values.get("type"),
                                  building_name=values.get("batiment")))
                report.new_places += 1
        elif table in ("BuiltBy", "PlaceArchitect"):
            relation = builtBy_table if table == "BuiltBy" else placeArchitect_table
            left = "batiment" if table == "BuiltBy" else "lieu"
            architect_id = int(re.match(r"\d+", values["architecte"]).group())
            if session.get(Person, architect_id) is None:
                report.errors.append(f"{table} {entity_id} : architecte {architect_id} inconnu")
                continue
            session.flush()
            exists = session.execute(select(relation).where(
                relation.c[left] == int(values[left]), relation.c.architecte == architect_id)).first()
            if not exists:
                session.execute(insert(relation).values({left: int(values[left]), "architecte": architect_id}))
                report.new_relations += 1
        else:
            report.errors.append(f"{os.path.basename(path)} : table inconnue « {table} »")
    session.flush()
    return entries


def kind_of(code: str) -> str:
    """Level inferred from the shape of the code, when the reference set does not describe it."""
    if code.startswith("DEP_"):
        return "departement"
    if code.startswith("REG_") or code.startswith("HIST_"):
        return "region"
    if len(code) == 2:
        return "pays"
    return "commune"


class Referential:
    """Communes (insee_commune.tsv) and upper levels (insee_territoire.tsv) together."""

    def __init__(self, communes: Dict[str, dict], territories: Dict[str, dict]):
        self.communes = communes
        self.territories = territories

    def knows(self, code: str) -> bool:
        if not self.communes and not self.territories:
            return True  # with no reference set, nothing is checked
        return code in self.communes or code in self.territories

    def describe(self, code: str) -> dict:
        """A row of the territoire table, at any level."""
        if code in self.communes:
            c = self.communes[code]
            return {"kind": "commune", "label": c.get("label", code),
                    "parent": f"DEP_{c['departement_code']}" if c.get("departement_code") else None,
                    "wikidata": c.get("wikidata"), "long_lat": c.get("long_lat")}
        t = self.territories.get(code, {})
        return {"kind": t.get("kind") or kind_of(code), "label": t.get("label", code),
                "parent": t.get("parent"), "wikidata": t.get("wikidata"), "long_lat": t.get("long_lat")}

    def lineage(self, code: str):
        """The territory and all its parents, from commune to country."""
        seen = []
        while code and code not in seen:
            seen.append(code)
            code = self.describe(code).get("parent")
        return seen


def add_localisation(session: Session, report: ImportReport, entity_type: str, entity_id: int, code: Optional[str],
                     wikidata_place: Optional[str], status: str, source: Optional[str], referential: "Referential",
                     used: set, long_lat: Optional[str] = None):
    """code: commune (INSEE code), department (DEP_xx), region (REG_xx) or country (ISO alpha-2)."""
    if code:
        if not referential.knows(code):
            report.errors.append(f"{entity_type} {entity_id}: geographic code {code} missing from the reference set")
            return
        used.add(code)
    session.add(Localisation(entity_type=entity_type, entity_id=entity_id, territory_code=code,
                             wikidata_place=wikidata_place, long_lat=long_lat, status=status, source=source))
    if long_lat:
        report.coordinates += 1
    report.localisations[status] += 1


def add_link(session: Session, report: ImportReport, entity_type: str, entity_id: int, resource: str, identifier: str,
             status: str, url: Optional[str] = None, label: Optional[str] = None, note: Optional[str] = None):
    if resource == "wikidata" and not url:
        url = f"https://www.wikidata.org/wiki/{identifier}"
    key = (entity_type, entity_id, resource, identifier)
    if key in report.seen_links:
        return
    report.seen_links.add(key)
    session.add(ExternalLink(entity_type=entity_type, entity_id=entity_id, resource=resource, identifier=identifier,
                             url=url, label=label, status=status, note=note))
    report.links += 1


def import_validations(session: Session, validations_dir: str, insee_file: Optional[str] = None,
                       with_proposals: bool = False, with_web: bool = False) -> ImportReport:
    """Applies the validation files to the database; the caller commits the transaction."""
    report = ImportReport()
    bind = session.get_bind()
    for model in (Territory, Localisation, ExternalLink, PersonEdit, BuildingEdit):
        model.__table__.create(bind=bind, checkfirst=True)

    communes = load_insee(insee_file)
    if not communes:
        report.warnings.append("INSEE reference set not found: communes are neither checked nor described")
    territories = load_territories(territory_file(insee_file))
    if not territories:
        report.warnings.append(f"{TERRITORY_FILE} not found: departments, regions and countries are not described")
    referential = Referential(communes, territories)

    # derived tables: rebuilt in full
    session.execute(delete(ExternalLink))
    session.execute(delete(Localisation))
    session.execute(delete(Territory))

    for name, apply in ((PERSONS_FILE, apply_person_edits), (MISSING_LINKS_FILE, apply_missing_links),
                        (ATTRIBUTION_FILE, apply_attribution_corrections), (NAMES_FILE, apply_building_names)):
        path = os.path.join(validations_dir, name)
        if os.path.exists(path):
            apply(session, path, report)
    session.flush()

    new_entries = {}
    new_entries_path = os.path.join(validations_dir, NEW_ENTRIES_FILE)
    if os.path.exists(new_entries_path):
        new_entries = apply_new_entries(session, new_entries_path, report)

    places_path = os.path.join(validations_dir, PLACES_FILE)
    place_validations = read_place_validations(places_path, report) if os.path.exists(places_path) else {}

    validation_path = os.path.join(validations_dir, VALIDATION_FILE)
    validations = read_validations(validation_path, report) if os.path.exists(validation_path) else {}
    proposals = read_proposals(validation_path) if with_proposals and os.path.exists(validation_path) else {}
    web_results = read_web_results(validation_path, report) if with_web and os.path.exists(validation_path) else {}

    building_ids = set(session.execute(select(Building.id)).scalars())
    place_ids = set(session.execute(select(Place.id)).scalars())
    used_territories = set()

    def targets(entity_id):
        return [(kind, entity_id) for kind, ids in (("building", building_ids), ("place", place_ids)) if entity_id in ids]

    for building_id, v in validations.items():
        if not targets(building_id):
            report.errors.append(f"bâtiment {building_id} : absent des tables buildings et place")
            continue
        for kind, entity_id in targets(building_id):
            add_localisation(session, report, kind, entity_id, v["insee"], v["wikidata_place"], STATUS_VALIDATED,
                             v["source"], referential, used_territories, long_lat=v.get("long_lat"))
            for qid in v["wikidata_buildings"]:
                add_link(session, report, kind, entity_id, "wikidata", qid, STATUS_VALIDATED, note=v["source"])

    for entity_id, entry in new_entries.items():
        if entity_id in validations:
            continue  # la validation manuelle l'emporte
        for kind, target_id in targets(entity_id):
            add_localisation(session, report, kind, target_id, entry.get("insee"), entry["wikidata_place"],
                             entry["status"], entry["source"], referential, used_territories)
            for qid in entry["candidates"]:
                add_link(session, report, kind, target_id, "wikidata", qid, "candidat", note=entry["source"])

    for building_id, w in web_results.items():
        if building_id in validations or building_id in new_entries:
            continue
        for kind, entity_id in targets(building_id):
            add_localisation(session, report, kind, entity_id, w["insee"], w["wikidata_place"], STATUS_WEB,
                             w["source"], referential, used_territories)
            for qid in w["wikidata_buildings"]:
                add_link(session, report, kind, entity_id, "wikidata", qid, STATUS_WEB, note=w["source"])

    for building_id, p in proposals.items():
        if building_id in validations or building_id in new_entries or building_id in web_results:
            continue
        for kind, entity_id in targets(building_id):
            add_localisation(session, report, kind, entity_id, p["insee"], None, STATUS_PROPOSAL, p["source"],
                             referential, used_territories)

    for place_id, v in place_validations.items():
        if place_id in validations or place_id in new_entries:
            continue  # a building already carries the location of the place with the same id
        if place_id not in place_ids:
            report.errors.append(f"lieu {place_id} : absent de la table place")
            continue
        add_localisation(session, report, "place", place_id, v["insee"], v["wikidata_place"], STATUS_VALIDATED,
                         v["source"], referential, used_territories, long_lat=v.get("long_lat"))

    links_path = os.path.join(validations_dir, LINKS_FILE)
    if os.path.exists(links_path):
        for row in read_tsv(links_path):
            building_id = int(row["id_batiment"])
            label = (row.get("entite") or "batiment").strip().lower()
            entity = ENTITY_BY_LABEL.get(label)
            if entity is None:
                report.errors.append(f"{LINKS_FILE}: unknown entity '{row.get('entite')}'")
                continue
            if entity == "person":
                if session.get(Person, building_id) is None:
                    report.errors.append(f"{LINKS_FILE} : personne {building_id} introuvable")
                    continue
                kinds = [("person", building_id)]
            else:
                # "batiment" (default) covers building and place of the same id; "lieu" the place alone
                kinds = [t for t in targets(building_id) if entity == "building" or t[0] == "place"]
                if not kinds:
                    report.errors.append(f"{LINKS_FILE} : bâtiment {building_id} absent des tables buildings et place")
                    continue
            for kind, entity_id in kinds:
                add_link(session, report, kind, entity_id, row["ressource"].strip(), row["identifiant"].strip(),
                         row.get("statut") or STATUS_VALIDATED, url=row.get("url") or None,
                         label=row.get("libelle") or None, note=row.get("note") or None)

    # insert the territories in use and all their parents, so the hierarchy stays walkable
    for code in sorted({c for used in used_territories for c in referential.lineage(used)}):
        info = referential.describe(code)
        session.add(Territory(code=code, kind=info["kind"], label=info["label"],
                              parent_code=info["parent"], wikidata=info["wikidata"],
                              long_lat=info.get("long_lat")))
        report.territories[info["kind"]] += 1

    session.flush()
    return report
