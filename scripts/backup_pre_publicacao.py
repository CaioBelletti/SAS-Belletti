"""Validate a pre-migration PostgreSQL copy on the same private Railway server."""
import argparse
import os
import subprocess
import tempfile
from datetime import datetime, timezone

import psycopg2
from psycopg2 import sql
from psycopg2.extensions import parse_dsn


def table_counts(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")
        tables = [row[0] for row in cursor.fetchall()]
        counts = {}
        for table in tables:
            cursor.execute(sql.SQL("SELECT count(*) FROM public.{}").format(sql.Identifier(table)))
            counts[table] = cursor.fetchone()[0]
        return counts


def backup(database_url):
    settings = parse_dsn(database_url)
    client_env = dict(os.environ)
    client_env.pop("DATABASE_URL", None)
    for key, value in settings.items():
        client_env[f"PG{key.upper()}"] = value
    client_env["PGDATABASE"] = settings["dbname"]
    client_env["PGCONNECT_TIMEOUT"] = "10"
    binaries = "/usr/lib/postgresql/18/bin"
    name = datetime.now(timezone.utc).strftime("belletti_pre_publicacao_%Y%m%d_%H%M%S_%f")
    identifier = sql.Identifier(name)
    with tempfile.TemporaryDirectory(prefix="belletti-backup-") as folder:
        archive = os.path.join(folder, "dados.dump")
        with psycopg2.connect(database_url) as source:
            source.set_session(isolation_level="REPEATABLE READ", readonly=True)
            counts = table_counts(source)
            if not {"django_migrations", "catalogo_produto", "vendas_venda"} <= counts.keys():
                raise RuntimeError("O banco informado não tem as tabelas esperadas do SAS Belletti.")
            with source.cursor() as cursor:
                cursor.execute("SELECT pg_export_snapshot()")
                snapshot = cursor.fetchone()[0]
            subprocess.run(
                [f"{binaries}/pg_dump", "--format=custom", "--lock-wait-timeout=10s",
                 "--no-owner", "--no-privileges", "--snapshot", snapshot, "--file", archive],
                env=client_env, check=True, timeout=180,
            )
        admin = psycopg2.connect(database_url)
        try:
            admin.autocommit = True
            with admin.cursor() as cursor:
                cursor.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(identifier))
                try:
                    cursor.execute(sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(identifier))
                    restore_env = {**client_env, "PGDATABASE": name}
                    subprocess.run(
                        [f"{binaries}/pg_restore", "--single-transaction", "--exit-on-error",
                         "--no-owner", "--no-privileges", "--dbname", name, archive],
                        env=restore_env, check=True, timeout=180,
                    )
                    restored = psycopg2.connect(database_url, dbname=name)
                    try:
                        if table_counts(restored) != counts:
                            raise RuntimeError("As contagens da restauração divergem do snapshot.")
                    finally:
                        restored.close()
                    cursor.execute(sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS false").format(identifier))
                except Exception:
                    cursor.execute(sql.SQL("DROP DATABASE {}").format(identifier))
                    raise
        finally:
            admin.close()
    print(f"BACKUP_VALIDADO banco={name} tabelas={len(counts)} registros={sum(counts.values())}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rehearsal", action="store_true")
    args = parser.parse_args()
    in_production = os.getenv("RAILWAY_ENVIRONMENT_NAME") == "production"
    if args.rehearsal == in_production or os.getenv("BELLETTI_HOMOLOGACAO") == "1" and in_production:
        raise SystemExit("Ambiente incompatível com a operação de backup solicitada.")
    backup(os.environ["DATABASE_URL"])
