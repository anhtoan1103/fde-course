"""Seed and load the durable synthetic CV catalog."""

from zipfile import ZipFile


def load_catalog(dsn, fixtures, sources, pdf_archive):
    import psycopg
    from psycopg.types.json import Jsonb

    with ZipFile(pdf_archive) as sample_pdfs, psycopg.connect(dsn, connect_timeout=5) as connection:
        with connection.cursor() as query:
            query.execute("SELECT pg_advisory_xact_lock(614, 10)")
            query.execute("""
                CREATE TABLE IF NOT EXISTS demo_cv (
                    id text PRIMARY KEY,
                    document jsonb NOT NULL,
                    pdf bytea NOT NULL
                )
            """)
            query.execute("""
                CREATE TABLE IF NOT EXISTS demo_cv_source (
                    cv_id text NOT NULL REFERENCES demo_cv(id),
                    source text NOT NULL,
                    display_order integer NOT NULL,
                    PRIMARY KEY (cv_id, source)
                )
            """)
            query.execute("""
                CREATE TABLE IF NOT EXISTS demo_cv_upload_history (
                    tenant text NOT NULL,
                    pod text NOT NULL,
                    role text NOT NULL,
                    fingerprint text NOT NULL,
                    PRIMARY KEY (tenant, pod, role, fingerprint)
                )
            """)
            first_source = {}
            for identifier, source in sources:
                first_source.setdefault(identifier, source)
            query.executemany(
                """INSERT INTO demo_cv (id, document, pdf) VALUES (%s, %s, %s)
                   ON CONFLICT (id) DO UPDATE SET document = EXCLUDED.document, pdf = EXCLUDED.pdf
                   WHERE demo_cv.document IS DISTINCT FROM EXCLUDED.document OR demo_cv.pdf IS DISTINCT FROM EXCLUDED.pdf""",
                [(identifier, Jsonb(document),
                  sample_pdfs.read(f"{document['tenant']}/{first_source[identifier]}/{identifier}.pdf"))
                 for identifier, document in fixtures.items()],
            )
            query.executemany(
                """
                INSERT INTO demo_cv_source (cv_id, source, display_order)
                VALUES (%s, %s, %s) ON CONFLICT (cv_id, source) DO NOTHING
                """,
                [(identifier, source, position) for position, (identifier, source) in enumerate(sources)],
            )
            query.execute("SELECT id, document FROM demo_cv")
            catalog = dict(query.fetchall())
            query.execute("SELECT cv_id, source FROM demo_cv_source ORDER BY display_order, cv_id, source")
            return catalog, query.fetchall()


def remember_uploads(dsn, scope, fingerprints):
    import psycopg

    with psycopg.connect(dsn, connect_timeout=3) as connection:
        inserted = connection.execute("""
            INSERT INTO demo_cv_upload_history (tenant, pod, role, fingerprint)
            SELECT %s, %s, %s, fingerprint
            FROM unnest(%s::text[]) AS uploads(fingerprint)
            ON CONFLICT DO NOTHING
            RETURNING fingerprint
        """, (*scope, list(fingerprints)))
        return set(fingerprints) - {row[0] for row in inserted}
