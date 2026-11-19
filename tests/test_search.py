"""Tests of the full-text search.

Two families, depending on whether Elasticsearch is reachable: with search disabled (the setting
of test.env) the API must keep working and answer 503 on /search with a readable reason; with
search enabled the index is checked on a throwaway copy, "architectes_test", and the tests are
skipped when no instance answers, so the suite stays runnable without Elasticsearch.
"""

import os

import pytest

from app.search import client as search_client
from app.search.indexer import plain_text

URL_TEST = os.environ.get("ELASTICSEARCH_TEST_URL", "http://localhost:9200")
INDEX_TEST = "architectes_test"


def _regler(url, index=INDEX_TEST):
    """Points the search module at the test URL and index, cache included."""
    if url is None:
        os.environ.pop("ELASTICSEARCH_URL", None)
        os.environ["ELASTICSEARCH_URL"] = ""
    else:
        os.environ["ELASTICSEARCH_URL"] = url
    os.environ["ELASTICSEARCH_INDEX"] = index
    search_client.reset_settings()


# =====================================================================
# Search disabled
# =====================================================================

@pytest.fixture
def recherche_desactivee():
    _regler(None)
    yield
    _regler(None)


def test_status_dit_que_la_recherche_est_desactivee(api, recherche_desactivee):
    response = api("/search/status")
    assert response.status_code == 200
    data = response.json()
    assert data["configured"] is False
    assert data["enabled"] is False
    assert data["index"] == INDEX_TEST


def test_search_repond_503_sans_instance(api, recherche_desactivee):
    response = api("/search", q="cathédrale")
    assert response.status_code == 503
    assert "ELASTICSEARCH_URL" in response.json()["detail"]


def test_les_index_fonctionnent_sans_recherche(api, recherche_desactivee):
    """La search est le seul service tiers : son absence ne doit rien casser d'autre."""
    assert api("/architects", letter="L").status_code == 200
    assert api("/infos").status_code == 200


# =====================================================================
# Texte des notices
# =====================================================================

def test_plain_text_retire_les_balises_et_rend_les_entites():
    html = '<p>L&#39;église de <a href="/architects/5">Saint-Just</a> &amp; ses annexes</p>'
    assert plain_text(html) == "L'église de Saint-Just & ses annexes"


def test_plain_text_tolere_le_vide():
    assert plain_text(None) == ""
    assert plain_text("") == ""


# =====================================================================
# Recherche active
# =====================================================================

@pytest.fixture(scope="module")
def index_test():
    """Builds "architectes_test" from the local database and drops it at the end."""
    _regler(URL_TEST)
    if not search_client.ping():
        _regler(None)
        pytest.skip(f"Aucun Elasticsearch joignable sur {URL_TEST}")

    from app.api.database import SessionLocal
    from app.search.indexer import index_documents

    es = search_client.get_client(timeout=60)
    search_client.create_index(rebuild=True)
    with SessionLocal() as session:
        comptes = index_documents(session, es, INDEX_TEST)

    yield comptes

    search_client.delete_index()
    _regler(None)


@pytest.fixture
def search(api, index_test):
    """GET /search, already pointed at the test index."""
    _regler(URL_TEST)

    def get(**params):
        response = api("/search", **params)
        assert response.status_code == 200, response.text
        return response.json()

    return get


def test_index_couvre_les_quatre_types(index_test):
    assert index_test["architect"] == 513
    assert index_test["building"] == 2327
    assert index_test["place"] == 2750
    assert index_test["person"] > 0
    assert "erreurs" not in index_test


def test_status_dit_que_la_recherche_est_prete(api, index_test):
    _regler(URL_TEST)
    data = api("/search/status").json()
    assert data["enabled"] is True
    assert data["index_exists"] is True
    assert data["index"] == INDEX_TEST


def test_forme_de_page_identique_aux_index(search):
    data = search(q="cathédrale", size=5)
    assert set(data) >= {"items", "total", "page", "size", "pages", "facets"}
    assert data["page"] == 1
    assert data["size"] == 5
    assert len(data["items"]) <= 5
    assert data["pages"] == -(-data["total"] // 5)


def test_recherche_insensible_aux_accents(search):
    filtered = search(q="cathédrale", size=1)["total"]
    unfiltered = search(q="cathedrale", size=1)["total"]
    assert filtered == unfiltered > 0


def test_un_nom_amorce_trouve_la_notice(search):
    """« Lass » doit ramener Lassus : c'est le comportement de l'index des names."""
    names = [hit["name"] for hit in search(q="Lass", type=["architect"], size=10)["items"]]
    assert any(nom.startswith("LASSUS") for nom in names)


def test_notice_trouvee_par_son_texte_et_surlignee(search):
    """A phrase from the body of a notice must single it out and come back highlighted."""
    data = search(q='"entrer chez Labrouste"', type=["architect"], size=5)
    assert data["total"] == 1
    lassus = data["items"][0]
    assert lassus["name"].startswith("LASSUS")
    assert lassus["legacy_id"] is not None
    assert "<mark>entrer chez Labrouste</mark>" in lassus["highlight"]


def test_classement_met_le_nom_devant_le_texte(search):
    """Cherchant « Labrouste », la notice de Labrouste passe devant celles qui le citent."""
    items = search(q="Labrouste", type=["architect"], size=5)["items"]
    assert items[0]["name"].startswith("LABROUSTE")
    assert items[0]["score"] > items[-1]["score"]


def test_expression_exacte(search):
    """Inside quotes, the words must be adjacent."""
    expression = search(q='"architecte diocésain"', size=1)["total"]
    separes = search(q="architecte diocésain", size=1)["total"]
    assert 0 < expression <= separes


def test_radical_francais(search):
    """The .stem subfield finds "église" from "églises"."""
    assert search(q="églises", type=["architect"], size=1)["total"] > 0


def test_filtre_par_type(search):
    data = search(q="école", type=["building"], size=20)
    assert data["total"] > 0
    assert {hit["entity_type"] for hit in data["items"]} == {"building"}


def test_type_inconnu_refuse(api, index_test):
    _regler(URL_TEST)
    assert api("/search", q="école", type=["monument"]).status_code == 422


def test_facettes_denombrent_les_resultats(search):
    facettes = search(q="école", size=1)["facets"]
    assert {"entity_type", "town", "building_type"} <= set(facettes)
    total_par_type = sum(f["total"] for f in facettes["entity_type"])
    assert total_par_type == search(q="école", size=1)["total"]


def test_filtre_par_commune_issu_des_facettes(search):
    facettes = search(q="cathédrale", size=1)["facets"]["town"]
    assert facettes, "la facette des communes doit être alimentée"
    commune = facettes[0]["value"]
    data = search(q="cathédrale", town=commune, size=20)
    assert 0 < data["total"] <= facettes[0]["total"]


def test_filtre_par_architecte(search):
    """architect_id keeps the buildings and places attached to that architect."""
    lassus = next(
        hit for hit in search(q="Lassus", type=["architect"], size=5)["items"]
        if hit["name"].startswith("LASSUS")
    )
    data = search(q="église", architect_id=lassus["id"], type=["building"], size=50)
    assert data["total"] > 0


def test_pagination(search):
    page1 = search(q="église", size=5, page=1)
    page2 = search(q="église", size=5, page=2)
    assert page1["total"] == page2["total"]
    ids1 = {(h["entity_type"], h["id"]) for h in page1["items"]}
    ids2 = {(h["entity_type"], h["id"]) for h in page2["items"]}
    assert not ids1 & ids2


def test_saisie_mal_formee_ne_casse_pas(search):
    """A stray parenthesis or quote is treated as text, not as an error."""
    for saisie in ['cathédrale)', '"cathédrale', 'cathédrale AND', '+++']:
        assert search(q=saisie, size=1)["total"] >= 0


def test_terme_trop_court_refuse(api, index_test):
    _regler(URL_TEST)
    assert api("/search", q="a").status_code == 422


# =====================================================================
# Two facet scopes: filters and pivots
# =====================================================================

def test_la_facette_des_types_ignore_la_restriction_de_type(search):
    """Les rebonds doivent rester visibles quand on ne demande que les architectes.

    « antoine » reproduit le résultat de l'édition d'origine — 23 notices d'architectes — et la
    facette dit que 3 bâtiments, 3 lieux et 4 personnes citées répondraient aussi.
    """
    data = search(q="antoine", type=["architect"], size=50)
    assert data["total"] == 23
    assert {hit["entity_type"] for hit in data["items"]} == {"architect"}

    par_type = {f["value"]: f["total"] for f in data["facets"]["entity_type"]}
    assert par_type["architect"] == 23
    assert set(par_type) == {"architect", "person", "building", "place"}
    assert sum(par_type.values()) > data["total"]


def test_les_facettes_de_filtrage_suivent_les_notices_retenues(search):
    """town and building type only count the notices that items paginates."""
    data = search(q="antoine", type=["architect"], size=50)
    for facette in ("town", "building_type"):
        values = data["facets"][facette]
        assert values
        assert max(f["total"] for f in values) <= data["total"]


def test_un_prenom_ne_remonte_plus_les_batiments_de_ses_homonymes(search):
    """The names of linked architects are no longer queried: only proper mentions count.

    Of the 172 buildings once returned for "antoine", 169 owed their presence to the name of
    their architect alone.
    """
    batiments = search(q="antoine", type=["building"], size=50)
    assert batiments["total"] == 3
    for hit in batiments["items"]:
        texte = " ".join(filter(None, [hit["name"], *(hit["building_type"] or [])])).lower()
        assert "antoine" in texte


def test_une_recherche_thematique_est_inchangee(search):
    """Dropping the linked architects' names must cost nothing to place or type searches."""
    assert search(q="cathédrale", size=1)["total"] == 344
    assert search(q="Bourges", size=1)["total"] == 28


# =====================================================================
# Tri du tableau
# =====================================================================

def test_tri_alphabetique_insensible_aux_accents(search):
    names = [h["name"] for h in search(q="e*", type=["architect"], sort="name", order="asc", size=50)["items"]]
    assert names, "la requête doit ramener des architectes"
    from unidecode import unidecode
    assert names == sorted(names, key=lambda n: unidecode(n).lower())


def test_tri_descendant(search):
    croissant = [h["name"] for h in search(q="antoine", type=["architect"], sort="name", order="asc", size=50)["items"]]
    decroissant = [h["name"] for h in search(q="antoine", type=["architect"], sort="name", order="desc", size=50)["items"]]
    assert croissant == list(reversed(decroissant))


def test_tri_par_pertinence_par_defaut(search):
    items = search(q="Labrouste", type=["architect"], size=5)["items"]
    scores = [h["score"] for h in items]
    assert scores == sorted(scores, reverse=True)
    assert items[0]["name"].startswith("LABROUSTE")


def test_tri_inconnu_refuse(api, index_test):
    _regler(URL_TEST)
    assert api("/search", q="antoine", sort="couleur").status_code == 422
    assert api("/search", q="antoine", order="haut").status_code == 422


def test_la_troncature_des_facettes_est_signalee(search):
    """A capped facet list must not present itself as exhaustive.

    The API returns thirty at most; facets_truncated says whether more remain, which the page
    needs so as not to write "see the 30 values" when there are two hundred.
    """
    large = search(q="église", type=["architect"], size=1)
    assert len(large["facets"]["town"]) == 30
    assert large["facets_truncated"]["town"] is True

    etroite = search(q='"entrer chez Labrouste"', type=["architect"], size=1)
    assert len(etroite["facets"]["town"]) < 30
    assert etroite["facets_truncated"]["town"] is False


def test_une_sous_chaine_de_nom_est_trouvee(search):
    """\"ron\" must find FERRON, as the LIKE search of the SQL indexes did."""
    names = [h["name"] for h in search(q="ron", type=["architect"], size=20)["items"]]
    assert any(nom.startswith("FERRON") for nom in names)
    assert any(nom.startswith("BARON") for nom in names)


def test_les_filtres_restreignent_aussi_les_rebonds(search):
    """Filtering on a town must shrink the counts offered as pivots."""
    unfiltered = search(q="antoine", type=["architect"], size=1)
    filtered = search(q="antoine", type=["architect"], town="Paris", size=1)
    assert filtered["total"] < unfiltered["total"]

    compte_sans = {f["value"]: f["total"] for f in unfiltered["facets"]["entity_type"]}
    compte_avec = {f["value"]: f["total"] for f in filtered["facets"]["entity_type"]}
    assert compte_avec["building"] <= compte_sans["building"]
    assert compte_avec.get("person", 0) < compte_sans["person"]


def test_le_nom_n_est_pas_repete_en_extrait(search):
    """The name is already the first column of the table: the excerpt does not repeat it.

    A notice that owes its presence to its name alone has no excerpt, and the name column is
    what shows the match.
    """
    data = search(q="antoine", type=["architect"], size=50)
    assert data["total"] == 23

    millault = next(h for h in data["items"] if h["name"].startswith("MILLAULT"))
    assert millault["highlight"] is None

    for hit in data["items"]:
        if hit["highlight"]:
            assert hit["highlight"] != hit["name"], "un extrait ne doit pas être le nom lui-même"


def test_le_corps_de_la_notice_prime_sur_l_identite(search):
    """A result found through its text must not drag the echo of its own name along."""
    vaudoyer = next(
        h for h in search(q="antoine", type=["architect"], size=50)["items"]
        if h["name"] == "VAUDOYER Léon"
    )
    assert "Élève de son père <mark>Antoine</mark> Vaudoyer" in vaudoyer["highlight"]
    assert "VAUDOYER" not in vaudoyer["highlight"]


def test_une_correspondance_par_la_commune_est_montree(search):
    """Searching a place must flag it even when the biography does not name it."""
    items = search(q="Bourges", type=["architect"], size=50)["items"]
    par_commune = [h for h in items if h["highlight"] and "<mark>Bourges</mark>" in h["highlight"]]
    assert par_commune, "au moins un architecte doit être désigné par la commune de ses bâtiments"


# =====================================================================
# The endpoint doubles as a browsable index
# =====================================================================

def test_sans_terme_toutes_les_notices_repondent(search):
    """The directory table is browsable with no search at all, in alphabetical order."""
    data = search(type=["architect"], size=5)
    assert data["total"] == 513
    names = [h["name"] for h in data["items"]]
    assert names == sorted(names, key=lambda n: n.lower())
    assert names[0].startswith("ABADIE")
    # no term, so no excerpt to highlight
    assert all(h["highlight"] is None for h in data["items"])


def test_le_tri_par_defaut_depend_de_la_presence_d_un_terme(search):
    alphabetique = search(type=["architect"], size=3)["items"]
    pertinence = search(q="cathédrale", type=["architect"], size=3)["items"]
    assert [h["name"] for h in alphabetique] == sorted(h["name"] for h in alphabetique)
    scores = [h["score"] for h in pertinence]
    assert scores == sorted(scores, reverse=True)


def test_filtre_par_initiale(search):
    data = search(type=["architect"], letter="L", size=100)
    assert data["total"] == 54
    from unidecode import unidecode
    assert all(unidecode(h["name"])[0].upper() == "L" for h in data["items"])


def test_l_initiale_est_insensible_aux_accents(search):
    """E must bring back both ÉMERY and ESQUIÉ: title.sort is folded."""
    names = [h["name"] for h in search(type=["architect"], letter="e", size=100)["items"]]
    assert any(nom.startswith("É") for nom in names)
    assert any(nom.startswith("E") for nom in names)


def test_la_barre_d_initiales_garde_ses_lettres(search):
    """Choisir une initiale ne doit pas faire disparaître les autres de la facette.

    La facette des initiales ignore l'initiale choisie — sinon la barre de lettres se réduirait à
    la seule lettre active au premier clic, et il n'y aurait plus moyen d'en changer.
    """
    toutes = search(type=["architect"], size=1)["facets"]["initial"]
    sur_l = search(type=["architect"], letter="L", size=1)["facets"]["initial"]
    assert len(sur_l) == len(toutes) > 20
    assert {f["value"] for f in sur_l} == {f["value"] for f in toutes}


def test_les_facettes_de_filtrage_suivent_l_initiale(search):
    """Town and building type describe what is displayed."""
    toutes = search(type=["architect"], size=1)
    sur_l = search(type=["architect"], letter="L", size=1)
    assert max(f["total"] for f in sur_l["facets"]["town"]) < max(
        f["total"] for f in toutes["facets"]["town"]
    )


def test_les_deux_qualites_dans_le_meme_tableau(search):
    """The kind facet widens the table to cited persons."""
    architectes = search(q="antoine", type=["architect"], size=50)
    les_deux = search(q="antoine", type=["architect", "person"], size=50)
    assert architectes["total"] == 23
    assert les_deux["total"] == 27
    assert {h["entity_type"] for h in les_deux["items"]} == {"architect", "person"}

    citee = next(h for h in les_deux["items"] if h["entity_type"] == "person")
    # a cited person has no notice: their context is the architect who names them
    assert citee["architects"]
    assert citee["legacy_id"] is None
