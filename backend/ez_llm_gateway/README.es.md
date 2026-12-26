[English](README.md) | **Español**

# EZ LLM Gateway

Aplicación FastAPI inicial de EZ LLM Gateway. En esta etapa crea la base de datos configurada y se conecta
a ella mediante SQLAlchemy. La configuración se valida con Pydantic.

## Estructura del proyecto

```
ez_llm_gateway/
├── db/                      # Aquí está el archivo de la base de datos SQLite (opción predeterminada)
├── email/                   # archivo con la contraseña temporal del administrador (ignorado por git)
├── docs/openapi.json        # Descripción OpenAPI (Swagger) de la API
├── env/                     # .env con los secretos (ignorado por git)
├── init_files/llm_models.json  # Modelos que se importan si la tabla llm_models está vacía
├── model_exports/           # Exportaciones JSON de llm_models (la crea la primera exportación)
├── scripts/
│   ├── install.sh           # Instalador para Unix / macOS / Git Bash
│   └── install.ps1          # Instalador para Windows PowerShell
├── src/
│   ├── main.py              # Inicia el servidor con uvicorn
│   └── ez_llm_gateway/      # El paquete importable
│       ├── app.py           # Aplicación FastAPI: tareas de arranque, registra los controladores
│       ├── controllers/     # Endpoints de la API (health, authorization, gateway_models, llm_models)
│       ├── auth.py          # Hash de contraseñas, claves de API, dependencias de autorización
│       ├── install.py       # Pasos de la primera instalación: base de datos + usuario administrador
│       ├── initial_models.py  # Rellena una tabla llm_models vacía con init_files/llm_models.json
│       ├── graph/           # Grafo de estados del chat (LangGraph) y endpoints de los proveedores
│       ├── pricing.py       # Selección del más barato por coste de entrada y de salida
│       ├── config.py        # Configuración cargada de env/.env
│       └── db/              # Todo el código de acceso a la base de datos (engine, models, users, llm_models, gateway_models)
├── tests/
│   └── test_db_connectivity.py
└── pyproject.toml           # Metadatos del paquete, dependencias, configuración de pytest
```

## Requisitos

- Python 3.11 o posterior

## Instalación como paquete

Otros proyectos pueden instalar el paquete con pip:

```bash
pip install ez-llm-gateway                 # SQLite (no necesita ningún controlador adicional)
pip install "ez-llm-gateway[postgresql]"   # añade el controlador de PostgreSQL
pip install "ez-llm-gateway[mysql]"        # añade el controlador de MySQL
```

Después, úselo en el código:

```python
from ez_llm_gateway.config import get_settings
from ez_llm_gateway.db import init_db, check_connection, get_session

init_db()                  # crea la base de datos si no existe
assert check_connection()  # verifica la conexión
```

o ejecute la aplicación con `uvicorn ez_llm_gateway.app:app`.

El paquete busca `env/.env` empezando por el **directorio de trabajo actual** y subiendo por sus carpetas
superiores, así que al ejecutarlo desde `src/` o cualquier subcarpeta encuentra la raíz del proyecto. `db/`
se coloca junto a la carpeta `env/` que encuentre. Para usar un directorio concreto, defina la variable de
entorno `EZ_LLM_GATEWAY_HOME`. También puede definir cualquier ajuste directamente como variable de entorno,
por ejemplo `DATABASE_URL` o `PORT`.

## Instalación desde el código fuente (desarrollo)

El instalador crea un entorno virtual en `.venv` e instala el paquete en modo editable con sus herramientas
de desarrollo. Después pide el correo electrónico del administrador, el host y el puerto del backend
(`127.0.0.1` y `8080` de forma predeterminada), algunos datos de la base de datos, y el modelo LLM y la clave
de API que se usan para clasificar las consultas del chat (consulte [Chat](#chat-grafo-de-estados)). Escribe
las respuestas en `env/.env`, crea la base de datos, importa los modelos LLM (consulte
[Datos de los LLM](#datos-de-los-llm)) y crea el usuario administrador (consulte
[Autorización](#autorización)). **Pulse Intro para aceptar los valores predeterminados.** La opción
predeterminada es una base de datos SQLite guardada en `db/ez_llm_gateway.db`. PostgreSQL y MySQL también
funcionan. Si elige uno de ellos, el instalador instala su controlador y crea la base de datos en el servidor
si aún no existe.

El directorio `env/` está excluido de git.

**Unix / macOS / Git Bash**

```bash
chmod +x scripts/install.sh
./scripts/install.sh
```

**Windows PowerShell**

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

Si prefiere configurarlo todo a mano, ejecute `pip install -e ".[dev]"` y cree usted mismo `env/.env`:

```dotenv
HOST=127.0.0.1
PORT=8080
DATABASE_URL=sqlite:///C:/path/to/ez_llm_gateway/db/ez_llm_gateway.db
# DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/ez_llm_gateway
# DATABASE_URL=mysql+pymysql://user:password@localhost:3306/ez_llm_gateway
DATABASE_ECHO=false
LLM_MODEL=gemini-3-flash-preview
LLM_API_KEY=your-gemini-api-key
# LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/   # valor predeterminado
```

Si falta `env/.env`, la aplicación usa SQLite en `db/ez_llm_gateway.db`.

## Ejecución de la aplicación

Active el entorno virtual y después inicie el servidor desde la raíz del proyecto:

```bash
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
python src/main.py
```

Las dependencias solo están en `.venv`, así que, si no lo activa, `python` no puede encontrarlas
(`No module named 'uvicorn'`). Para no tener que activarlo, ejecute `.venv/bin/python src/main.py`
(Windows: `.\.venv\Scripts\python.exe src\main.py`).

El servidor escucha en el `HOST` y el `PORT` de `env/.env` (`127.0.0.1` y `8080` de forma predeterminada).
Opciones: `--host` y `--port` reemplazan los valores configurados en esa ejecución, y `--reload` reinicia el
servidor cuando cambia el código. También puede llamar directamente a uvicorn:
`uvicorn ez_llm_gateway.app:app --port 8080 --reload`.

La base de datos se crea al arrancar si aún no existe. Compruebe la conexión en
<http://127.0.0.1:8080/health>, que devuelve `{"status": "ok", "database": true}`.

## Chat (grafo de estados)

`POST /chat` (con la clave de API de cualquier usuario) envía una consulta a través de la pasarela. La
gestiona un grafo de estados de LangGraph:

1. **Clasificar**: en la primera consulta de una sesión, el LLM configurado (`LLM_MODEL`) decide qué tipo de
   salida pide la consulta (`text`, `image`, `audio` o `video`; texto si no está seguro o si `LLM_API_KEY` no
   está definida). Se elige el modelo activo más barato de ese tipo que haya en la pasarela, con las mismas
   reglas de ordenación por precio que la pantalla del administrador.
2. **Responder**: para una respuesta de texto, se da formato a la conversación con un `ChatPromptTemplate` y
   se envía al modelo elegido con su `model_api_key`, a través del endpoint del proveedor compatible con
   OpenAI.

| Campo | Significado |
|---|---|
| `query` | La pregunta (omítala cuando `requery` sea true) |
| `session_id` | Continúa una sesión; omítalo para iniciar una (la respuesta devuelve su id) |
| `model_name` | Cambia la sesión a este modelo de la pasarela, para esta consulta y las siguientes |
| `requery` | `true`: vuelve a responder la última consulta de la sesión con otro modelo (`model_name` o, si no se indica, el más barato del mismo tipo que aún no haya recibido esa pregunta); la respuesta anterior se reemplaza cuando responde el modelo nuevo, que pasa a ser el modelo de la sesión |

La respuesta contiene `session_id`, `model_name`, `model_type`, `response` y `queried_models` y, en las
respuestas de imagen, audio y vídeo, `media_url` y `media_mime_type`.

- **Modelos consultados**: la sesión recuerda todos los modelos a los que se envió su última pregunta
  (`queried_models`, en orden; el último es el que respondió), incluidos los que fallaron. Cada nueva consulta
  con `requery` los omite todos; cuando ya se han probado todos los modelos activos del tipo, `/chat` devuelve
  `409`. Una consulta nueva vuelve a empezar la lista con el modelo que la responde.
- **Memoria**: los mensajes y el modelo elegido de cada sesión se guardan como puntos de control en
  `db/checkpoints.sqlite` (siempre SQLite, sea cual sea `DATABASE_URL`), por lo que una sesión continúa después
  de un reinicio. Las consultas posteriores de una sesión usan el mismo modelo. Las sesiones son propias de
  cada usuario.
- **Proveedores**: el endpoint se deduce del nombre del modelo: OpenAI (`gpt-`, `o1`…), Anthropic (`claude`),
  Google (`gemini`), Mistral, DeepSeek, xAI (`grok`), Cohere (`command`), Perplexity (`sonar`) y Qwen. Todavía
  no se puede llamar a modelos con otros nombres (por ejemplo, los modelos Llama alojados).
- **Imágenes, audio y vídeo**: el archivo generado se guarda en `media/user-<id>/` (ignorado por git) y
  `media_url` es su ruta: `GET /chat/media/<file>` con la clave de API del mismo usuario. Los archivos nunca se
  eliminan automáticamente. Los modelos de Google (por ejemplo, `gemini-3.1-flash-image`,
  `gemini-3.8-flash-tts`, `gemini-omni-1.2-flash`) usan la API Interactions de Gemini; a los demás proveedores
  se los llama mediante los endpoints de imágenes y audio de OpenAI. El vídeo solo funciona con modelos de
  Google. Los modelos de voz leen el texto palabra por palabra, así que `LLM_MODEL` escribe primero lo que hay
  que decir (sin `LLM_API_KEY`, se lee en voz alta la propia consulta). Las llamadas de imagen y audio se
  detienen a los 3 minutos, y las de vídeo a los 5 aproximadamente.
- **Varios tipos**: una sesión conserva su modelo, pero, si ese modelo tiene varios tipos, cada consulta se
  clasifica para elegir con cuál de ellos responder.
- **Errores**: si falla la llamada al modelo (o se desconoce su proveedor), `/chat` devuelve `502` con el
  motivo; la consulta permanece en la sesión para poder repetirla con otro modelo, y la sesión conserva el
  último modelo que respondió. Si falla una consulta con `requery`, se conserva la respuesta anterior.
  Cualquier otro error (modelo desconocido, ningún modelo del tipo necesario...) deja la sesión sin cambios.
- **Métricas**: `gateway_model_metrics` (una fila por modelo de la pasarela, que se elimina con él) cuenta
  `successful_invocations` y `failed_invocations`. El error de cada fallo, resumido en 2 frases como máximo y
  con la clave de API del modelo enmascarada, se añade a `gateway_errors` (clave externa
  `gateway_model_metrics_id`, `error_message`, `created_at`; se elimina con la fila de métricas).
- **Consumo de tokens**: cada consulta respondida añade una fila a `gateway_token_consumption` (clave externa
  `llm_model_id` a `llm_models`, `created_at`, `input_tokens`, `output_tokens` (sin los tokens de razonamiento)
  y `text_reasoning_output_tokens`, según los comunica el proveedor; vacíos si no comunica ninguno). Las
  llamadas fallidas no añaden ninguna fila. Al eliminar el modelo LLM se eliminan sus filas.

```bash
curl -X POST http://127.0.0.1:8080/chat \
  -H "Authorization: Bearer <api_key>" -H "Content-Type: application/json" \
  -d '{"query": "Explica la recursividad en un párrafo"}'
```

## Documentación de la API (Swagger)

Mientras el servidor está en ejecución, todos los endpoints están documentados en:

- <http://127.0.0.1:8080/docs>: Swagger UI. Haga clic en **Authorize** y pegue una clave de API para probar los
  endpoints protegidos.
- <http://127.0.0.1:8080/redoc>: ReDoc.
- <http://127.0.0.1:8080/openapi.json>: la descripción OpenAPI 3.1 sin procesar.

La misma descripción está guardada en `docs/openapi.json`, así que se puede ver sin ejecutar el servidor, por
ejemplo abriéndola en <https://editor.swagger.io> o subiéndola a SwaggerHub. Regenérela después de cambiar los
endpoints:

```bash
python -m ez_llm_gateway.export_openapi            # o bien: -o <ruta>
```

## Autorización

Las peticiones se autorizan con una clave de API en la cabecera de la petición:

```
Authorization: Bearer <api_key>
```

**Usuario administrador.** El instalador crea el usuario administrador (rol `admin`) con el correo electrónico
que introduzca y una contraseña temporal aleatoria. El correo solo se usa para crear el administrador y no se
guarda en `env/.env`. Mientras no exista el envío de correos, la contraseña temporal se escribe en texto plano
en `email/<correo del administrador>.txt`. En la base de datos se guarda su hash. Para terminar la
configuración:

1. `POST /auth/login` con el correo del administrador y la contraseña temporal. La respuesta contiene la clave
   de API del administrador y `"password_change_required": true`.
2. `POST /auth/change-password` con esa clave de API. Se guarda el hash de la contraseña nueva y se elimina el
   archivo con la contraseña temporal.

Hasta que se cambie la contraseña, la clave de API del administrador solo funciona con
`/auth/change-password`. Para crear el administrador sin el instalador, ejecute
`python -m ez_llm_gateway.install --admin-email <correo>`. Si ya existe un administrador, no se crea otro.

**Los demás usuarios** se registran por sí mismos y siempre reciben el rol `user`.

| Endpoint | Autorización | Cuerpo | Resultado |
|---|---|---|---|
| `POST /auth/login` | ninguna | `email`, `password` | `email`, `role`, `api_key`, `password_change_required` |
| `POST /auth/register` | ninguna | `email`, `password` (mín. 8 caracteres) | `201` con `email`, `role`, `api_key` |
| `POST /auth/change-password` | clave de API | `old_password`, `new_password` (mín. 8 caracteres) | `204` |
| `POST /auth/users/activate` | clave de API del administrador | `email` | `email`, `is_active` |
| `POST /auth/users/deactivate` | clave de API del administrador | `email` | `email`, `is_active` |

Los usuarios desactivados no pueden iniciar sesión y su clave de API se rechaza. Un administrador no puede
desactivar su propia cuenta. Los correos electrónicos no distinguen entre mayúsculas y minúsculas.

Ejemplo:

```bash
curl -X POST http://127.0.0.1:8080/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "password": "a-long-password"}'
```

## Datos de los LLM

Para ayudar al administrador a elegir modelos, el backend mantiene una tabla `llm_models` en su base de datos:
modelos de IA generativa de uso común que están disponibles en línea (se excluyen los que solo funcionan en
local). Cada fila tiene un `id` y además:

| Campo | Contenido |
|---|---|
| `model_name` | Nombre del modelo tal como se usa en las llamadas a la API |
| `model_description` | Descripción breve |
| `model_url` | Página del proveedor sobre el modelo |
| `input_cost` | Precio en USD por 1 millón de tokens de entrada (double); vacío si se desconoce o no se cobra por token |
| `output_cost` | Precio en USD por 1 millón de tokens de salida (double); vacío si se desconoce o no se cobra por token |
| `text_reason_output_cost` | Precio en USD por 1 millón de tokens de salida de razonamiento de texto (double, 0 de forma predeterminada); `output_cost` no cubre estos tokens |
| `model_types` | Lista de todos los tipos de salida que el modelo puede producir, al menos uno de `text`, `image`, `audio` y `video`, por ejemplo `["text", "image"]` |
| `status` | `active` (activo) o `inactive` (inactivo: obsoleto o retirado) |

Los modelos proceden de `init_files/llm_models.json`, una lista de modelos con los campos anteriores. La importa
el instalador, y también el backend al arrancar, pero solo mientras la tabla `llm_models` esté vacía. A partir de
ahí, el administrador mantiene los modelos (la pantalla LLM models y `PUT /llm-models/{id}`). El paquete
instalado con pip tiene su propia copia del archivo, que se usa cuando la carpeta de la aplicación no tiene
`init_files/llm_models.json`.

Para cambiar los modelos con los que empieza una instalación nueva, reemplace el archivo por uno escrito por
`POST /llm-models/export` (el botón **Export**). Si el archivo falta o no es válido, el error se anota en el
registro, no se importa nada y la aplicación sigue funcionando; se vuelve a intentar en el siguiente arranque.

Compruebe los costes en las páginas de precios de los proveedores antes de confiar en ellos.

**Endpoints:**

| Endpoint | Autorización | Cuerpo | Resultado |
|---|---|---|---|
| `GET /llm-models` | clave de API del administrador | ninguno | Todos los modelos, activos e inactivos, ordenados por `model_name` |
| `GET /llm-models/active` | clave de API | ninguno | Los modelos activos (los que se pueden añadir a la pasarela), ordenados por `model_name` |
| `POST /llm-models` | clave de API del administrador | todos estos campos: `model_name`, `model_description`, `model_url`, `input_cost`, `output_cost`, `text_reason_output_cost`, `model_types`, `status` (los costes son números ≥ 0, 0 de forma predeterminada; `input_cost` y `output_cost` pueden ser `null`) | `201` con el modelo nuevo; `409` si ya hay un modelo con ese nombre |
| `POST /llm-models/export` | clave de API del administrador | ninguno | `201` con `file_name` y `exported` (número de modelos). Escribe todos los modelos, sin su `id`, en `model_exports/llm_models_<YYYYMMDD_HHMMSS_mmm>.json` (hora local) en la carpeta de la aplicación |
| `POST /llm-models/import` | clave de API del administrador | una lista de modelos en el formato de exportación | `added` y `updated` (recuentos de añadidos y actualizados). Los modelos se identifican por `model_name`: los nuevos se añaden, los existentes se actualizan (si se omite un coste, conserva su valor) y los demás no se tocan. Todo o nada: `422` si una entrada no es válida, `400` si un nombre está repetido |
| `GET /llm-models/{id}` | clave de API del administrador | ninguno | Un modelo, o `404` |
| `PUT /llm-models/{id}` | clave de API del administrador | todos estos campos: `model_name`, `model_description`, `model_url`, `input_cost`, `output_cost`, `text_reason_output_cost`, `model_types`, `status` | El modelo actualizado; `404` si no existe, `409` si otro modelo tiene ese nombre |
| `DELETE /llm-models/{id}` | clave de API del administrador | ninguno | `204`, se elimina la fila; `404` si no existe, `409` si el modelo está en la pasarela (quítelo primero de ella) |

Cada modelo tiene `id`, `model_name`, `model_description`, `model_url`, `input_cost`, `output_cost`,
`text_reason_output_cost`, `model_types` y `status`. `PUT` sirve para corregir un modelo y para cambiar su
estado. La importación al arrancar nunca sobrescribe esos cambios, porque solo rellena una tabla vacía;
`POST /llm-models/import` sí los sobrescribe en los modelos de su lista.

## Modelos de la pasarela

El administrador elige qué modelos de `llm_models` (consulte [Datos de los LLM](#datos-de-los-llm)) ofrece la
pasarela. Se guardan en la tabla `gateway_models`: una clave externa a `llm_models` más la clave de API del
proveedor (`model_api_key`) que se usa para llamar a ese modelo. Un modelo solo se puede añadir una vez.

| Endpoint | Autorización | Cuerpo | Resultado |
|---|---|---|---|
| `GET /gateway-models` | clave de API | ninguno | Lista de `id`, `model_name`, `model_description`, `model_url`, `input_cost`, `output_cost`, `text_reason_output_cost`, `model_types`, `status` |
| `POST /gateway-models` | clave de API del administrador | `model_name`, `model_api_key` | `201` con la nueva entrada de la lista |
| `DELETE /gateway-models/{model_name}` | clave de API del administrador | ninguno | `204` |
| `GET /gateway-models/metrics?since=<ISO 8601>` | clave de API del administrador | `since` opcional (de forma predeterminada, la medianoche en la zona horaria del servidor) | Por cada modelo de la pasarela: `model_name`, `successful_invocations`, `failed_invocations`, `error_count` (ceros si nunca se ha llamado), `daily_cost` (USD de los tokens de `gateway_token_consumption` a partir de `since`: tokens de entrada × `input_cost` + tokens de salida × `output_cost` + tokens de salida de razonamiento de texto × `text_reason_output_cost`, con los costes por 1M de tokens; `null` si se usaron tokens con un coste desconocido) |
| `GET /gateway-models/errors?model_name=<name>` | clave de API del administrador | ninguno | Todos los errores de ese modelo de la pasarela en `gateway_errors`, primero los más recientes: `id`, `error_message`, `created_at` (`404` si no está en la pasarela) |

- Solo se pueden añadir modelos cuyo estado en `llm_models` sea `active` (`400` en caso contrario; `404` si el
  nombre no está en `llm_models`; `409` si ya se ha añadido).
- La lista combina `gateway_models` con `llm_models`. Si un modelo añadido se desactiva más tarde, permanece en
  la lista con `status: inactive`.
- La API nunca devuelve `model_api_key`. Se guarda en la base de datos tal como se introduce, porque hay que
  enviarla al proveedor.
- La lista se guarda en una caché en memoria. La caché se vacía cada vez que se confirma un cambio en
  `gateway_models` o `llm_models`. Con varios procesos de uvicorn, cada uno tiene su propia caché.

Ejemplo:

```bash
curl -X POST http://127.0.0.1:8080/gateway-models \
  -H "Authorization: Bearer <admin api_key>" \
  -H "Content-Type: application/json" \
  -d '{"model_name": "gpt-4o-mini", "model_api_key": "<provider key>"}'
```

## Ejecución de la prueba

El proyecto tiene una sola prueba. Comprueba que la aplicación puede crear la base de datos configurada en
`env/.env` y conectarse a ella. Desde la raíz del proyecto, con el entorno virtual activo:

```bash
pytest
```

## Publicación en PyPI

```bash
python -m build                 # crea dist/*.whl y dist/*.tar.gz
python -m twine upload dist/*   # necesita una cuenta de PyPI y un token de API
```

Aumente `__version__` en `src/ez_llm_gateway/__init__.py` antes de cada versión.
