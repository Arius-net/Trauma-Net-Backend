"""Bootstrap idempotente de las tres bases de datos (PostgreSQL, MongoDB, Neo4j).

Verifica si cada motor ya cuenta con esquemas/datos iniciales y, únicamente cuando faltan,
ejecuta la inicialización correspondiente sin destruir datos existentes.

Uso:
  python database/bootstrap_all.py
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DB_DIR))
from common import mongo_db, neo4j_driver, pg_connect  # noqa: E402


def _split_sql_statements(sql_text: str) -> list[str]:
    """Divide un script SQL en sentencias respetando comillas simples y comentarios."""
    statements: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(sql_text)
    in_single_quote = False

    while i < n:
        ch = sql_text[i]
        nxt = sql_text[i + 1] if i + 1 < n else ""

        if in_single_quote:
            buf.append(ch)
            if ch == "'":
                if nxt == "'":
                    buf.append(nxt)
                    i += 2
                    continue
                in_single_quote = False
            i += 1
            continue

        if ch == "'":
            in_single_quote = True
            buf.append(ch)
            i += 1
            continue

        if ch == "-" and nxt == "-":
            i += 2
            while i < n and sql_text[i] != "\n":
                i += 1
            continue

        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (sql_text[i] == "*" and sql_text[i + 1] == "/"):
                i += 1
            i += 2
            continue

        if ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
            i += 1
            continue

        buf.append(ch)
        i += 1

    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def _run_sql_file(cur, path: Path) -> None:
    sql_text = path.read_text(encoding="utf-8")
    for stmt in _split_sql_statements(sql_text):
        cur.execute(stmt)


def bootstrap_postgres() -> None:
    schema_file = DB_DIR / "relational" / "01_schema.sql"
    seed_file = DB_DIR / "relational" / "02_seed.sql"

    with pg_connect() as conn:
        cur = conn.cursor()
        try:
            cur.execute("SELECT to_regclass('public.hospitales')")
            table_exists = cur.fetchone()[0] is not None

            if not table_exists:
                _run_sql_file(cur, schema_file)
                conn.commit()
                print("[pg] esquema creado desde database/relational/01_schema.sql")

            cur.execute("SELECT count(*) FROM hospitales")
            hosp_count = int(cur.fetchone()[0])

            if hosp_count == 0:
                _run_sql_file(cur, seed_file)
                conn.commit()
                print("[pg] semilla inicial cargada desde database/relational/02_seed.sql")
            else:
                print(f"[pg] ya inicializado ({hosp_count} hospitales); sin cambios")
        finally:
            cur.close()


def bootstrap_mongo() -> int:
    client, db = mongo_db()
    try:
        has_collection = "fraps" in db.list_collection_names()
        doc_count = db["fraps"].count_documents({}) if has_collection else 0
    finally:
        client.close()

    if has_collection and doc_count > 0:
        print(f"[mongo] colección 'fraps' ya inicializada ({doc_count} documentos); sin cambios")
        return 0

    script = DB_DIR / "document" / "init_fraps.py"
    res = subprocess.run([sys.executable, str(script)], check=False)
    return res.returncode


def bootstrap_neo4j() -> int:
    constraints_file = DB_DIR / "graph" / "01_constraints.cypher"
    statements = [
        s.strip()
        for s in constraints_file.read_text(encoding="utf-8").split(";")
        if s.strip()
    ]

    driver = neo4j_driver()
    try:
        with driver.session() as session:
            for stmt in statements:
                session.run(stmt).consume()
            h_count = int(session.run("MATCH (h:Hospital) RETURN count(h) AS n").single()["n"])
            e_count = int(
                session.run("MATCH ()-[c:CONECTADO_CON]->() RETURN count(c) AS n").single()["n"]
            )
    finally:
        driver.close()

    if h_count > 0 and e_count > 0:
        print(f"[neo4j] grafo ya inicializado ({h_count} hospitales, {e_count} aristas); sin cambios")
        return 0

    script = DB_DIR / "graph" / "init_graph.py"
    res = subprocess.run([sys.executable, str(script)], check=False)
    return res.returncode


def main() -> int:
    bootstrap_postgres()
    rc_mongo = bootstrap_mongo()
    if rc_mongo != 0:
        return rc_mongo
    rc_neo4j = bootstrap_neo4j()
    if rc_neo4j != 0:
        return rc_neo4j
    print("[bootstrap] verificación/inicialización idempotente completada")
    return 0


if __name__ == "__main__":
    sys.exit(main())
