"""Configuración centralizada leída exclusivamente desde variables de entorno / .env."""
from __future__ import annotations

import logging
import os
import secrets
import ssl
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse, urlunparse

ROOT_DIR = Path(__file__).resolve().parents[3]
logger = logging.getLogger("traumanet.config")
_EPHEMERAL_JWT_KEY: str | None = None


def _load_dotenv() -> None:
    env_file = ROOT_DIR / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


def _optional_env(name: str) -> str | None:
    _load_dotenv()
    val = os.environ.get(name, "").strip()
    return val or None


def _require_env(name: str, default: str | None = None) -> str:
    _load_dotenv()
    val = os.environ.get(name, default)
    if val is None or val == "":
        raise RuntimeError(f"Falta la variable de entorno requerida: {name} (ver .env.example)")
    return val


def _resolve_jwt_secret() -> str:
    global _EPHEMERAL_JWT_KEY
    _load_dotenv()
    val = os.environ.get("JWT_SECRET_KEY", "").strip()
    if val:
        return val
    if _EPHEMERAL_JWT_KEY is None:
        _EPHEMERAL_JWT_KEY = secrets.token_urlsafe(32)
        logger.warning(
            "JWT_SECRET_KEY no está definido en .env; usando clave efímera en memoria para esta sesión. "
            "Agregue JWT_SECRET_KEY en .env para persistir tokens entre reinicios."
        )
    return _EPHEMERAL_JWT_KEY


def parse_database_url(database_url: str) -> dict[str, str | int | None]:
    """Parsea DATABASE_URL (postgresql:// o postgres://) a parámetros compatibles con pg8000."""
    parsed = urlparse(database_url)
    if parsed.scheme not in ("postgresql", "postgres", "postgresql+pg8000"):
        raise RuntimeError(
            f"Esquema no soportado en DATABASE_URL: '{parsed.scheme}' (use postgresql:// o postgres://)"
        )
    if not parsed.hostname:
        raise RuntimeError("DATABASE_URL no contiene un host válido.")
    db_name = unquote(parsed.path.lstrip("/"))
    if not db_name:
        raise RuntimeError("DATABASE_URL no contiene el nombre de la base de datos.")
    qs = parse_qs(parsed.query)
    sslmode = qs.get("sslmode", [None])[0]
    return {
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "database": db_name,
        "user": unquote(parsed.username or ""),
        "password": unquote(parsed.password or ""),
        "sslmode": sslmode.lower() if sslmode else None,
    }


def build_pg_ssl_context(sslmode: str | None) -> ssl.SSLContext | None:
    """Construye SSLContext para pg8000 acorde al sslmode de PostgreSQL en la nube."""
    if not sslmode or sslmode == "disable":
        return None
    ctx = ssl.create_default_context()
    if sslmode in ("allow", "prefer", "require"):
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    elif sslmode == "verify-ca":
        ctx.check_hostname = False
    return ctx


def _extract_mongo_db_from_uri(mongo_uri: str) -> str | None:
    path = urlparse(mongo_uri).path.lstrip("/")
    if not path:
        return None
    db_name = unquote(path.split("/", 1)[0]).strip()
    return db_name or None


def _parse_neo4j_uri(raw_uri: str) -> tuple[str, str | None, str | None, str, int]:
    """Valida NEO4J_URI (bolt://, neo4j://, neo4j+s://, etc.) y extrae credenciales si vienen embebidas."""
    parsed = urlparse(raw_uri)
    allowed = ("bolt", "bolt+s", "bolt+ssc", "neo4j", "neo4j+s", "neo4j+ssc")
    if parsed.scheme not in allowed or not parsed.hostname:
        raise RuntimeError(
            f"NEO4J_URI inválido: '{raw_uri}' (esquemas válidos: {', '.join(allowed)})"
        )
    embedded_user = unquote(parsed.username) if parsed.username else None
    embedded_pass = unquote(parsed.password) if parsed.password else None
    host = parsed.hostname
    port = parsed.port or 7687
    if embedded_user is not None or embedded_pass is not None:
        netloc = f"{host}:{parsed.port}" if parsed.port else host
        clean_uri = urlunparse(
            (parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment)
        )
    else:
        clean_uri = raw_uri
    return clean_uri, embedded_user, embedded_pass, host, port


@dataclass(frozen=True)
class Settings:
    postgres_host: str
    postgres_port: int
    postgres_db: str
    postgres_user: str
    postgres_password: str

    mongo_host: str
    mongo_port: int
    mongo_user: str
    mongo_password: str
    mongo_db: str

    neo4j_host: str
    neo4j_bolt_port: int
    neo4j_user: str
    neo4j_password: str

    reserva_ttl_min: int
    demora_penalty_factor: float

    jwt_secret_key: str
    jwt_algorithm: str
    jwt_expire_minutes: int
    frontend_url: str

    database_url: str | None = None
    postgres_sslmode: str | None = None
    mongo_uri: str | None = None
    neo4j_uri_override: str | None = None

    @property
    def neo4j_uri(self) -> str:
        if self.neo4j_uri_override:
            return self.neo4j_uri_override
        return f"bolt://{self.neo4j_host}:{self.neo4j_bolt_port}"

    @property
    def cors_origins(self) -> list[str]:
        origins: list[str] = []
        for raw_origin in self.frontend_url.split(","):
            origin = raw_origin.strip().rstrip("/")
            if origin and origin not in origins:
                origins.append(origin)
        if not origins:
            return ["http://localhost:3000", "http://127.0.0.1:3000"]
        if "http://localhost:3000" in origins and "http://127.0.0.1:3000" not in origins:
            origins.append("http://127.0.0.1:3000")
        elif "http://127.0.0.1:3000" in origins and "http://localhost:3000" not in origins:
            origins.append("http://localhost:3000")
        return origins


def load_settings() -> Settings:
    database_url = _optional_env("DATABASE_URL")
    if database_url:
        pg_cfg = parse_database_url(database_url)
        postgres_host = str(pg_cfg["host"])
        postgres_port = int(pg_cfg["port"])
        postgres_db = str(pg_cfg["database"])
        postgres_user = str(pg_cfg["user"]) or _optional_env("POSTGRES_USER") or ""
        postgres_password = str(pg_cfg["password"]) or _optional_env("POSTGRES_PASSWORD") or ""
        postgres_sslmode = str(pg_cfg["sslmode"]) if pg_cfg["sslmode"] else _optional_env("POSTGRES_SSLMODE")
    else:
        postgres_host = _require_env("POSTGRES_HOST", "127.0.0.1")
        postgres_port = int(_require_env("POSTGRES_PORT", "5432"))
        postgres_db = _require_env("POSTGRES_DB")
        postgres_user = _require_env("POSTGRES_USER")
        postgres_password = _require_env("POSTGRES_PASSWORD")
        postgres_sslmode = _optional_env("POSTGRES_SSLMODE")

    mongo_uri = _optional_env("MONGO_URI")
    if mongo_uri:
        mongo_host = urlparse(mongo_uri).hostname or "127.0.0.1"
        mongo_port = urlparse(mongo_uri).port or 27017
        mongo_user = _optional_env("MONGO_USER") or ""
        mongo_password = _optional_env("MONGO_PASSWORD") or ""
        mongo_db = _optional_env("MONGO_DB") or _extract_mongo_db_from_uri(mongo_uri) or "traumanet"
    else:
        mongo_host = _require_env("MONGO_HOST", "127.0.0.1")
        mongo_port = int(_require_env("MONGO_PORT", "27017"))
        mongo_user = _require_env("MONGO_USER")
        mongo_password = _require_env("MONGO_PASSWORD")
        mongo_db = _require_env("MONGO_DB", "traumanet")

    raw_neo4j_uri = _optional_env("NEO4J_URI")
    if raw_neo4j_uri:
        neo4j_uri_override, emb_user, emb_pass, neo4j_host, neo4j_bolt_port = _parse_neo4j_uri(raw_neo4j_uri)
        neo4j_user = _optional_env("NEO4J_USER") or emb_user or "neo4j"
        neo4j_password = _optional_env("NEO4J_PASSWORD") or emb_pass or _require_env("NEO4J_PASSWORD")
    else:
        neo4j_uri_override = None
        neo4j_host = _require_env("NEO4J_HOST", "127.0.0.1")
        neo4j_bolt_port = int(_require_env("NEO4J_BOLT_PORT", "7687"))
        neo4j_user = _require_env("NEO4J_USER", "neo4j")
        neo4j_password = _require_env("NEO4J_PASSWORD")

    return Settings(
        postgres_host=postgres_host,
        postgres_port=postgres_port,
        postgres_db=postgres_db,
        postgres_user=postgres_user,
        postgres_password=postgres_password,
        mongo_host=mongo_host,
        mongo_port=mongo_port,
        mongo_user=mongo_user,
        mongo_password=mongo_password,
        mongo_db=mongo_db,
        neo4j_host=neo4j_host,
        neo4j_bolt_port=neo4j_bolt_port,
        neo4j_user=neo4j_user,
        neo4j_password=neo4j_password,
        reserva_ttl_min=int(_require_env("RESERVA_TTL_MIN", "15")),
        demora_penalty_factor=float(os.environ.get("DEMORA_PENALTY_FACTOR", "1.35")),
        jwt_secret_key=_resolve_jwt_secret(),
        jwt_algorithm=os.environ.get("JWT_ALGORITHM", "HS256"),
        jwt_expire_minutes=int(os.environ.get("JWT_EXPIRE_MINUTES", "120")),
        frontend_url=os.environ.get("FRONTEND_URL", "http://localhost:3000"),
        database_url=database_url,
        postgres_sslmode=postgres_sslmode,
        mongo_uri=mongo_uri,
        neo4j_uri_override=neo4j_uri_override,
    )
