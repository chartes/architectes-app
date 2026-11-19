# architectes-app API
Backend of the Directory of the diocesan architects of the 19th century
(*Répertoire des architectes diocésains du XIXe siècle*, directed by Jean-Michel Leniaud),
replacing the original website [elec.enc.sorbonne.fr/architectes](http://elec.enc.sorbonne.fr/architectes/).

![Static Badge](https://img.shields.io/badge/python-3.12-blue?style=for-the-badge&logo=python&label=PYTHON&color=blue)

![Static Badge](https://img.shields.io/badge/FastAPI-0.121-blue?logo=fastapi)
![Static Badge](https://img.shields.io/badge/SQLAlchemy-2.0-blue)
![Static Badge](https://img.shields.io/badge/SQLite-blue?logo=sqlite)

The API is read-only (no admin interface) and serves the data of a SQLite database.

## What is in the repository, and what is not

The source tables are versioned: `data/tables/` holds the directory itself — 868 persons (513
architects and 355 cited persons) with their biography and bibliography, 2 327 buildings, 2 750
places and the four link tables — as `|` separated CSV files. A clone is therefore enough to
build the database with `db-create`.

The ongoing linkage work is not versioned and stays on the editor's workstation:
`data/validations/`, the manual validations of the attachment to the INSEE and Wikidata reference
sets, and `apply_civil_status.py`, which applies the civil-status findings of the Archives
nationales to `data/tables/person.csv`. The section "Manual validations" below describes those
files; ask the editorial team for the current copy before running `import-validations`.

## Install

- Ensure you are running Python 3.12, for example with pyenv:
  ```bash
  pyenv shell 3.12
  ```

- Set up the virtual environment:
  <pre><code>
  cd <b><i>path/to/projects_folder</i></b>/architectes-app
  python -m venv <b><i>your_venv_name</i></b>
  source <b><i>your_venv_name</i></b>/bin/activate
  pip install -r requirements.txt
  </code></pre>

## Configuration

Each environment (`local`, `dev`, `staging`, `prod`, `test`) has its own `.env` file: `local.env`, `dev.env`, `staging.env`, `prod.env`, `test.env`.
The file is loaded when the app or the command line starts; variables already set in the environment take precedence.

| Variable | Description |
|---|---|
| `DATABASE_URI` | SQLAlchemy URI, or a path relative to the project folder (e.g. `db/architectes.local.sqlite`) |
| `APP_URL_PREFIX` | Prefix of the API routes (`/api` when empty) |
| `SECRET_KEY` | Secret key |
| `DB_ECHO` | `True` to log the SQL queries |
| `ELASTICSEARCH_URL` | Elasticsearch instance shared by the ELEC projects. Empty disables the search: `/search` answers 503 and the rest of the API keeps working |
| `ELASTICSEARCH_INDEX` | Index name, one per environment (`architectes`, `architectes_local`, `architectes_test`…) so a local rebuild never touches production |
| `SEARCH_RESULT_PER_PAGE` | Default page size of the search results |

## Launch the app

From the project folder, with the virtual environment activated:

<pre><code>
python flask_app.py --config <b><i>local/dev/staging/prod/test</i></b>
</code></pre>

The `.env` file of the environment is loaded before the app is created
(the `SERVER_ENV_CONFIG` environment variable, when set, takes precedence over `--config`).
The app is served by Uvicorn on http://localhost:5000.

For servers, the ASGI application is located at `flask_app:app`:
<pre><code>
SERVER_ENV_CONFIG=<b><i>prod</i></b> uvicorn flask_app:app --host 0.0.0.0 --port 5000
</code></pre>

Then visit http://localhost:5000/docs (Swagger) or http://localhost:5000/redoc for the API documentation.

## API

Routes are listed with the default `/api` prefix. All filters on names and labels are case and accent insensitive.
Lists are paginated with the `page` and `size` (max 1000) parameters and return `items`, `total`, `page`, `size` and `pages`.

| Route | Description | Original site |
|---|---|---|
| `GET /api/infos` | Totals, most cited architects and buildings (`limit`) | Home page |
| `GET /api/architects` | Architects with their buildings and co-architects (`name`, `letter`) | Index des architectes |
| `GET /api/architects/letters` | Initial letters of the architects' names, with counts | |
| `GET /api/architects/{id}` | Notice: biography, bibliography, buildings, cited architects (`cites`), citing architects (`cited_by`), cited persons, places | Notice |
| `GET /api/architects/legacy/{legacy_id}` | Notice from the architect number of the original site (`/architectes/504`) | Notice |
| `GET /api/buildings` | Buildings with their architects (`q`, `town`, `type`, `architect_id`, `sort=town/type/placename/architects`, `order=asc/desc`) | Index des bâtiments |
| `GET /api/buildings/types` | Building types, with counts (`q`, `limit`) | |
| `GET /api/buildings/towns` | Towns, with counts (`q`, `limit`) | |
| `GET /api/buildings/{id}` | Building with its architects | |
| `GET /api/persons` | Persons (non-architects) with the architects citing them (`name`, `letter`, `architect_id`) | Index de personnes |
| `GET /api/persons/letters` | Initial letters of the persons' names, with counts | |
| `GET /api/persons/{id}` | Person with the architects citing them | |
| `GET /api/places` | Places mentioned in the notices (`q`, `town`, `architect_id`) | |
| `GET /api/places/{id}` | Place with its architects | |
| `GET /api/search` | Notices, browsable and searchable (`q` optional, `type`, `letter`, `town`, `building_type`, `architect_id`, `sort=score/name`, `order`, `highlight`, `facets`) | Index des architectes + Recherche |
| `GET /api/search/status` | State of the search: instance configured, reachable, index built | |

Notes:
- The links between notices in the biographies use the numbering of the original site (`<a href="432">`).
  The API rewrites them with the database id: `<a href="/architects/575" data-architect-id="575">`.
- The original site does not repeat in "Autres architectes concernés" (`cited_by`) the architects already listed in "Voir aussi" (`cites`).
- The bibliography and presentation pages of the original site are static texts, not stored in the database.

## Tests

<pre><code>
python -m pytest
</code></pre>

The tests load `test.env` and only read data. They run against `db/architectes.local.sqlite`,
unless another database is given with the `DATABASE_URI` environment variable.

## Command line

The database and the index are managed with `manage.py`. The `--config` option (default: `dev`)
selects the `.env` file, hence the database, used by the commands.

<pre><code>
python manage.py --config <b><i>local/dev/staging/prod/test</i></b> <b><i>COMMAND</i></b>
</code></pre>

```bash
python manage.py --help

Usage: manage.py [OPTIONS] COMMAND [ARGS]...

  Command line for the FastAPI/SQLAlchemy database.

Options:
  --config [local|dev|staging|prod|test]
                                  Configuration to use (<config>.env file),
                                  read by manage.py  [default: dev]
  --help                          Show this message and exit.

Commands:
  db-create           Creates the tables and imports the TSV data.
  db-recreate         Drop and recreate the local database.
  db-show             Shows the first rows of a table.
  es-create-index     Creates the Elasticsearch index with its analysers...
  es-index            Rebuilds the full-text index from the database.
  es-search           Runs a search from the command line (a quick check...
  es-status           Shows the search status: instance, index, number of...
  import-validations  Imports the manual validations (data/validations)...
```

- `db-create` creates the tables and imports the files of `data/tables/` (`|` separated).
- `db-recreate` drops the tables before running `db-create`.
- `db-show TABLE --limit N` displays the first rows of a table (`person`, `building`, `place`, `cf`, `persref`, `built_by`, `place_architect`).
- `es-index`, `es-create-index`, `es-status` and `es-search` manage the full-text index, see below.

## Manual validations

Manual validations of the localisation of buildings and places are kept in `data/validations/` and imported into the database with:

<pre><code>
python manage.py --config <b><i>local</i></b> import-validations (--dry-run) (--with-proposals) (--with-web)
</code></pre>

| File | Content | Imported |
|---|---|---|
| `batiments_validation.tsv` | One row per building × architect. Fill `insee_valide` (France) or `wikidata_lieu_valide` (abroad), optionally `wikidata_batiment_valide` (several QIDs separated by `;`), `long_lat` (the building's point, `(longitude, latitude)`) and `source_validation`. Filling one row of a building is enough. | yes |
| `lieux_validation.tsv` | One row per place × person, for the biographical places of the notices (birth, training, career) that are not buildings: « Bordeaux », « Charente », « Paris — École des Beaux-Arts ». Fill `insee_valide` (commune), `territoire_valide` (department, region or country when the notice gives no commune), `wikidata_lieu_valide` (foreign town) and `source_validation`. | yes |
| `nouvelles_entrees.tsv` | Entries to create in `buildings`, `place`, `BuiltBy` and `PlaceArchitect` (`champs` column: `key=value \| key=value`). | yes |
| `liens_externes.tsv` | Links to other resources (Mérimée, Wikidata, CatZArts…). The `entite` column says what the row is about: `batiment` (default, applies to the building and the place of the same id), `lieu` or `personne`. | yes |
| `personnes.tsv` | Corrections on persons: `nom_corrige`, `est_architecte`. Applied only when `decision` says yes. | yes |
| `liens_manquants.tsv` | Architect × building links to create (`BuiltBy`, `PlaceArchitect`), with the architect proposed by the notices. Applied only when `decision` says yes. | yes |
| `noms_batiments.tsv` | Name (dedication or proper name) of the buildings whose `batiment` column is empty, taken from the web searches and the external notices. Applied to `buildings.placename` and `place.batiment` only when `decision` says yes; the previous value is kept in `building_edit`. | yes |
| `corrections_attribution.tsv` | Architect × building links to replace: the proposed architect is linked, the current one unlinked. Applied only when `decision` says yes. | yes |

The `batiments_validation.tsv` columns are, in order: the labels of the building (`commune`, `type`, `batiment`, `architecte`, `co_architectes`),
the automatic proposal (`proposition_*`, `candidats`), the documentary sources (`notices_merimee`, `notices_archidoc`),
the result of the web searches (`recherche_web_*`: status `confirmé` / `probable` / `non trouvé`, INSEE code, commune, identified building,
agreement with the automatic proposal, sources and note), the places quoted in the same sentence of the notice (`contexte_notice_*`),
and finally the four columns to fill by hand (`insee_valide`, `wikidata_lieu_valide`, `wikidata_batiment_valide`, `source_validation`).

`personnes.tsv`, `liens_manquants.tsv`, `corrections_attribution.tsv` and `noms_batiments.tsv` are decision files: a row is applied only when its
`decision` column says yes (`oui`, `validé`…). Unlike the derived tables, they write into the published tables
(`person`, `BuiltBy`, `PlaceArchitect`, `buildings`, `place`): the import stays idempotent, but removing a line does not undo the change
(run `db-recreate` then import again). Each correction is recorded in the `person_edit` and `building_edit` tables, with the previous values.

A person promoted to architect keeps out of the legacy numbering: `GET /api/architects/legacy/{id}` and the links
rewritten in the biographies follow the rank among the 513 architects of the original site, which does not move.

### Geographic referential

A notice does not always name a commune: it may give a department (« Cher »), a region or a former province
(« Berry », « Poitou »), or a country (« Algérie »). The `territoire` table therefore holds four levels and
every localisation points at the most precise one known:

| Level | Code | Source |
|---|---|---|
| `commune` | INSEE code (`18033`) | `insee_commune.tsv` (36 680 communes) |
| `departement` | `DEP_18` | `insee_territoire.tsv` |
| `region` | `REG_24`, or `HIST_berry` for a former province | `insee_territoire.tsv` |
| `pays` | ISO 3166 alpha-2 (`FR`, `DZ`) | `insee_territoire.tsv` |

`insee_territoire.tsv` sits next to `insee_commune.tsv` and is of the same vintage: departments and regions come
from the `insee_ref` table of dico-topo, countries from `countries_ISO_3166`, Wikidata ids from Wikidata
(P2586 for departments, P2585 for regions). Its `alias` column carries the 19th century names of renamed
departments (Seine-Inférieure → `DEP_76`, Basses-Alpes → `DEP_04`…); departments that were split (Seine,
Seine-et-Oise, Meurthe) and former provinces have their own `HIST_*` entries.

Each row has a `parent_code`, and the upper levels of a used commune are inserted with it: from any
localisation the hierarchy can be walked up to the country.

### Coordinates

For the map, coordinates follow the convention of the DIL city referential: a single string
`long_lat`, written `(longitude, latitude)`.

- `territoire.long_lat` holds the centre of the commune, taken from `insee_commune.tsv`. Departments,
  regions and countries have none for the moment.
- `localisation.long_lat` holds the point of the building itself, which is more precise than the
  commune centre. It comes from the `long_lat` column of `batiments_validation.tsv` and
  `lieux_validation.tsv`, and stays empty until the building has been pointed. For a vanished
  building, point what stands there now and say so in `source_validation`.

A map can therefore always place a validated entity: on its own point when it has one, on the centre
of its commune otherwise. A foreign town has no code: it keeps its
Wikidata id in `wikidata_place` and is attached to its country through `territory_code`.

- The import fills the `territoire`, `localisation` and `external_link` tables, which are rebuilt from these files at each run: run it again after each change of the files or after `db-recreate`.
- A building validation also applies to the place with the same id (every building exists in the `place` table with the same id);
  `lieux_validation.tsv` only covers the 423 places that have no building twin, and never overrides a building validation.
- Contradictory validations of a building, invalid INSEE codes or Wikidata ids are reported and not imported.

### Civil status from the Archives nationales

`data/validations/etat_civil_certain.tsv` and `etat_civil_validation.tsv` hold the birth and death dates
and the first names that the Archives nationales finding aids add to the repertoire. They are **not** read
by `import-validations`: civil status lives in the text of each notice, not in a column. Apply them with

```bash
python apply_civil_status.py              # simulation
python apply_civil_status.py --apply  # writes data/tables/person.csv (backup in .bak)
```

Every row of the first file is applied; from the second one, only the rows whose `decision` column says
yes. Name corrections are not written directly: the script adds them to `personnes.tsv` with
`decision = oui`, so the usual import applies them and keeps the previous name in `person_edit`.
`carrieres_f19.tsv` is a plain report (architects missing from the repertoire, duplicates, unresolved
homonyms): no script reads it.
- `--insee-file` gives the INSEE referential of communes (TSV without header, default `../insee_commune.tsv`); communes are checked against it.
- `--with-proposals` also imports the automatic « sûr » localisations that are not validated yet.
- `--with-web` also imports the `recherche_web_*` localisations marked « confirmé », with the status « confirmé par recherche web ».
  A manual validation always wins over a web result, which itself wins over an automatic proposal.
- `--dry-run` runs the import on a temporary copy of the database and prints the report.

## Full-text search

Served by the Elasticsearch instance the other ELEC projects already share (Lettres, Miroir,
encpos, DicoTopo): we only add an index. The database stays the single source of truth — the
index holds nothing that does not come from it, and is rebuilt from scratch at will.

### Build the index

```bash
# the index, its analyzers and its mapping, then all the documents
python manage.py --config local es-index --rebuild

# state of the search: instance, index, documents per type
python manage.py --config local es-status

# try a query without the API
python manage.py --config local es-search "architecte diocésain" --type architect
```

`--rebuild` deletes the index before recreating it. It is required after changing
`elasticsearch/_global.conf.json`, since the analyzers of a live index cannot be modified.
**Run `es-index` again after `import-validations`**: the index is not kept in sync by the ORM.

5 945 documents are indexed, one per notice, told apart by `entity_type`:

| `entity_type` | Count | Source | Indexed text |
|---|---|---|---|
| `architect` | 513 | `person` where `isArchi` | name, biography, bibliography, towns and types of their buildings |
| `person` | 355 | `person` where not `isArchi` | name, names of the architects citing them |
| `building` | 2 327 | `buildings` | label, town, type, dedication, names of its architects |
| `place` | 2 750 | `place` | label, town, type, building name, names of its architects |

The notices are HTML (cross-references, italics, notes). They are reduced to plain text before
indexing, so that the highlighted fragments are clean text and not pieces of cut-off tags.

### Index configuration

Two files, following the convention of the other projects:

| File | Content |
|---|---|
| `elasticsearch/_global.conf.json` | Analyzers: `folding` (elision, `icu_folding`), `folding_stemmed` (+ light French stemmer), `prefix_index` (edge n-grams), `infix_index` (n-grams), and the `sortable` normalizer |
| `elasticsearch/architectes.conf.json` | Mapping of the document fields |

The mapping keeps that name whatever the target index: it describes the shape of the documents,
not the environment. `icu_folding` needs the `analysis-icu` plugin, which the instance has.

### Query

`GET /api/search?q=…` returns the page shape of the indexes — `items`, `total`, `page`, `size`,
`pages` — plus `facets`, `facets_truncated` and `took`. Each hit carries `entity_type`,
`legacy_id` when there is one, and `highlight`, the fragments of text with the searched term
wrapped in `<mark>`.

**`q` is optional.** Without it every notice answers, in alphabetical order: the route is then the
browsable index of the répertoire, narrowed by `letter` (initial of the name, accent insensitive)
and by the facets. `sort` defaults to `score` when `q` is given and to `name` otherwise —
`sort=name` uses `title.sort`, a keyword normalized to lowercase without accents, so « ÉMERY »
files under E.

The name is **not** highlighted: it is already the first column of the front end's table, and
repeating it as an extract only doubled the row. A match that bears on the name alone therefore
has no extract, and is read in the name itself.

The query is a `simple_query_string`, so the syntax a scholarly index is expected to accept works,
and a malformed input is read as plain text instead of being rejected:

| Input | Effect |
|---|---|
| `eglises` | accent, case and stem insensitive: finds « église » |
| `"architecte diocésain"` | exact phrase, contiguous words |
| `+cathédrale -restauration` | first word required, second excluded |
| `Lass` | start of a name: finds LASSUS, LASSENCE (`title.prefix`) |
| `ron` | middle of a name: finds FERRON, BARON (`title.infix`) |
| `Bourges cathédrale` | both terms required (default operator `and`) |

`title.infix` reproduces what the SQL indexes did with `LIKE %…%`, which the architect table of
the front end now has to cover on its own. It works on names only, so `antoine` matches a
building named « rue Antoinette » but not a biography that mentions that street.

Fields are weighted: a name outweighs an occurrence in the body of a notice, a town outweighs a
building type. Notice types are weighted too (`ENTITY_WEIGHTS` in `app/search/query.py`): the
subject of the répertoire is the architects, so their notice comes before a derived entry that
merely carries their name.

The names of the architects attached to a building, a place or a cited person are indexed
(`architects`, `architect_ids`) but **deliberately absent from the queried fields**. Including
them meant that searching a first name dragged in the complete works of every namesake: `antoine`
returned 471 results instead of 33, of which 169 buildings owed their presence only to their
architect's name — a prison at Saintes built by Brossard Antoine. Thematic searches were not
affected either way (`cathédrale` and `Bourges` return the same counts), so the field was dropped
from `QUERY_FIELDS`. The link between an architect and their buildings is now carried by the
facets and the pivots, not by copying the name into every edifice.

The two facet scopes answer two different needs, and the restriction on `type` is applied as a
`post_filter` precisely so that they can differ:

### Facets: three scopes

Each facet must ignore the restriction it serves to set, otherwise it would lose all its other
values on the first click. `type` and `letter` are therefore applied as a `post_filter`, and the
aggregations re-apply what each of them needs:

| Facet | Scope | Use |
|---|---|---|
| `entity_type` | ignores `type` and `letter` | how many notices of each kind would answer — the quality facet, and the pivots towards the other indexes |
| `initial` | ignores `letter`, keeps `type` | the letter bar, which must keep every letter once one is picked |
| `town`, `building_type` | the notices kept | filters, so they describe what is displayed |

So `?q=antoine&type=architect` returns `total: 23` — the same 23 notices as the original site —
while `facets.entity_type` still reports the 3 buildings, 3 places and 4 cited persons that answer
too. `facets_truncated` says, per facet, whether values remain beyond the thirty returned, so a
capped list is not presented as an exhaustive one.

### Degradation

The search is the only service of the API that depends on a third party, so it degrades on its own.
If `ELASTICSEARCH_URL` is empty, the instance is unreachable or the index has not been built,
`/search` answers 503 with the reason and everything else keeps serving. `/search/status` says
which of the three it is.

`test.env` leaves `ELASTICSEARCH_URL` empty: the test suite does not need a running Elasticsearch.
The search tests build a throwaway `architectes_test` index and are skipped if no instance answers
(`ELASTICSEARCH_TEST_URL` to point elsewhere).
