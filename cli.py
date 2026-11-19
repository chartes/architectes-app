import os
import csv
import click

from app import create_app
from app.api.routes import json_loads
from app.models.models import *
from app.api.database import SessionLocal, engine, Base
from app.models.dtypes_spec import DTYPE_SPEC

from config import ENV_NAMES, get_settings

# -------------------------------------------------------------
# Helpers
# -------------------------------------------------------------
def add_default_users(db):
    """Optional, to be filled in later."""
    db.flush()

def load_tsv_to_db(file_path, model):
    """Charge un fichier TSV dans une table SQLAlchemy synchrone."""
    if not os.path.exists(file_path):
        click.echo(f"⚠️  Fichier introuvable : {file_path}")
        return

    table_name = getattr(model, "__tablename__", getattr(model, "name", "inconnue"))
    click.echo(f"📥 Chargement : {file_path} → {table_name}")

    with open(file_path, newline='', encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        records = [row for row in reader]

    # Convertir les chaînes vides en None
    for row in records:
        for key, value in row.items():
            if value == "":
                row[key] = None

    with SessionLocal() as session:
        session.execute(model.__table__.insert(), records)
        session.commit()

    click.echo(f"✅ {len(records)} rows inserted into {table_name}")

# -------------------------------------------------------------
# CLI principal
# -------------------------------------------------------------
def make_cli():
    """Creates a Command Line Interface for everydays tasks

    :return: Click groum
    """

    @click.group()
    @click.option('--config', default="dev", type=click.Choice(ENV_NAMES), show_default=True,
                  help="Configuration to use (<config>.env file), read by manage.py")
    @click.pass_context
    def cli(ctx, config):
        """Command line for the FastAPI/SQLAlchemy database."""
        ctx.ensure_object(dict)
        ctx.obj['CONFIG'] = config
        ctx.obj['APP'] = create_app(config)
        click.echo(f"⚡ Loading application with config : {config}")


    # ---------------------------------------------------------
    # Command: db-create
    # ---------------------------------------------------------
    @click.command("db-create")
    @click.pass_context
    def db_create(ctx):
        """Creates the tables and imports the TSV data."""
        click.echo("🧱 Creating tables...")
        Base.metadata.create_all(bind=engine)

        current_dir = str(os.path.dirname(__file__)) + '/'
        base_path = os.path.join(current_dir, "data/tables")

        ORDER_IMPORT = [
            ("person.csv", Person),
            ("building.csv", Building),
            ("place.csv", Place),
            ("cf.csv", cf_table),
            ("persref.csv", personRef_table),
            ("built_by.csv", builtBy_table),
            ("place_architect.csv", placeArchitect_table),
        ]

        with SessionLocal() as session:
            for filename, model in ORDER_IMPORT:
                path = os.path.join(base_path, filename)
                if not os.path.exists(path):
                    click.echo(f"⚠️  Fichier introuvable : {path}")
                    continue

                table_name = getattr(model, "__tablename__", getattr(model, "name", "inconnue"))
                click.echo(f"📥 Chargement : {path} → {table_name}")

                with open(path, newline="", encoding="utf-8") as f:
                    reader = csv.DictReader(f, delimiter="|")
                    records = [row for row in reader]

                for row in records:
                    for key, value in row.items():
                        if value == "":
                            row[key] = None
                    if 'isArchi' in row:
                        row['isArchi'] = True if row['isArchi'] in ('1', 'True', 'true') else False

                # ORM ou Table Core
                table = model.__table__ if hasattr(model, "__table__") else model
                session.execute(table.insert(), records)
                click.echo(f"✅ {len(records)} rows inserted into {table_name}")

            session.commit()

        click.echo("✅ Database created successfully.")


    # ---------------------------------------------------------
    # Command: db-recreate
    # ---------------------------------------------------------
    @click.command("db-recreate")
    @click.pass_context
    def db_recreate(ctx):
        """Drop and recreate the local database."""
        click.echo("🧨 Removing previous database...")
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)

        click.echo("🧱 Database recreated, importing data...")
        ctx.invoke(db_create)


    # -----------------------------------------------------
    # Command: db-show
    # -----------------------------------------------------
    @click.command("db-show")
    @click.argument("table")
    @click.option("--limit", default=10, help="Maximum number of rows to show")
    @click.pass_context
    def db_show(ctx, table, limit):
        """Shows the first rows of a table."""
        MODELS = {
            "person": Person,
            "building": Building,
            "place": Place,
            "cf": cf_table,
            "persref": personRef_table,
            "built_by": builtBy_table,
            "place_architect": placeArchitect_table,
        }

        table_name = table.lower()
        if table_name not in MODELS:
            click.echo(f"❌ Table inconnue : {table_name}")
            click.echo(f"Tables disponibles : {', '.join(MODELS.keys())}")
            return

        model = MODELS[table_name]
        table = model.__table__ if hasattr(model, "__table__") else model

        with SessionLocal() as session:
            result = session.execute(table.select().limit(limit))
            rows = result.mappings().all()

            if not rows:
                click.echo(f"⚠️  No data found in {table_name}.")
                return

            click.echo(f"📊 Preview of {table_name} (max {limit} rows):\n")
            for row in rows:
                click.echo(str(dict(row)))

    # ---------------------------------------------------------
    # Elasticsearch commands: index creation and indexing
    # ---------------------------------------------------------
    @click.command("es-create-index")
    @click.option("--rebuild", is_flag=True,
                  help="Delete the existing index before recreating it (the only way to change the analysers)")
    @click.pass_context
    def es_create_index(ctx, rebuild):
        """Creates the Elasticsearch index with its analysers and mapping."""
        from app.search import SearchUnavailable, create_index, index_name

        try:
            name = index_name()
            click.echo(f"🧱 Index '{name}': creating{' (rebuild)' if rebuild else ''}…")
            create_index(rebuild=rebuild)
            click.echo(f"✅ Index '{name}' ready.")
        except SearchUnavailable as error:
            click.echo(f"❌ {error}")
            raise click.Abort()
        except Exception as error:
            click.echo(f"❌ Cannot create the index: {error}")
            raise click.Abort()

    @click.command("es-index")
    @click.option("--rebuild", is_flag=True,
                  help="Delete and recreate the index before filling it (recommended after an import)")
    @click.option("--type", "entity_types", multiple=True,
                  type=click.Choice(["architect", "person", "building", "place"]),
                  help="Index only these kinds of notice (repeatable, default: all)")
    @click.pass_context
    def es_index(ctx, rebuild, entity_types):
        """Rebuilds the full-text index from the database.

        The database is the only source: the index carries nothing that does not come from it
        and can be rebuilt at any time. Run it again after "import-validations".
        """
        from app.search import SearchUnavailable, create_index, get_client, index_name
        from app.search.indexer import index_documents

        try:
            name = index_name()
            client = get_client(timeout=120)
            if not client.ping():
                click.echo("❌ Elasticsearch is unreachable: check ELASTICSEARCH_URL.")
                raise click.Abort()

            click.echo(f"🧱 Index '{name}'…")
            create_index(rebuild=rebuild)

            with SessionLocal() as session:
                counts = index_documents(
                    session, client, name,
                    entity_types=list(entity_types) or None,
                    progress=lambda n: click.echo(f"   … {n} documents", nl=True),
                )

            labels = {
                "architect": "architects",
                "person": "cited persons",
                "building": "buildings",
                "place": "places",
            }
            for key, label in labels.items():
                if key in counts:
                    click.echo(f"   {counts[key]:>6} {label}")
            if counts.get("errors"):
                click.echo(f"⚠️  {counts['errors']} document(s) refused by Elasticsearch.")
            click.echo(f"✅ {counts.get('total', 0)} documents indexed into '{name}'.")
        except SearchUnavailable as error:
            click.echo(f"❌ {error}")
            raise click.Abort()

    @click.command("es-status")
    @click.pass_context
    def es_status(ctx):
        """Shows the search status: instance, index, number of documents per kind."""
        from app.search import index_exists, index_name, ping, search_enabled
        from app.search.client import _settings

        settings = _settings()
        click.echo(f"URL       : {settings.elasticsearch_url or '(not configured)'}")
        click.echo(f"Index     : {index_name()}")
        if not search_enabled():
            click.echo("State     : search disabled (ELASTICSEARCH_URL empty)")
            return
        if not ping():
            click.echo("État      : instance injoignable")
            return
        if not index_exists():
            click.echo("État      : instance joignable, index absent (lancez « es-index »)")
            return

        from app.search import get_client

        client = get_client()
        total = client.count(index=index_name())["count"]
        click.echo(f"State     : ready, {total} documents")
        agregats = client.search(
            index=index_name(), size=0,
            aggregations={"types": {"terms": {"field": "entity_type", "size": 10}}},
        )
        for bucket in agregats["aggregations"]["types"]["buckets"]:
            click.echo(f"   {bucket['doc_count']:>6} {bucket['key']}")

    @click.command("es-search")
    @click.argument("query")
    @click.option("--size", default=10, show_default=True, help="Number of results shown")
    @click.option("--type", "entity_types", multiple=True,
                  type=click.Choice(["architect", "person", "building", "place"]),
                  help="N'interroger que ces types de notices")
    @click.pass_context
    def es_search(ctx, query, size, entity_types):
        """Runs a search from the command line (a quick check of the index)."""
        from app.search import SearchUnavailable
        from app.search.query import search

        try:
            result = search(q=query, size=size, entity_types=list(entity_types) or None)
        except SearchUnavailable as error:
            click.echo(f"❌ {error}")
            raise click.Abort()

        click.echo(f"🔎 {result['total']} result(s) in {result['took']} ms\n")
        for hit in result["items"]:
            click.echo(f"[{hit['entity_type']:>9}] {hit['name']}  (score {hit['score']:.2f})")
            if hit["highlight"]:
                extrait = hit["highlight"].replace("<mark>", "«").replace("</mark>", "»")
                click.echo(f"            {extrait[:300]}")
        facettes = result.get("facets", {}).get("entity_type", [])
        if facettes:
            click.echo("\nPar type : " + ", ".join(f"{f['value']} {f['total']}" for f in facettes))

    # ---------------------------------------------------------
    # Command: import-validations
    # ---------------------------------------------------------
    @click.command("import-validations")
    @click.option("--dir", "validations_dir", default=os.path.join(os.path.dirname(__file__), "data", "validations"),
                  show_default=True, help="Dossier des fichiers de validation")
    @click.option("--insee-file", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "insee_commune.tsv"),
                  show_default=True, help="INSEE reference of communes (headerless TSV)")
    @click.option("--with-proposals", is_flag=True,
                  help="Also import the unvalidated automatic 'sure' matches")
    @click.option("--with-web", is_flag=True,
                  help="Also import the 'confirmed' matches found through web research")
    @click.option("--dry-run", is_flag=True, help="Affiche le bilan sans modifier la base")
    @click.pass_context
    def import_validations_cmd(ctx, validations_dir, insee_file, with_proposals, with_web, dry_run):
        """Imports the manual validations (data/validations) into the database."""
        import shutil
        import tempfile

        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session

        from app.validations import import_validations

        target_engine, tmp_dir = engine, None
        if dry_run:
            # SQLite commits table creation at once: the dry run works on a copy
            if engine.url.get_backend_name() != "sqlite" or not engine.url.database:
                click.echo("❌ --dry-run n'est disponible que pour une base SQLite fichier")
                raise click.Abort()
            tmp_dir = tempfile.mkdtemp(prefix="import-validations-")
            copy = os.path.join(tmp_dir, "simulation.sqlite")
            shutil.copy(engine.url.database, copy)
            target_engine = create_engine(f"sqlite:///{copy}")

        with Session(target_engine) as session:
            report = import_validations(session, validations_dir, insee_file=os.path.abspath(insee_file),
                                        with_proposals=with_proposals, with_web=with_web)
            for warning in report.warnings:
                click.echo(f"⚠️  {warning}")
            for error in report.errors:
                click.echo(f"❌ {error}")
            click.echo(f"🧱 new entries: {report.new_buildings} building(s), {report.new_places} place(s), "
                       f"{report.new_relations} relation(s)")
            if report.buildings_named:
                click.echo(f"🏷️  buildings named: {report.buildings_named}")
            if report.persons or report.links_added or report.links_removed:
                click.echo(f"👤 persons corrected: {report.persons}; architect × building links: "
                           f"+{report.links_added} / -{report.links_removed}")
            for status, count in sorted(report.localisations.items()):
                click.echo(f"📍 localisations « {status} » : {count}")
            if report.coordinates:
                click.echo(f"🗺️  buildings placed on the map: {report.coordinates}")
            territories = " ; ".join(f"{kind} {n}" for kind, n in sorted(report.territories.items()))
            click.echo(f"🔗 liens externes : {report.links} ; territoires : {sum(report.territories.values())}"
                       + (f" ({territories})" if territories else ""))
            if dry_run:
                session.rollback()
            else:
                session.commit()
        if dry_run:
            target_engine.dispose()
            shutil.rmtree(tmp_dir, ignore_errors=True)
            click.echo("🔎 dry run on a copy of the database: nothing written")
        else:
            click.echo("✅ validations imported")
            # the full-text index is not kept up to date by the ORM: it is rebuilt by hand
            from app.search import search_enabled
            if search_enabled():
                click.echo("↪️  remember to rebuild the index: "
                           f"python manage.py --config {ctx.obj.get('CONFIG') if ctx.obj else '<env>'} "
                           "es-index --rebuild")


    # @click.command("load-fixtures")
    # def db_load_fixtures():
    #     """ Reload fixtures
    #     """
    #     with app.app_context():
    #         from app import db
    #         from tests.data.entities import load_fixtures
    #
    #         load_fixtures(db)
    #
    #         db.session.commit()
    #         click.echo("Fixtures (re)loaded")

    # @click.command("add-manifest")
    # @click.option('--manifest-url', required=True)
    # @click.option('--doc-id', required=True)
    # def db_add_manifest(manifest_url, doc_id):
    #     """
    #     Fill the image & image_url tables with every image in the given manifest
    #     """
    #     manifest_data = urlopen(manifest_url).read()
    #     data = json_loads(manifest_data)
    #
    #     if data['@context'] == "https://iiif.io/api/presentation/3/context.json":
    #         print('IIIF Presentation v3 detected')
    #
    #         with app.app_context():
    #             from app import db
    #
    #             for canvas_idx, canvas in enumerate(data["items"]):
    #                 for img_idx, anno_page in enumerate(canvas["items"]):
    #                     image_url = anno_page["items"][0]["body"]["id"]
    #
    #                     new_image = Image(
    #                         manifest_url=manifest_url,
    #                         canvas_idx=canvas_idx,
    #                         img_idx=img_idx,
    #                         doc_id=doc_id
    #                     )
    #                     new_image_url = ImageUrl(
    #                         manifest_url=manifest_url,
    #                         canvas_idx=canvas_idx,
    #                         img_idx=img_idx,
    #                         img_url=image_url
    #                     )
    #
    #                     db.session.add(new_image)
    #                     db.session.add(new_image_url)
    #                     db.session.flush()
    #                     print('Adding new image:', new_image.serialize())
    #                     print('Adding new image_url:', new_image_url.serialize())
    #
    #             db.session.commit()
    #
    #     elif data['@context'] == "https://iiif.io/api/presentation/2/context.json":
    #         print('IIIF Presentation v2 detected')
    #         with app.app_context():
    #             from app import db
    #
    #             for canvas_idx, canvas in enumerate(data["sequences"][0]["canvases"]):
    #                 for img_idx, image in enumerate(canvas["images"]):
    #                     image_url = image["resource"]["@id"]
    #
    #                     new_image = Image(
    #                         manifest_url=manifest_url,
    #                         canvas_idx=canvas_idx,
    #                         img_idx=img_idx,
    #                         doc_id=doc_id
    #                     )
    #                     new_image_url = ImageUrl(
    #                         manifest_url=manifest_url,
    #                         canvas_idx=canvas_idx,
    #                         img_idx=img_idx,
    #                         img_url=image_url
    #                     )
    #
    #                     db.session.add(new_image)
    #                     db.session.add(new_image_url)
    #                     db.session.flush()
    #                     print('Adding new image:')
    #                     pprint.pprint(new_image.serialize())
    #                     print('Adding new image_url:')
    #                     pprint.pprint(new_image_url.serialize())
    #
    #             db.session.commit()
    #     else:
    #         print('@context not supported:', data['@context'])
    #         return

    # @click.command("run")
    # def run():
    #     """ Run the application in Debug Mode [Not Recommended on production]
    #     """
    #     app.run()

    # -------------------------------------------------------------
    # Enregistrement des commandes
    # -------------------------------------------------------------
    cli.add_command(db_create)
    cli.add_command(db_recreate)
    cli.add_command(db_show)
    cli.add_command(es_create_index)
    cli.add_command(es_index)
    cli.add_command(es_status)
    cli.add_command(es_search)
    cli.add_command(import_validations_cmd)
    # cli.add_command(db_add_manifest)
    # cli.add_command(db_load_fixtures)
    # cli.add_command(run)

    return cli
