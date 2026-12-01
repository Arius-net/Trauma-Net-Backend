"""Utilidades compartidas de los scripts de base de datos (sin secretos en el código)."""
import os
import ssl
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse, urlunparse

ROOT = Path(__file__).resolve().parents[1]


def load_env() -> None:
    """Carga <raíz>/.env sin sobrescribir variables ya definidas en el entorno."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


def optional_env(name: str) -> str | None:
    load_env()
    value = os.environ.get(name, "").strip()
    return value or None


def env(name: str, default: str | None = None) -> str:
    load_env()
    value = os.environ.get(name, default)
    if value is None or value == "":
        raise RuntimeError(f"Falta la variable de entorno {name} (ver .env.example)")
    return value


def _pg_ssl_context(sslmode: str | None) -> ssl.SSLContext | None:
    if not sslmode or sslmode == "disable":
        return None
    ctx = ssl.create_default_context()
    if sslmode in ("allow", "prefer", "require"):
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    elif sslmode == "verify-ca":
        ctx.check_hostname = False
    return ctx


@contextmanager
def pg_connect():
    """Conexión DB-API 2.0 a PostgreSQL vía pg8000 (soporta DATABASE_URL o POSTGRES_*)."""
    import pg8000.dbapi as pg

    database_url = optional_env("DATABASE_URL")
    if database_url:
        parsed = urlparse(database_url)
        if parsed.scheme not in ("postgresql", "postgres", "postgresql+pg8000") or not parsed.hostname:
            raise RuntimeError(f"DATABASE_URL inválido: '{database_url}'")
        qs = parse_qs(parsed.query)
        sslmode = (qs.get("sslmode", [None])[0] or optional_env("POSTGRES_SSLMODE") or "").lower() or None
        conn_kwargs = {
            "host": parsed.hostname,
            "port": parsed.port or 5432,
            "database": unquote(parsed.path.lstrip("/")),
            "user": unquote(parsed.username or "") or optional_env("POSTGRES_USER") or "",
            "password": unquote(parsed.password or "") or optional_env("POSTGRES_PASSWORD") or "",
        }
        ssl_context = _pg_ssl_context(sslmode)
        if ssl_context is not None:
            conn_kwargs["ssl_context"] = ssl_context
        conn = pg.connect(**conn_kwargs)
    else:
        conn_kwargs = {
            "host": env("POSTGRES_HOST", "127.0.0.1"),
            "port": int(env("POSTGRES_PORT", "5432")),
            "database": env("POSTGRES_DB"),
            "user": env("POSTGRES_USER"),
            "password": env("POSTGRES_PASSWORD"),
        }
        ssl_context = _pg_ssl_context((optional_env("POSTGRES_SSLMODE") or "").lower() or None)
        if ssl_context is not None:
            conn_kwargs["ssl_context"] = ssl_context
        conn = pg.connect(**conn_kwargs)
    try:
        yield conn
    finally:
        conn.close()


def mongo_db():
    """Cliente y BD de MongoDB (soporta MONGO_URI con mongodb:// o mongodb+srv://, o MONGO_*)."""
    from pymongo import MongoClient

    mongo_uri = optional_env("MONGO_URI")
    if mongo_uri:
        client = MongoClient(
            mongo_uri,
            tz_aware=True,
            serverSelectionTimeoutMS=5000,
        )
        uri_path = urlparse(mongo_uri).path.lstrip("/")
        uri_db = unquote(uri_path.split("/", 1)[0]).strip() if uri_path else ""
        db_name = optional_env("MONGO_DB") or uri_db or "traumanet"
        return client, client[db_name]

    client = MongoClient(
        host=env("MONGO_HOST", "127.0.0.1"),
        port=int(env("MONGO_PORT", "27017")),
        username=env("MONGO_USER"),
        password=env("MONGO_PASSWORD"),
        authSource="admin",
        tz_aware=True,
        serverSelectionTimeoutMS=5000,
    )
    return client, client[env("MONGO_DB", "traumanet")]


def neo4j_driver():
    """Driver de Neo4j (soporta NEO4J_URI con bolt://, neo4j:// o neo4j+s://, o NEO4J_HOST/PORT)."""
    from neo4j import GraphDatabase

    raw_uri = optional_env("NEO4J_URI")
    if raw_uri:
        parsed = urlparse(raw_uri)
        emb_user = unquote(parsed.username) if parsed.username else None
        emb_pass = unquote(parsed.password) if parsed.password else None
        if emb_user is not None or emb_pass is not None:
            netloc = f"{parsed.hostname}:{parsed.port}" if parsed.port else (parsed.hostname or "")
            uri = urlunparse(
                (parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment)
            )
        else:
            uri = raw_uri
        user = optional_env("NEO4J_USER") or emb_user or "neo4j"
        password = optional_env("NEO4J_PASSWORD") or emb_pass or env("NEO4J_PASSWORD")
        return GraphDatabase.driver(uri, auth=(user, password))

    uri = f"bolt://{env('NEO4J_HOST', '127.0.0.1')}:{env('NEO4J_BOLT_PORT', '7687')}"
    return GraphDatabase.driver(uri, auth=(env("NEO4J_USER", "neo4j"), env("NEO4J_PASSWORD")))
