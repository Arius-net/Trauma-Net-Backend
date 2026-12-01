# Reporte Técnico Detallado — TraumaNet Backend & Persistencia

> **Versión analizada de la API:** `0.3.0`  
> **Ruta del proyecto:** `traumanet-backend/`  
> **Principio rector:** *"TraumaNet apoya la decisión; no decide ni sustituye el criterio clínico del regulador médico del CRUM."*  
> **Naturaleza de los datos:** 100 % sintéticos (sin PHI ni credenciales reales versionadas).

---

## 1. Resumen Ejecutivo

**TraumaNet** es un backend y sistema de persistencia **multiparadigma** (políglota) diseñado como **Sistema de Apoyo a la Decisión (DSS)** para dos decisiones críticas de emergencias médicas en el corredor carretero **Tuxtla Gutiérrez – San Cristóbal de Las Casas – Comitán de Domínguez** (Chiapas):

1. **Decisión 1 (Despacho inicial y reserva atómica):** Recibir una Hoja de Atención Prehospitalaria (**FRAP**) con alguno de 4 perfiles clínicos, evaluar en la red hospitalaria qué unidades cumplen con especialidades, equipo biomédico operativo y rutas viales transitables, cruzarlo contra la disponibilidad real en vivo y guardias médicas activas, y ejecutar una **reserva atómica temporal (TTL)** del recurso crítico (`cama_uci`, `quirofano` o `sala_choque`) evitando sobre-reservas por concurrencia.
2. **Decisión 2 (Derivación en cascada):** Ante la saturación de un hospital, proponer hospitales vecinos compatibles clínica y operativamente ordenados por viabilidad y tiempo estimado de arribo (ETA) con margen de incertidumbre.

Para lograrlo, el sistema combina **FastAPI** con tres motores de base de datos especializados:
- **PostgreSQL 16.6** (Relacional / ACID): inventario en vivo, guardias, usuarios/autenticación, traslados y reservas atómicas.
- **MongoDB 7.0.15** (Documental): documentos clínicos FRAP polimórficos validados con `$jsonSchema` estricto.
- **Neo4j 5.26.0 Community** (Grafo): protocolos de trauma, capacidades clínicas estructurales y topología vial del corredor.

---

## 2. Arquitectura General y Stack Tecnológico

### 2.1 Stack Tecnológico

| Capa | Tecnología | Versión / Driver | Rol en el sistema |
| :--- | :--- | :--- | :--- |
| **API Web** | FastAPI + Uvicorn | `fastapi>=0.115,<1`, `uvicorn[standard]>=0.32,<1` | Endpoints REST `/api/v1`, OpenAPI (`/docs`), CORS, DI |
| **Validación** | Pydantic v2 | `pydantic>=2.9,<3` | Esquemas estrictos (`extra="forbid"`), validadores cruzados |
| **Autenticación** | PyJWT + `hashlib` PBKDF2 | `PyJWT>=2.9,<3` | JWT Bearer (`HS256`), contraseñas `PBKDF2-SHA256` (260k iter.) |
| **BD Relacional** | PostgreSQL | Imagen `16.6` · Driver `pg8000>=1.31,<2` | Fuente de verdad ACID (`pg8000` es Python puro, evita bloqueo DLL en Windows) |
| **BD Documental** | MongoDB | Imagen `7.0.15` · Driver `pymongo>=4.9,<5` | Colección `fraps` con validación `$jsonSchema` estricta |
| **BD de Grafo** | Neo4j Community | Imagen `5.26.0-community` · Driver `neo4j>=5.26,<6` | Red hospitalaria, protocolos, equipos y rutas (56 aristas) |
| **Testing** | Pytest + HTTPX | `pytest>=8.3,<9`, `httpx>=0.27,<1` | Suite de 15 pruebas (conectividad, JWT, integridad, concurrencia, fallo parcial y E2E) |
| **Orquestación local** | Docker Compose | `docker-compose.yml` (`name: traumanet`) | Despliegue local de los 3 motores en `127.0.0.1` con healthchecks |

### 2.2 Diagrama de Arquitectura por Capas

```mermaid
flowchart TD
    Client["Cliente / Frontend (CORS: localhost:3000)"] -->|HTTP REST + Authorization: Bearer JWT| Routers

    subgraph FastAPI ["Backend FastAPI (backend/app)"]
        Routers["Routers (/api/v1)<br/>health · auth · dispatch · network · capacity · expedientes"]
        Schemas["Schemas (Pydantic v2)<br/>Validación estricta + 4 perfiles FRAP"]
        Core["Core<br/>config · auth (JWT/PBKDF2) · database · dependencies · exceptions"]
        Services["Services (Orquestación y reglas de negocio)<br/>Auth · Dispatch · Network · Capacity · Expediente"]
        RepoPG["RelationalRepository<br/>(SQL parametrizado + FOR UPDATE)"]
        RepoMongo["DocumentRepository<br/>(CRUD FRAP + $jsonSchema)"]
        RepoNeo["GraphRepository<br/>(Cypher parametrizado + rutas)"]

        Routers --> Schemas
        Routers --> Core
        Routers --> Services
        Services --> RepoPG
        Services --> RepoMongo
        Services --> RepoNeo
    end

    RepoPG -->|pg8000 :5432| PG[("PostgreSQL 16.6<br/>Hospitales, Usuarios, Recursos,<br/>Guardias, Traslados, Reservas")]
    RepoMongo -->|pymongo :27017| Mongo[("MongoDB 7.0.15<br/>Colección fraps<br/>(4 perfiles clínicos)")]
    RepoNeo -->|Bolt :7687| Neo[("Neo4j 5.26.0<br/>Protocolos, Especialidades,<br/>Equipos y 56 rutas viales")]
```

---

## 3. Inventario Completo de Archivos del Repositorio

El repositorio contiene un directorio principal `traumanet-backend/` organizado en infraestructura raíz, capa de persistencia (`database/`), aplicación (`backend/`) y pruebas (`tests/`).

### 3.1 Raíz (`traumanet-backend/`)

| Archivo | Propósito |
| :--- | :--- |
| `README.md` | Guía de arranque rápido desde cero, ejecución de la API REST y restauración de semilla. |
| `docker-compose.yml` | Define los 3 contenedores (`postgres`, `mongo`, `neo4j`), volúmenes persistentes, healthchecks y límites de memoria. |
| `.env.example` | Plantilla de variables de entorno (versiones Docker, credenciales de las 3 BDs, `RESERVA_TTL_MIN`, configuración JWT y `FRONTEND_URL`). |
| `.gitignore` | Excluye `.env*`, cachés de Python, entornos virtuales (`.venv/`, `venv/`), `.pytest_cache/` y archivos de IDE/SO. |
| `pytest.ini` | Configura `testpaths = tests`, `pythonpath = . backend` y salida detallada (`-v --tb=short`). |
| `requirements.txt` | Dependencias Python completas del proyecto (API, drivers de BD y pruebas). |

### 3.2 Capa de Bases de Datos (`traumanet-backend/database/`)

| Archivo | Propósito |
| :--- | :--- |
| `database/README.md` | Documentación de inicialización, consistencia entre bases y escenarios sembrados. |
| `database/requirements.txt` | Dependencias mínimas de drivers (`pg8000`, `pymongo`, `neo4j`). |
| `database/common.py` | Carga `.env` desde la raíz y expone fábricas de conexión (`pg_connect`, `mongo_db`, `neo4j_driver`). |
| `database/reset_seed.py` | Restaura las 3 bases al estado semilla limpio: trunca y recarga PostgreSQL (`02_seed.sql`), luego ejecuta `init_fraps.py` e `init_graph.py`. |
| `database/verify_stage_b.py` | Script de auditoría con **19 verificaciones** de población, integridad y consistencia cruzada entre PostgreSQL, MongoDB y Neo4j. |
| `database/relational/01_schema.sql` | DDL completo de PostgreSQL (7 tablas, `CHECK`, columna generada `disponibles`, índices parciales y documentación de reglas R1–R5). |
| `database/relational/02_seed.sql` | Semilla sintética de PostgreSQL (8 hospitales, 11 usuarios con hashes PBKDF2, 24 recursos, 12 ambulancias, 29 guardias, 2 traslados y 2 reservas). |
| `database/relational/apply_auth_migration.py` | Migración idempotente en vivo para agregar y poblar la columna `password_hash` en instancias PostgreSQL ya existentes. |
| `database/document/fraps_schema.json` | Especificación JSON Schema portable de la colección `fraps` y sus 4 perfiles clínicos polimórficos (`oneOf`). |
| `database/document/init_fraps.py` | Traduce `fraps_schema.json` a `$jsonSchema` de MongoDB, recrea `fraps` con validador estricto, crea 3 índices e inserta 8 FRAPs sintéticos. |
| `database/graph/01_constraints.cypher` | 4 restricciones de unicidad idempotentes en Neo4j (`Hospital`, `Especialidad`, `EquipoBiomedico`, `ProtocoloTrauma`). |
| `database/graph/init_graph.py` | Lee los 8 hospitales desde PostgreSQL, aplica constraints y carga con `MERGE` nodos, capacidades, requisitos de protocolos y 56 aristas `CONECTADO_CON`. |

### 3.3 Backend FastAPI (`traumanet-backend/backend/`)

| Archivo | Propósito |
| :--- | :--- |
| `backend/README.md` | Documentación del módulo FastAPI y resumen de endpoints. |
| `backend/requirements.txt` | Dependencias Python del backend (idéntico al raíz). |
| `backend/app/main.py` | Factoría `create_app()`, ciclo de vida `lifespan`, middleware CORS, manejadores globales de excepciones y montaje de 6 routers bajo `/api/v1`. |
| `backend/app/core/config.py` | `Settings` (dataclass inmutable) cargado desde `.env`; incluye generación de clave JWT efímera con advertencia si falta `JWT_SECRET_KEY`. |
| `backend/app/core/auth.py` | Hashing/verificación `PBKDF2-SHA256`, creación/decodificación de tokens JWT, extracción `HTTPBearer` y dependencia `require_roles(...)`. |
| `backend/app/core/database.py` | `DatabaseClients`: administra singletons de `MongoClient` y `neo4j.Driver`, y abre conexiones dedicadas `pg8000` por operación. |
| `backend/app/core/dependencies.py` | `ServiceContainer` (inyección de dependencias de repositorios y servicios) y proveedores `get_*_service` para FastAPI. |
| `backend/app/core/exceptions.py` | Jerarquía de excepciones de dominio (`TraumaNetError`, `NotFoundError`, `DocumentValidationError`, `CapacityConflictError`, `*UnavailableError`, `PartialWriteError`). |
| `backend/app/repositories/relational/relational_repo.py` | Todas las consultas SQL parametrizadas y transacciones ACID (bloqueo `FOR UPDATE`, expiración `SKIP LOCKED`, compensación, capacidad, usuarios, reservas). |
| `backend/app/repositories/document/document_repo.py` | Operaciones MongoDB sobre `fraps`: `ping`, `insert_frap`, `update_frap_status`, `get_frap_by_id`, `list_fraps`. |
| `backend/app/repositories/graph/graph_repo.py` | Consultas Cypher estáticas parametrizadas: protocolos, compatibilidad con `grupo_alternativa`, rutas directas y de 2 saltos, topología y actualización de tramos. |
| `backend/app/schemas/auth.py` | Contratos `LoginRequest`, `UserProfileResponse`, `TokenResponse`. |
| `backend/app/schemas/frap.py` | Contratos `FRAPCreate` y los 4 perfiles polimórficos con discriminador `tipo`, validadores de Glasgow, subtipo intoxicación/quemadura y coherencia incidente–protocolo. |
| `backend/app/schemas/dispatch.py` | Contratos `DispatchEvaluateRequest`, `DispatchEvaluateResponse`, `HospitalAsignado`, `HospitalCandidato`, `HospitalDescartado`, `ReservaConfirmada`, `IncertidumbreRuta`. |
| `backend/app/schemas/network.py` | Contratos `NetworkOverviewResponse`, `CascadeDerivationResponse`, `TramoUpdateRequest/Response`, `RecursoResumen`, `ConexionResumen`. |
| `backend/app/schemas/capacity.py` | Contratos `CapacityUpdateRequest`, `HospitalCapacityResponse`, `ReservaHospitalItem`, `ReservaActionResponse`, `ExpireReservationsResponse`. |
| `backend/app/schemas/expediente.py` | Contratos `ExpedienteFRAPResponse`, `TrasladoExpediente`, `ReservaExpediente`. |
| `backend/app/services/auth_service.py` | Autenticación contra `usuarios` en PostgreSQL y emisión de perfil/JWT. |
| `backend/app/services/dispatch_service.py` | Orquestador multiparadigma de la Decisión 1 (MongoDB → Neo4j → PostgreSQL → MongoDB) con manejo de concurrencia y política de fallos parciales. |
| `backend/app/services/network_service.py` | Vista integrada de red (Neo4j + PostgreSQL), derivación en cascada (Decisión 2) y actualización de estado vial de tramos. |
| `backend/app/services/capacity_service.py` | Consulta/actualización de capacidad, listado de reservas con restricción por hospital para `JEFE_URGENCIAS`, confirmación y expiración TTL. |
| `backend/app/services/expediente_service.py` | Consulta unificada de expediente FRAP (MongoDB) + traslado y reservas asociadas (PostgreSQL). |
| `backend/app/routers/{health,auth,dispatch,network,capacity,expedientes}.py` | Exposición HTTP de los 14 endpoints REST con documentación OpenAPI y control de acceso por rol. |

### 3.4 Suite de Pruebas (`traumanet-backend/tests/`)

| Archivo | Propósito |
| :--- | :--- |
| `tests/conftest.py` | Fixtures `app`, `client`, `container`, `auth_headers` (JWT reales), `cleanup_registry` (limpieza y restauración de contadores en PG y Mongo) y `make_frap_payload`. |
| `tests/test_01_connectivity.py` | 4 pruebas: pings directos, `GET /health`, login JWT + `/auth/me` para 3 roles, y rechazo de credenciales inválidas / header legacy / permisos de rol y hospital. |
| `tests/test_02_model_integrity.py` | 5 pruebas: `CHECK` de disponibles negativos, expiración TTL, rechazo de FRAPs inválidos (Mongo + API), aceptación de los 4 perfiles, y desvío automático ante bloqueo vial en Neo4j. |
| `tests/test_03_concurrency.py` | 2 pruebas concurrentes con `ThreadPoolExecutor` + `Barrier(2)` compitiendo por la última cama UCI de HOSP-02 (modo estricto y derivación automática). |
| `tests/test_04_partial_write.py` | 2 pruebas de inyección de fallos mediante proxies: fallo de PostgreSQL durante reserva (`sin_asignacion`) y fallo de MongoDB post-reserva (compensación síncrona en PostgreSQL). |
| `tests/test_05_e2e_decision1.py` | 2 pruebas E2E: flujo completo TCE desde Comitán (descarte de HOSP-02 por neurocirugía ausente, asignación a HOSP-01, expediente unificado, listado y confirmación de reserva) y endpoints de red/cascada/capacidad. |

---

## 4. Infraestructura y Configuración

### 4.1 Docker Compose (`docker-compose.yml`)

- **Seguridad de red:** Todos los puertos se publican únicamente en loopback (`127.0.0.1`):
  - PostgreSQL: `127.0.0.1:5432` (límite RAM `512m`, volumen `pg_data`, monta `./database/relational` en `/docker-entrypoint-initdb.d:ro`).
  - MongoDB: `127.0.0.1:27017` (límite RAM `512m`, volumen `mongo_data`).
  - Neo4j: `127.0.0.1:7474` (HTTP) y `127.0.0.1:7687` (Bolt) (límite RAM `1g`, heap `256m–512m`, pagecache `128m`, volumen `neo4j_data`).
- **Healthchecks:** `pg_isready`, `mongosh ping`, `cypher-shell 'RETURN 1'` (permite `docker compose up -d --wait`).
- **Secretos obligatorios:** Falla explícitamente si faltan `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `MONGO_USER`, `MONGO_PASSWORD` o `NEO4J_PASSWORD` (mínimo 8 caracteres).

### 4.2 Variables de Entorno (`core/config.py` y `.env.example`)

- **Bases de datos:** `POSTGRES_*`, `MONGO_*`, `NEO4J_*` (todas obligatorias salvo hosts/puertos y `MONGO_DB=traumanet`, `NEO4J_USER=neo4j`).
- **Reglas operativas:**
  - `RESERVA_TTL_MIN=15` (tiempo de vida por defecto de una reserva temporal).
  - `DEMORA_PENALTY_FACTOR=1.35` (multiplicador de ETA cuando un tramo está en `demora`, configurable vía env aunque no listado en `.env.example`).
- **Seguridad y CORS:**
  - `JWT_SECRET_KEY`: si no se define, genera una clave efímera `secrets.token_urlsafe(32)` en memoria con un `WARNING` (los tokens se invalidan al reiniciar).
  - `JWT_ALGORITHM=HS256`, `JWT_EXPIRE_MINUTES=120`.
  - `FRONTEND_URL=http://localhost:3000` (admite lista separada por comas; agrega automáticamente `http://127.0.0.1:3000` si incluye `http://localhost:3000`).

---

## 5. Capa de Bases de Datos Multiparadigma

### 5.1 PostgreSQL 16.6 (Modelo Relacional / ACID)

#### Esquema de Tablas (`01_schema.sql`)

| Tabla | Clave Primaria | Restricciones e Índices Clave | Función |
| :--- | :--- | :--- | :--- |
| `hospitales` | `hospital_id` (INT) | `clave UNIQUE`, `nivel_atencion IN (2,3)`, rangos lat/lon, `sync_estado IN ('synced','sync_pending')` | Fuente de verdad de los hospitales (replicados a Neo4j). |
| `usuarios` | `usuario_id` (INT) | `nombre_usuario UNIQUE`, `rol IN ('crum','paramedico','jefe_urgencias')`, `CHECK ((rol = 'jefe_urgencias') = (hospital_id IS NOT NULL))` | Cuentas autenticables con `password_hash` (`PBKDF2-SHA256`). |
| `recursos_hospitalarios` | `recurso_id` (INT) | `UNIQUE (hospital_id, tipo_recurso)`, `disponibles` **columna generada** `(total - ocupados - reservados) STORED`, `CONSTRAINT ck_disponibles_no_negativos CHECK (disponibles >= 0)` | Inventario en vivo de `cama_uci`, `quirofano` y `sala_choque`; `actualizado_en` alimenta `data_vintage`. |
| `ambulancias` | `ambulancia_id` (INT) | `clave UNIQUE`, `tipo IN ('basica','avanzada')`, `estado IN ('disponible','en_servicio','fuera_servicio')` | Flota de 12 unidades asignadas a hospitales base. |
| `personal_guardia` | `personal_id` (INT) | `CHECK (turno_fin > turno_inicio)`, índice `ix_guardia_hosp_esp_turno` | Presencia en turno actual por hospital y `especialidad_codigo` (referencia lógica a Neo4j). |
| `traslados` | `traslado_id` (UUID) | Índice único parcial `ux_traslado_frap_vigente ON (frap_id) WHERE estado <> 'cancelado'`, `ix_traslados_destino_estado`, `eta_min > 0` | Registro transaccional del traslado ligado lógicamente a `frap_id` (`CHAR(24)` de MongoDB). |
| `reservas_recurso` | `reserva_id` (UUID) | `CHECK ((estado IN ('activa','confirmada')) = (cerrada_en IS NULL))`, índice único parcial `ux_reserva_viva_por_traslado_recurso`, índice `ix_reservas_expiracion` | Reservas temporales con TTL (`activa`, `confirmada`, `consumida`, `liberada`, `expirada`). |

#### Reglas Transaccionales Implementadas

- **R1 (Reservar — `reserve_resource_atomic`):** Expira vencidas de forma perezosa, bloquea la fila del recurso con `SELECT ... FOR UPDATE`, verifica `disponibles >= cantidad`, incrementa `reservados`, inserta `traslados` (`reservado`) y `reservas_recurso` (`activa`, `expira_en = now() + ttl`) en una sola transacción ACID.
- **R2 (Expirar — `_expire_overdue_in_conn`):** Ejecuta `SELECT ... WHERE estado='activa' AND expira_en < now() FOR UPDATE SKIP LOCKED`, marca reservas como `expirada` con `cerrada_en = now()`, decrementa `reservados` y cancela traslados que queden sin reservas vivas. Se dispara tanto de forma perezosa al leer capacidad/reservar como manualmente vía endpoint.
- **R3 (Confirmar — `confirm_reservation`):** Pasa una reserva `activa` a `confirmada` y el traslado a `confirmado` (ya no expira por TTL).
- **R5 (Actualizar capacidad — `update_hospital_capacity`):** Permite modificar `total` y `ocupados`; si `total - ocupados - reservados < 0`, el `CHECK` de PostgreSQL (`SQLSTATE 23514`) aborta la operación y la API responde `HTTP 409`.
- **Compensación síncrona (`compensate_release_reservation`):** Si falla la actualización final en MongoDB después de reservar en PostgreSQL, marca la reserva como `liberada`, decrementa `reservados` y cancela el traslado.

#### Escenarios Sembrados (`02_seed.sql`)

| Hospital | Clave | Municipio (Zona) | Nivel | UCI (Disp/Tot) | Quirófano (Disp/Tot) | Sala Choque (Disp/Tot) | Nota de escenario |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| 1 | `HOSP-01` | Tuxtla Gutiérrez (`tuxtla`) | 3 | 3 / 12 | 1 / 4 (1 res.) | 2 / 3 | Hospital resolutivo completo (único con `UNIDAD_QUEMADOS` y `CIRUGIA_PLASTICA`). |
| 2 | `HOSP-02` | Tuxtla Gutiérrez (`tuxtla`) | 3 | **1 / 8** (1 res.) | 2 / 3 | 1 / 2 | **1 cama UCI libre** (prueba de concurrencia) y **Neurocirugía ausente en guardia** (`presente = FALSE`). |
| 3 | `HOSP-03` | Tuxtla Gutiérrez (`tuxtla`) | 2 | 2 / 6 | 1 / 2 | 2 / 2 | Cuenta con `HEMODINAMIA` y `TOXICOLOGIA`. |
| 4 | `HOSP-04` | Tuxtla Gutiérrez (`tuxtla`) | 2 | **0 / 4** | **0 / 2** | 1 / 1 | **Saturado** en UCI y Quirófano. |
| 5 | `HOSP-05` | San Cristóbal (`san_cristobal`) | 2 | 2 / 5 | 2 / 2 | 1 / 2 | Referente en Altos de Chiapas. |
| 6 | `HOSP-06` | San Cristóbal (`san_cristobal`) | 2 | 1 / 2 | **0 / 1** | 1 / 1 | Sin TAC ni Medicina Crítica. |
| 7 | `HOSP-07` | Comitán (`comitan`) | 2 | 1 / 3 | 2 / 2 | 1 / 1 | Cuenta con TAC y Quirófano de trauma, sin Medicina Crítica. |
| 8 | `HOSP-08` | Comitán (`comitan`) | 2 | 2 / 2 | 1 / 1 | 1 / 1 | Nivel básico del corredor (sin Cirugía de Trauma ni TAC). |

> **Usuarios semilla (11):** `crum_sintetico_01` (`crum`), `paramedico_sint_01` y `paramedico_sint_02` (`paramedico`), y `jefe_urg_h1` … `jefe_urg_h8` (`jefe_urgencias`, ligados a sus respectivos hospitales 1–8).

---

### 5.2 MongoDB 7.0.15 (Modelo Documental)

- **Colección única:** `fraps`, creada con `validationLevel="strict"` y `validationAction="error"`.
- **Traducción automática (`init_fraps.py`):** Lee `fraps_schema.json`, convierte `type: "integer"` a `bsonType: ["int", "long"]`, patrones de fecha ISO-8601 a `bsonType: "date"`, y agrega `_id: {"bsonType": "objectId"}`.
- **Campos raíz obligatorios:** `schema_version` (`"1.0"`), `tipo_incidente`, `estado_frap` (`reportado`, `evaluando`, `asignado`, `sin_asignacion`, `cerrado`), `creado_en`, `paciente_sintetico` (`id_sintetico` con patrón `^SYN-[0-9A-Z]{6,12}$`, sin PHI), `ubicacion_escena`, `triage`, `protocolo_codigo`, `signos_vitales` (mín. 1 medición) y `perfil`. `additionalProperties: false` en todos los niveles.
- **4 Perfiles Clínicos Polimórficos (`oneOf` en Mongo / discriminador `tipo` en Pydantic):**
  1. `politrauma` (`PT-POLITRAUMA`): `mecanismo_lesion`, lista de `lesiones` (`region`, `tipo_lesion`, `ais` 1–6), `hemorragia_activa`, `torniquete_aplicado`, `requiere_quirofano_sospechado`, `iss_estimado` (0–75).
  2. `infarto_agudo` (`PT-IAM`): `ecg` (`elevacion_st`, `derivaciones_afectadas`, `ritmo`), `killip` (1–4), `inicio_dolor_min`, `trombolisis_aplicada`, `troponina_rapida_positiva`.
  3. `trauma_craneoencefalico` (`PT-TCE`): `glasgow` (`ocular` 1–4, `verbal` 1–5, `motor` 1–6, `total` 3–15; Pydantic valida `ocular + verbal + motor == total`), `pupilas` (`izquierda_mm`, `derecha_mm`, `reactivas`), `signos_herniacion`, `via_aerea_asegurada`, `anticoagulado`, `convulsiones`.
  4. `intoxicacion_quemaduras` (`PT-INTOX-QUEM`): `subtipo` (`intoxicacion`, `quemadura`, `mixto`), `agente`, `via_exposicion`, `sct_quemada_pct`, `grado_quemadura`, `lesion_inhalatoria`, `via_aerea_comprometida`, `descontaminacion_realizada`, `antidoto_aplicado`.
- **Índices:** `ix_estado_creado` (`estado_frap`, `creado_en DESC`), `ix_tipo` (`tipo_incidente`) y `ux_traslado` (único parcial sobre `traslado_id` cuando es string).
- **Semilla:** 8 FRAPs sintéticos con ObjectIds deterministas `65f000000000000000000001` … `08` (los dos primeros enlazados a los 2 traslados semilla de PostgreSQL).

---

### 5.3 Neo4j 5.26.0 Community (Modelo de Grafo)

- **Restricciones de unicidad (`01_constraints.cypher`):** `Hospital.hospital_id`, `Especialidad.codigo`, `EquipoBiomedico.codigo`, `ProtocoloTrauma.codigo`.
- **Consistencia con PostgreSQL:** `init_graph.py` consulta `SELECT hospital_id, nombre, municipio FROM hospitales` en PostgreSQL para crear los nodos `:Hospital` y asignar su `zona` (`tuxtla`, `san_cristobal`, `comitan`).
- **Protocolos y Requisitos Clínicos:**

| Protocolo | Tipo de incidente | Recurso crítico | Especialidades requeridas | Equipos biomédicos requeridos | Hospitales compatibles en grafo |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `PT-POLITRAUMA` | `politrauma` | `quirofano` | `CIRUGIA_TRAUMA`, `ANESTESIOLOGIA`, `MEDICINA_CRITICA` | `TAC`, `BANCO_SANGRE`, `QUIROFANO_TRAUMA` | HOSP-01, 02, 03, 04, 05 |
| `PT-IAM` | `infarto_agudo` | `cama_uci` | `CARDIOLOGIA_INTERVENCIONISTA`, `MEDICINA_CRITICA` | `HEMODINAMIA`, `ECG`, `DESFIBRILADOR` | HOSP-01, 02, 03 |
| `PT-TCE` | `trauma_craneoencefalico` | `cama_uci` | `NEUROCIRUGIA`, `ANESTESIOLOGIA` | `TAC`, `QUIROFANO_NEURO`, `VENTILADOR` | HOSP-01, 02 *(HOSP-02 descartado en vivo por guardia ausente)* |
| `PT-INTOX-QUEM` | `intoxicacion_quemaduras` | `sala_choque` | (`TOXICOLOGIA` **O** `CIRUGIA_PLASTICA` — grupo `TOX_O_PLAST`), `MEDICINA_CRITICA` | `UNIDAD_QUEMADOS`, `VENTILADOR` | HOSP-01 |

- **Topología Vial (`CONECTADO_CON` — 56 aristas dirigidas, grafo completo $8 \times 7$):**
  - **Interurbanas:**
    - `T-TUX-SCLC`: base `85 km`, `70 min`, incertidumbre `±15 min` (+ desfase intraurbano por hospital).
    - `T-SCLC-COM`: base `90 km`, `85 min`, incertidumbre `±20 min`.
    - `T-TUX-COM`: base `160 km`, `140 min`, incertidumbre `±25 min`.
  - **Intraurbanas:** `T-LOCAL-tuxtla`, `T-LOCAL-san_cristobal`, `T-LOCAL-comitan` (`6 + 2 * ((ia * ib) % 7)` min, incertidumbre `±3 min`).
  - **Cálculo de rutas en `GraphRepository`:** Evalúa la arista directa y todas las rutas de **2 saltos** que no pasen por aristas en `bloqueo`. Penaliza tramos en `demora` multiplicando el tiempo por `1.35` y la incertidumbre por `1.5`. Selecciona el menor `tiempo_efectivo`.

### 5.4 Auditoría de Etapa B (`database/verify_stage_b.py`)

Valida **19 aserciones** automáticas sobre el entorno recién cargado:
- **PostgreSQL (9 checks):** 8 hospitales, 6 tablas pobladas, `CHECK` rechaza `disponibles < 0` (`SQLSTATE 23514`), invariante `recursos_hospitalarios.reservados == SUM(reservas vivas)`.
- **MongoDB y consistencia cruzada (5 checks):** 8 FRAPs, 4 perfiles presentes, validador rechaza FRAP malformado (`code 121`), todo `traslados.frap_id` existe en Mongo, todo `hospital_destino_id` de FRAP existe en PostgreSQL.
- **Neo4j y consistencia cruzada (5 checks):** 8 hospitales, par `(hospital_id, nombre)` idéntico a PostgreSQL, 56 aristas `CONECTADO_CON`, pesos/estados válidos y consulta de compatibilidad `PT-TCE` devuelve 2 hospitales.

---

## 6. Backend FastAPI: Seguridad, Endpoints y Lógica de Negocio

### 6.1 Autenticación, Contraseñas y Control de Acceso (RBAC)

- **Mecanismo único:** `Authorization: Bearer <JWT>` (el header temporal `X-User-Role` fue retirado y retorna `401`).
- **Hashing:** `pbkdf2_sha256$260000$<salt_hex>$<digest_hex>` verificado con `hmac.compare_digest`.
- **Claims del JWT:** `sub` (`usuario_id`), `username`, `role` (`CRUM` | `PARAMEDICO` | `JEFE_URGENCIAS`), `hospital_id`, `iat`, `exp`.
- **Aislamiento hospitalario:** Un usuario `JEFE_URGENCIAS` está ligado por esquema SQL a exactamente 1 `hospital_id`. En `CapacityService`, intentar consultar reservas o actualizar capacidad de otro hospital lanza `CapacityConflictError` (`409`).

### 6.2 Catálogo Completo de Endpoints (`/api/v1`)

| # | Método | Ruta | Roles Permitidos | Motores BD | Descripción funcional |
| :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | `GET` | `/api/v1/health` | Público | PG + Mongo + Neo4j | Hace `ping()` a los 3 motores. Devuelve `200` (`ok`) o `503` (`degraded`) con detalle por motor. |
| 2 | `POST` | `/api/v1/auth/login` | Público | PG | Valida `nombre_usuario` y `password` (PBKDF2-SHA256) en `usuarios` y emite `TokenResponse` (JWT + perfil). |
| 3 | `GET` | `/api/v1/auth/me` | Todos (JWT) | PG | Devuelve el perfil actualizado del usuario autenticado (valida que siga activo en PG). |
| 4 | `POST` | `/api/v1/dispatch/evaluate-and-assign` | `PARAMEDICO`, `CRUM` | Mongo + Neo4j + PG | **Flujo estrella (Decisión 1):** persiste FRAP, evalúa compatibilidad/rutas/capacidad/guardias y ejecuta reserva atómica ACID (`201`, `409` o `503`). |
| 5 | `GET` | `/api/v1/network/hospitals` | `CRUM`, `PARAMEDICO`, `JEFE_URGENCIAS` | Neo4j + PG | Vista consolidada de los 8 hospitales: metadatos, especialidades, equipos operativos, inventario en vivo y 56 conexiones viales. |
| 6 | `GET` | `/api/v1/network/cascade` | `CRUM`, `JEFE_URGENCIAS` | Neo4j + PG | **Derivación en cascada (Decisión 2):** dado `hospital_saturado_id` y `protocolo_codigo`, rankea hospitales vecinos compatibles por viabilidad operativa y ETA. |
| 7 | `PATCH` | `/api/v1/network/tramos/{tramo_id}` | `CRUM` | Neo4j | Actualiza `estado_via` (`normal` / `demora` / `bloqueo`) de todas las aristas de un tramo carretero y devuelve cuántas aristas cambiaron. |
| 8 | `GET` | `/api/v1/hospitals/{hospital_id}/capacity` | `CRUM`, `JEFE_URGENCIAS`, `PARAMEDICO` | PG | Expira reservas vencidas y devuelve el inventario en vivo (`cama_uci`, `quirofano`, `sala_choque`) de un hospital. |
| 9 | `GET` | `/api/v1/hospitals/{hospital_id}/reservas` | `JEFE_URGENCIAS`, `CRUM` | PG | Expira reservas vencidas y lista hasta 50 reservas (activas e históricas) de un hospital. `JEFE_URGENCIAS` restringido a su hospital. |
| 10 | `PUT` | `/api/v1/hospitals/{hospital_id}/capacity` | `JEFE_URGENCIAS`, `CRUM` | PG | Actualiza `total` y `ocupados` de un tipo de recurso. Protegido por `CHECK (disponibles >= 0)` → `409`. `JEFE_URGENCIAS` restringido a su hospital. |
| 11 | `POST` | `/api/v1/reservas/{reserva_id}/confirm` | `JEFE_URGENCIAS`, `CRUM` | PG | Confirma una reserva `activa` → `confirmada` y traslado → `confirmado` (deja de expirar por TTL). |
| 12 | `POST` | `/api/v1/reservas/expire-overdue` | `CRUM`, `JEFE_URGENCIAS` | PG | Ejecuta el barrido idempotente de expiración TTL de reservas vencidas (`FOR UPDATE SKIP LOCKED`). |
| 13 | `GET` | `/api/v1/expedientes` | `CRUM`, `PARAMEDICO`, `JEFE_URGENCIAS` | Mongo | Lista FRAPs de MongoDB ordenados por `creado_en DESC` con filtros opcionales `estado_frap`, `tipo_incidente` y `limit` (1–200). |
| 14 | `GET` | `/api/v1/expedientes/{frap_id}` | `CRUM`, `PARAMEDICO`, `JEFE_URGENCIAS` | Mongo + PG | Devuelve el expediente completo: documento FRAP (MongoDB) unido con su último traslado y reservas (PostgreSQL). |

### 6.3 Flujo Estrella de la Decisión 1 (`DispatchService.evaluate_and_assign`)

```mermaid
sequenceDiagram
    autonumber
    actor Op as Paramédico / CRUM
    participant API as DispatchService
    participant Mongo as MongoDB (fraps)
    participant Neo as Neo4j (Grafo)
    participant PG as PostgreSQL (ACID)

    Op->>API: POST /api/v1/dispatch/evaluate-and-assign (FRAP + preferencias)
    API->>Mongo: 1. insert_frap(estado="reportado") -> update("evaluando")
    Mongo-->>API: frap_id (ObjectId)

    API->>Neo: 2. evaluate_hospitals_for_protocol(protocolo, origen, demora=1.35x)
    alt Neo4j caído
        API->>Mongo: Marcar FRAP "sin_asignacion"
        API-->>Op: HTTP 503 PartialWriteError (estado_despacho="sin_asignacion")
    end
    Neo-->>API: compatibles (ordenados por ETA) + descartados + recurso_critico

    API->>PG: 3. get_hospitals_map + get_capacity (expira TTL) + get_active_guardia
    alt PostgreSQL caído
        API->>Mongo: Marcar FRAP "sin_asignacion"
        API-->>Op: HTTP 503 PartialWriteError (con descartes del grafo)
    end
    PG-->>API: capacidad en vivo, data_vintage, guardias vigentes

    Note over API: 4. Cruza compatibilidad grafo + disponibles >= 1 + guardia activa<br/>Aplica preferred_hospital_id / strict_preferred_hospital

    loop Por cada candidato viable
        API->>PG: 5. reserve_resource_atomic (SELECT ... FOR UPDATE + INSERT traslado + reserva TTL)
        alt Recurso agotado en carrera concurrente
            PG-->>API: None (rollback)
            Note over API: alerta_concurrencia = true; intenta siguiente candidato (si no es estricto)
        else Reserva exitosa
            PG-->>API: reserva_id, traslado_id, disponibles antes/después
        end
    end

    alt Ningún candidato reservado
        API->>Mongo: 6. Marcar FRAP "sin_asignacion" + motivo específico
        API-->>Op: HTTP 409 PartialWriteError (con alternativas y descartes)
    end

    API->>Mongo: 7. update_frap_status(estado="asignado", hospital_destino_id, traslado_id)
    alt MongoDB falla post-reserva
        API->>PG: compensate_release_reservation (libera reserva + cancela traslado)
        API-->>Op: HTTP 503 PartialWriteError (motivo: reserva compensada)
    end

    API-->>Op: 8. HTTP 201 Created (hospital_asignado, reserva TTL, data_vintage, incertidumbre_ruta)
```

### 6.4 Manejo Centralizado de Errores (`main.py` y `core/exceptions.py`)

| Excepción de Dominio | Código HTTP | Cuándo ocurre |
| :--- | :---: | :--- |
| `NotFoundError` | `404` | Hospital, protocolo, tramo, reserva o FRAP inexistente. |
| `CapacityConflictError` | `409` | Violación `CHECK disponibles >= 0`, FRAP con traslado vigente duplicado, confirmación sobre estado inválido o `JEFE_URGENCIAS` operando otro hospital. |
| `DocumentValidationError` | `422` | Documento rechazado por el validador `$jsonSchema` de MongoDB (`WriteError code 121`). |
| `RelationalUnavailableError` / `DocumentUnavailableError` / `GraphUnavailableError` | `503` | Indisponibilidad o error inesperado en alguno de los 3 motores. |
| `PartialWriteError` | `409` o `503` | Fallo parcial o sin disponibilidad durante la Decisión 1; devuelve el JSON completo de `DispatchEvaluateResponse` para que el CRUM nunca pierda trazabilidad ni contexto de decisión. |

---

## 7. Suite de Pruebas Automatizadas (`tests/`)

La suite consta de **15 pruebas Pytest** contra las tres bases de datos reales (con limpieza automática de documentos y contadores en `cleanup_registry` sin corromper la semilla):

| Archivo | # Tests | Qué verifica |
| :--- | :---: | :--- |
| `test_01_connectivity.py` | **4** | Pings directos a PG/Mongo/Neo4j; `GET /health` reportando `ok`; login JWT + `/auth/me` para los 3 roles; rechazo de contraseñas erróneas (`401`), peticiones sin token (`401`), header legacy `X-User-Role` (`401`), token manipulado (`401`), RBAC (`403`) y aislamiento de hospital (`409`). |
| `test_02_model_integrity.py` | **5** | Rechazo por `CHECK` ante `ocupados > total` (`409`); expiración TTL liberando recurso y cancelando traslado; rechazo de FRAP malformado en MongoDB (`DocumentValidationError`) y en API (`422` por incoherencia protocolo/incidente y suma Glasgow); inserción exitosa de los 4 perfiles clínicos; paridad PG–Neo4j (8 hospitales, 56 aristas) y desvío automático de 2 saltos (`T-SCLC-COM + T-TUX-SCLC`) al bloquear `T-TUX-COM`. |
| `test_03_concurrency.py` | **2** | Dos hilos sincronizados con `Barrier(2)` solicitan simultáneamente la última cama UCI de `HOSP-02`: (1) en modo `strict_preferred_hospital=True`, exactamente uno gana (`201`) y el otro recibe `409` (`sin_asignacion`), quedando 0 camas disponibles; (2) en modo derivación automática (`strict=False`), uno obtiene `HOSP-02` y el otro se deriva automáticamente a `HOSP-01` o `HOSP-03` (ambos `201`). |
| `test_04_partial_write.py` | **2** | Simulación de fallos vía proxies inyectados en `dependency_overrides`: (1) si falla PostgreSQL al reservar, responde `503`, guarda FRAP en MongoDB como `sin_asignacion` con alternativas y sin crear traslado huérfano; (2) si falla MongoDB después de reservar en PostgreSQL, ejecuta compensación síncrona dejando el inventario intacto, el traslado `cancelado` y la reserva `liberada`. |
| `test_05_e2e_decision1.py` | **2** | Flujo E2E de TCE en Comitán: descarta `HOSP-02` por neurocirugía ausente en guardia, asigna `HOSP-01` con reserva TTL de 15 min, consulta expediente unificado en MongoDB+PostgreSQL, lista reservas entrantes como `JEFE_H1` y confirma la reserva (`confirmada` / `confirmado`). Además prueba `/network/hospitals`, `/network/cascade` (`PT-IAM` saturado H1 → vecinos `{2, 3}`) y `/hospitals/5/capacity`. |

---

## 8. Guía Rápida de Arranque y Operación

Desde el directorio `traumanet-backend/`:

```powershell
# 1. Configurar variables de entorno (completar contraseñas y JWT_SECRET_KEY)
copy .env.example .env

# 2. Levantar PostgreSQL 16.6, MongoDB 7.0.15 y Neo4j 5.26.0
docker compose up -d --wait

# 3. Crear entorno virtual e instalar dependencias
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# 4. Inicializar MongoDB y Neo4j (PostgreSQL se inicializa solo si el volumen está vacío)
.venv\Scripts\python database/document/init_fraps.py
.venv\Scripts\python database/graph/init_graph.py

# 5. Verificar integridad de las 3 bases (19/19 OK) y ejecutar Pytest (15/15 PASSED)
.venv\Scripts\python database/verify_stage_b.py
.venv\Scripts\pytest

# 6. Iniciar la API REST (OpenAPI en http://127.0.0.1:8000/docs)
.venv\Scripts\uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload

# Utilidades:
# - Restaurar semilla limpia en las 3 BDs: .venv\Scripts\python database/reset_seed.py
# - Migrar auth en un volumen PG antiguo:  .venv\Scripts\python database/relational/apply_auth_migration.py
```

---

## 9. Observaciones Técnicas y Oportunidades de Mejora

Durante la inspección completa del código se detectaron los siguientes puntos relevantes a considerar en próximas iteraciones:

1. **Control de alcance faltante en `POST /api/v1/reservas/{reserva_id}/confirm`:**  
   En `backend/app/services/capacity_service.py`, `get_hospital_reservas` y `update_capacity` verifican que un `JEFE_URGENCIAS` solo actúe sobre su propio `actor.hospital_id`, pero `confirm_reservation(reserva_id)` no recibe `actor` ni valida que la reserva pertenezca al hospital del Jefe autenticado.
2. **Regla R4 del esquema SQL aún sin endpoints REST:**  
   `01_schema.sql` define la regla `R4 Liberar` (cancelación manual → `liberada`, y recepción del paciente → `consumida` moviendo 1 unidad de `reservados` a `ocupados`) así como los estados de traslado `en_ruta` y `recibido`, pero el backend todavía no expone endpoints para cancelar/liberar ni para confirmar la recepción del paciente.
3. **Semántica de código HTTP para restricción de hospital (`409` vs `403`):**  
   Cuando un `JEFE_URGENCIAS` intenta consultar reservas o modificar la capacidad de un hospital ajeno, `CapacityService` lanza `CapacityConflictError` (`409 Conflict`) en lugar de `403 Forbidden`. Conviene tenerlo presente porque actualmente está fijado así en `test_01_connectivity.py`.
4. **Rutas heredadas en documentación interna:**  
   `backend/README.md`, `database/README.md`, `database/reset_seed.py` y `database/verify_stage_b.py` todavía muestran comandos con el prefijo antiguo `08_APPLICATION/...`, mientras que el `README.md` raíz ya refleja la estructura independiente actual (`backend/`, `database/`).
5. **Gestión de conexiones PostgreSQL sin pool:**  
   `DatabaseClients.pg_connection()` abre y cierra una conexión TCP nueva en cada método del repositorio. Esto evita compartir conexiones `pg8000` entre hilos (seguro en concurrencia), pero en producción bajo mayor tráfico convendría incorporar un pool de conexiones thread-safe.
6. **Cálculo de rutas limitado a 1 y 2 saltos en Neo4j:**  
   `Q_RUTAS_DESDE_HOSPITAL` contempla rutas directas y de 2 saltos, suficiente y eficiente para las 3 zonas actuales (`tuxtla`, `san_cristobal`, `comitan`), pero requeriría caminos más cortos dinámicos (p. ej. Dijkstra / APOC / GDS) si la red creciera a más zonas encadenadas.
7. **Variable `DEMORA_PENALTY_FACTOR` no documentada en `.env.example`:**  
   `core/config.py` lee `DEMORA_PENALTY_FACTOR` (default `1.35`), pero dicha variable no está listada en `.env.example`.
