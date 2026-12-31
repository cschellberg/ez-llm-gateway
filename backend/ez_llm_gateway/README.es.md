[English](README.md) | **Español**

# EZ LLM Gateway

Aplicación FastAPI inicial de EZ LLM Gateway. En esta etapa crea la base de datos configurada y se conecta
a ella mediante SQLAlchemy. La configuración se valida con Pydantic.

## Estructura del proyecto

```
ez_llm_gateway/
├── db/                      # Aquí está el archivo de la base de datos SQLite (opción predeterminada)
├── email/                   # archivo con la contraseña temporal del administrador, si no se envió por correo (ignorado por git)
├── docs/openapi.json        # Descripción OpenAPI (Swagger) de la API
├── docs/api_keys.es.md      # Cómo obtener la clave de API de cada proveedor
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
│       ├── mail.py          # Envía correos mediante el servidor de correo configurado
│       ├── report.py        # Envía al administrador la tabla del panel de control y la alerta de cada hora
│       ├── report_scheduler.py  # Envía cada noche a las 00:30 el informe del día anterior; comprueba los límites de los modelos cada hora
│       └── db/              # Todo el código de acceso a la base de datos (engine, models, users, llm_models, gateway_models)
├── tests/
│   ├── test_db_connectivity.py
│   └── performance_test.py   # Muchos chats simultáneos con modelos simulados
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
(`127.0.0.1` y `8080` de forma predeterminada), algunos datos de la base de datos, el modelo LLM y la clave
de API que se usan para clasificar las consultas del chat (consulte [Chat](#chat-grafo-de-estados)), y el
servidor de correo (consulte [Correo electrónico](#correo-electrónico)). Escribe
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
MAIL_URL=smtp://smtp.gmail.com:587
MAIL_API_KEY=your-gmail-app-password
MAIL_FROM=you@gmail.com
MAX_MODEL_INVOCATION_FAILURE=4   # valor predeterminado
DEFAULT_HOURLY_COST_LIMIT=1.00   # valor predeterminado
```

Si falta `env/.env`, la aplicación usa SQLite en `db/ez_llm_gateway.db`.

## Correo electrónico

La pasarela envía correos mediante un servidor SMTP, configurado en `env/.env`:

| Ajuste | Significado |
|---|---|
| `MAIL_URL` | Servidor de correo; de forma predeterminada, `smtp://smtp.gmail.com:587`. Use `smtps://host:465` si el servidor usa TLS desde el principio. La conexión siempre está cifrada. |
| `MAIL_API_KEY` | La clave o contraseña del servidor de correo. Mientras esté vacía, no se envían correos. |
| `MAIL_FROM` | La dirección del remitente. También es el nombre de usuario, salvo que la URL incluya uno, como en `smtp://apikey@smtp.sendgrid.net:587`. |
| `MAX_MODEL_INVOCATION_FAILURE` | Invocaciones fallidas permitidas por modelo de la pasarela y hora; de forma predeterminada, `4`. Si se supera, el administrador recibe una alerta. |
| `DEFAULT_HOURLY_COST_LIMIT` | `hourly_cost_limit` en USD de los modelos que se añaden o importan sin indicarlo; de forma predeterminada, `1.00`. Cambiarlo no modifica los modelos existentes. |

En Gmail, `MAIL_API_KEY` es una [contraseña de aplicación](https://myaccount.google.com/apppasswords), no la
contraseña normal de la cuenta. La cuenta necesita la verificación en dos pasos.

Se envían correos en cinco casos: al crear el administrador (su contraseña temporal), al registrarse (`POST /auth/register` envía a cada usuario nuevo su clave de
API; si falla, solo se anota en el registro), con el botón **Send report** (enviar informe) del panel de
control (`POST /gateway-models/report`), con la alerta de cada hora y con el informe diario: cada noche a las 00:30 (zona horaria del
servidor) el backend envía al administrador la tabla del panel de control del día anterior, de medianoche a
medianoche. El backend debe estar en ejecución a esa hora; un informe perdido o fallido no se vuelve a enviar,
pero **Send report** puede enviar cualquier período.

**Alerta de cada hora:** cada hora en punto, el backend suma las llamadas de cada modelo de la pasarela en la hora
que acaba de terminar (`gateway_response`). Si algún modelo ha fallado más de `MAX_MODEL_INVOCATION_FAILURE` veces o
ha costado más que su `hourly_cost_limit`, el administrador recibe un solo correo con todos esos modelos: el
nombre, qué límite se ha superado, las invocaciones fallidas y correctas, el coste y el límite de coste. El coste de
un modelo cuyo precio se desconoce no se puede comprobar. La alerta se repite cada hora en la que un modelo supere el límite. Las horas que terminan con
el backend detenido no se comprueban.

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
   se envía al modelo elegido con la `api_key` de su proveedor, a través del endpoint del proveedor compatible con
   OpenAI.
3. **Pasar al siguiente**: si el modelo falla, se prueba el siguiente (véase **Errores** más abajo).

| Campo | Significado |
|---|---|
| `query` | La pregunta (omítala cuando `requery` sea true) |
| `session_id` | Continúa una sesión; omítalo para iniciar una (la respuesta devuelve su id) |
| `model_name` | Responde con este modelo de la pasarela. Omítalo para que elija la pasarela: conserva el modelo que eligió antes en la sesión, o clasifica la consulta si no hay ninguno o si la consulta anterior indicaba su modelo |
| `files` | Archivos que se envían con la consulta (véase **Archivos adjuntos** más abajo) |
| `requery` | `true`: vuelve a responder la última consulta de la sesión con otro modelo (`model_name` o, si no se indica, el más barato del mismo tipo que aún no haya recibido esa pregunta); la respuesta anterior se reemplaza cuando responde el modelo nuevo, que pasa a ser el modelo de la sesión |

La respuesta contiene `session_id`, `model_name`, `model_type`, `response` y `queried_models` y, en las
respuestas de imagen, audio y vídeo, `media_url` y `media_mime_type`.

- **Modelos consultados**: la sesión recuerda todos los modelos a los que se envió su última pregunta
  (`queried_models`, en orden; el último es el que respondió), incluidos los que fallaron. Cada nueva consulta
  con `requery` los omite todos; cuando ya se han probado todos los modelos activos del tipo, `/chat` devuelve
  `409`. Una consulta nueva vuelve a empezar la lista con el modelo que la responde.
- **Memoria**: los mensajes y el modelo elegido de cada sesión se guardan en la memoria del backend, no en
  una base de datos: al reiniciar el backend terminan todas las sesiones (un `session_id` antiguo empieza entonces
  una vacía). Use un solo proceso (worker), ya que cada uno tendría sus propias sesiones. Las consultas posteriores de una sesión usan el mismo modelo, salvo que indiquen uno con `model_name`. Las sesiones son propias de
  cada usuario.
- **Proveedores**: a cada modelo se lo llama en la `external_url` de su proveedor, con la `api_key` de este
  (consulte [Proveedores de LLM](#proveedores-de-llm)). Sirve cualquier API que acepte las chat completions de
  OpenAI.
- **Imágenes, audio y vídeo**: el archivo generado se guarda en `media/user-<id>/` (ignorado por git) y
  `media_url` es su ruta: `GET /chat/media/<file>` con la clave de API del mismo usuario. Los archivos nunca se
  eliminan automáticamente. Los modelos de Google (por ejemplo, `gemini-3.1-flash-image`,
  `gemini-3.8-flash-tts`, `gemini-omni-1.2-flash`) usan la API Interactions de Gemini; a los demás proveedores
  se los llama mediante los endpoints de imágenes y audio de OpenAI. El vídeo solo funciona con modelos de
  Google. Los modelos de voz leen el texto palabra por palabra, así que `LLM_MODEL` escribe primero lo que hay
  que decir (sin `LLM_API_KEY`, se lee en voz alta la propia consulta). Las llamadas de imagen y audio se
  detienen a los 3 minutos, y las de vídeo a los 5 aproximadamente.
- **Archivos adjuntos**: `POST /chat/files?name=<nombre original>`, con el propio archivo como cuerpo de la
  petición, guarda un archivo y devuelve su `file_name`, `name` y `mime_type`; ponga ese objeto en `files` de
  `POST /chat`. Se admiten archivos de texto (hasta 1 MB), imágenes PNG, JPEG o WebP y audio MP3 o WAV (hasta
  10 MB cada uno), con un máximo de 5 archivos y 14 MB por consulta. También se guardan en `media/user-<id>/`.
  Para modificar una imagen, adjúntela y describa el cambio; los cambios posteriores de la sesión se aplican a
  la imagen más reciente. Las imágenes se pueden modificar con modelos de Google y de OpenAI (`gpt-image`).
  Una consulta con archivos siempre se clasifica, y la pasarela solo elige modelos cuyos
  `input_types` incluyan los tipos de los archivos adjuntos (los de texto sirven con cualquier modelo); un modelo indicado con `model_name` siempre se
  prueba.
- **Varios tipos**: una sesión conserva su modelo, pero, si ese modelo tiene varios tipos, cada consulta se
  clasifica para elegir con cuál de ellos responder.
- **Errores**: si un modelo devuelve un error, agota el tiempo de espera o no se puede llamar (su proveedor no tiene
  clave de API o URL), la pasarela prueba el siguiente modelo activo más barato del mismo tipo que pueda leer los
  archivos adjuntos, hasta que uno responda. También se aplica a un modelo indicado con `model_name`. El modelo que
  responde pasa a ser el de la sesión, y `queried_models` muestra cuáles se han probado. Solo si fallan todos los
  modelos adecuados devuelve `/chat` un `502` con los motivos; la consulta permanece en la sesión para poder repetirla con otro modelo, y la sesión conserva el
  último modelo que respondió. Si falla una consulta con `requery`, se conserva la respuesta anterior.
  Cualquier otro error (modelo desconocido, ningún modelo del tipo necesario...) deja la sesión sin cambios.
- **Respuestas**: cada llamada a un modelo añade una fila a `gateway_response` (clave externa `llm_model_id` a
  `llm_models`): `created_at`, `successful` (verdadero o falso), `error` (por qué falló, resumido en 2 frases como
  máximo y con la clave de API enmascarada; vacío si tuvo éxito), y `input_tokens`, `output_tokens` (sin los tokens
  de razonamiento) y `text_reasoning_output_tokens`, según los comunica el proveedor (vacíos si no comunica ninguno
  o si la llamada falló). Al quitar un modelo de la pasarela se conservan sus filas; al eliminar el modelo LLM se
  eliminan. Los chats solo ponen la fila en una cola y un único hilo la guarda en la base de datos, así que una fila
  puede aparecer un momento después de la respuesta. Al detener el backend se guarda antes el resto de la cola; si se
  fuerza su cierre, esas filas se pierden.

```bash
curl -X POST http://127.0.0.1:8080/chat \
  -H "Authorization: Bearer <api_key>" -H "Content-Type: application/json" \
  -d '{"query": "Explica la recursividad en un párrafo"}'
```

Para modificar una imagen, súbala y use el `file_name` devuelto:

```bash
curl -X POST "http://127.0.0.1:8080/chat/files?name=gato.png" \
  -H "Authorization: Bearer <api_key>" -H "Content-Type: application/octet-stream" --data-binary @gato.png

curl -X POST http://127.0.0.1:8080/chat \
  -H "Authorization: Bearer <api_key>" -H "Content-Type: application/json" \
  -d '{"query": "Pon el fondo azul", "files": [{"file_name": "<file_name>", "name": "gato.png"}]}'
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
guarda en `env/.env`. La contraseña temporal se envía por correo al administrador con una breve explicación. Si
el [correo](#correo-electrónico) no está configurado o no se puede enviar, el mismo texto se escribe en
`email/<correo del administrador>.txt`. El instalador indica cuál de los dos casos se ha dado. En la base de datos se guarda su hash. Para terminar la
configuración:

1. `POST /auth/login` con el correo del administrador y la contraseña temporal. La respuesta contiene la clave
   de API del administrador y `"password_change_required": true`.
2. `POST /auth/change-password` con esa clave de API. Se guarda el hash de la contraseña nueva y se elimina el
   archivo con la contraseña temporal, si existe.

Hasta que se cambie la contraseña, la clave de API del administrador solo funciona con
`/auth/change-password`. Para crear el administrador sin el instalador, ejecute
`python -m ez_llm_gateway.install --admin-email <correo>`. Si ya existe un administrador, no se crea otro.

**Los demás usuarios** se registran por sí mismos y siempre reciben el rol `user`. Si el
[correo](#correo-electrónico) está configurado, también se les envía su clave de API.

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
| `provider_id` | El proveedor del modelo: una clave externa a `llm_providers` (consulte [Proveedores de LLM](#proveedores-de-llm)) |
| `input_cost` | Precio en USD por 1 millón de tokens de entrada (double); vacío si se desconoce o no se cobra por token |
| `output_cost` | Precio en USD por 1 millón de tokens de salida (double); vacío si se desconoce o no se cobra por token |
| `text_reason_output_cost` | Precio en USD por 1 millón de tokens de salida de razonamiento de texto (double, 0 de forma predeterminada); `output_cost` no cubre estos tokens |
| `hourly_cost_limit` | Límite en USD para una hora de llamadas (double; de forma predeterminada, `DEFAULT_HOURLY_COST_LIMIT`). No detiene el modelo: el administrador recibe un correo cuando se supera |
| `model_types` | Lista de todos los tipos de salida que el modelo puede producir, al menos uno de `text`, `image`, `audio` y `video`, por ejemplo `["text", "image"]` |
| `input_types` | Lista de lo que el modelo puede leer: `text` (siempre incluido, el valor predeterminado), `image` y `audio`. La pasarela la usa para elegir un modelo cuando la consulta lleva archivos adjuntos |
| `status` | `active` (activo), `inactive` (inactivo: obsoleto o retirado) o `paused` (en pausa: desactivado temporalmente). La pasarela solo elige modelos activos; trata igual los otros dos |

Los modelos proceden de `init_files/llm_models.json`, una lista de modelos con los campos anteriores, salvo que
cada uno indica su proveedor con `provider_name` y `external_url` en lugar de `provider_id`. Los proveedores que
aún no existen se añaden, sin clave de API (los archivos nunca contienen claves). Los archivos antiguos con
`model_url` siguen funcionando: un modelo que ya está en la tabla conserva su proveedor, y para los demás se usa un
proveedor con el nombre del host de la URL, cuya URL externa hay que introducir. Si el archivo no tiene
`input_types`, los modelos nuevos solo reciben `text`. El archivo lo importa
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
| `GET /llm-models` | clave de API del administrador | ninguno | Todos los modelos, sea cual sea su estado, ordenados por `model_name` |
| `GET /llm-models/active` | clave de API | ninguno | Los modelos activos (los que se pueden añadir a la pasarela), ordenados por `model_name` |
| `POST /llm-models` | clave de API del administrador | todos estos campos: `model_name`, `model_description`, `provider_id`, `input_cost`, `output_cost`, `text_reason_output_cost`, `hourly_cost_limit`, `model_types`, `input_types`, `status` (los costes son números ≥ 0, 0 de forma predeterminada, o `DEFAULT_HOURLY_COST_LIMIT` para `hourly_cost_limit`; `input_cost` y `output_cost` pueden ser `null`) | `201` con el modelo nuevo; `409` si ya hay un modelo con ese nombre |
| `POST /llm-models/export` | clave de API del administrador | ninguno | `201` con `file_name` y `exported` (número de modelos). Escribe todos los modelos, sin su `id`, en `model_exports/llm_models_<YYYYMMDD_HHMMSS_mmm>.json` (hora local) en la carpeta de la aplicación |
| `POST /llm-models/import` | clave de API del administrador | una lista de modelos en el formato de exportación | `added` y `updated` (recuentos de añadidos y actualizados). Los modelos se identifican por `model_name`: los nuevos se añaden, los existentes se actualizan (si se omite un coste, conserva su valor) y los demás no se tocan. Todo o nada: `422` si una entrada no es válida, `400` si un nombre está repetido |
| `GET /llm-models/{id}` | clave de API del administrador | ninguno | Un modelo, o `404` |
| `PUT /llm-models/{id}` | clave de API del administrador | todos estos campos: `model_name`, `model_description`, `provider_id`, `input_cost`, `output_cost`, `text_reason_output_cost`, `hourly_cost_limit`, `model_types`, `input_types`, `status` | El modelo actualizado; `404` si no existe, `409` si otro modelo tiene ese nombre |
| `POST /llm-models/{id}/test` | clave de API del administrador | ninguno | `successful` y, si ha fallado, un `error` breve. Envía al modelo una consulta fija muy sencilla con la `api_key` de su proveedor, que el proveedor cobra; los modelos de imagen, audio y vídeo generan un archivo pequeño, que se descarta. `404` si no existe |
| `DELETE /llm-models/{id}` | clave de API del administrador | ninguno | `204`, se elimina la fila; `404` si no existe, `409` si el modelo está en la pasarela (quítelo primero de ella) |

Cada modelo tiene `id`, `model_name`, `model_description`, `provider_id`, `provider_name`, `external_url`, `input_cost`, `output_cost`,
`text_reason_output_cost`, `hourly_cost_limit`, `model_types`, `input_types` y `status`. `PUT` sirve para corregir un modelo y para cambiar su
estado. La importación al arrancar nunca sobrescribe esos cambios, porque solo rellena una tabla vacía;
`POST /llm-models/import` sí los sobrescribe en los modelos de su lista.

## Proveedores de LLM

La tabla `llm_providers` contiene las empresas cuyos modelos están en `llm_models`: `id`, `provider_name`
(único), `external_url` (la URL base de la API del proveedor compatible con OpenAI, donde se llama a sus
modelos, por ejemplo `https://api.openai.com/v1`) y `api_key`, la clave con la que se llama a todos los
modelos del proveedor. Se guarda en la base de datos tal como se introduce, porque hay que enviarla al proveedor,
y la API nunca la devuelve.

| Endpoint | Autorización | Cuerpo | Resultado |
|---|---|---|---|
| `GET /llm-providers` | clave de API del administrador | ninguno | Todos los proveedores, ordenados por nombre: `id`, `provider_name`, `external_url`, `has_api_key` |
| `POST /llm-providers` | clave de API del administrador | `provider_name`, `external_url`, `api_key` opcional | `201` con el proveedor nuevo; `409` si el nombre ya está en uso |
| `GET /llm-providers/{id}` | clave de API del administrador | ninguno | Un proveedor, o `404` |
| `PUT /llm-providers/{id}` | clave de API del administrador | `provider_name`, `external_url`, `api_key` opcional (si se omite, se conserva la guardada; vacía, se elimina) | El proveedor actualizado; `404` si no existe, `409` si el nombre ya está en uso |
| `DELETE /llm-providers/{id}` | clave de API del administrador | ninguno | `204`; `404` si no existe, `409` mientras tenga modelos |

## Modelos de la pasarela

El administrador elige qué modelos de `llm_models` (consulte [Datos de los LLM](#datos-de-los-llm)) ofrece la
pasarela. Se guardan en la tabla `gateway_models`: una clave externa a `llm_models`. Se los
llama con la `api_key` de su [proveedor](#proveedores-de-llm), que debe guardarse antes (`400` en caso contrario).
Un modelo solo se puede añadir una vez.

Para obtener la clave de cada proveedor, consulte
[Cómo obtener las claves de API de los proveedores](docs/api_keys.es.md).

| Endpoint | Autorización | Cuerpo | Resultado |
|---|---|---|---|
| `GET /gateway-models` | clave de API | ninguno | Lista de `id`, `model_name`, `model_description`, `provider_id`, `provider_name`, `external_url`, `input_cost`, `output_cost`, `text_reason_output_cost`, `hourly_cost_limit`, `model_types`, `input_types`, `status` |
| `POST /gateway-models` | clave de API del administrador | `model_name` | `201` con la nueva entrada de la lista |
| `DELETE /gateway-models/{model_name}` | clave de API del administrador | ninguno | `204` |
| `GET /gateway-models/metrics?start=<ISO 8601>&end=<ISO 8601>` | clave de API del administrador | `start` opcional (incluido; de forma predeterminada, la medianoche de hoy en la zona horaria del servidor) y `end` opcional (excluido; de forma predeterminada, el momento actual) | Por cada modelo de la pasarela, en ese período: `model_name`, `successful_invocations`, `failed_invocations` (ceros si no se ha llamado), `cost` (USD: tokens de entrada × `input_cost` + tokens de salida × `output_cost` + tokens de salida de razonamiento de texto × `text_reason_output_cost`, con los costes por 1M de tokens; `null` si se usaron tokens con un coste desconocido). `422` si el inicio no es anterior al fin |
| `POST /gateway-models/report?start=<ISO 8601>&end=<ISO 8601>` | clave de API del administrador | `start` y `end` opcionales, como arriba | Envía las métricas del período en una tabla al correo del administrador que lo llama y devuelve `email`, la dirección. Las horas se muestran en el desfase horario con el que se indican. `503` si el [correo](#correo-electrónico) no está configurado, `502` si falla el envío |
| `GET /gateway-models/errors?model_name=<name>` | clave de API del administrador | `start` y `end` opcionales, como arriba | Los errores de ese modelo de la pasarela en el período, cada mensaje distinto una sola vez, primero los más recientes: `error`, `count`, `last_at` (`404` si no está en la pasarela) |

- Solo se pueden añadir modelos cuyo estado en `llm_models` sea `active` (`400` en caso contrario; `404` si el
  nombre no está en `llm_models`; `409` si ya se ha añadido).
- La lista combina `gateway_models` con `llm_models`. Si un modelo añadido se desactiva o se pone en pausa más tarde,
  permanece en la lista con `status: inactive` o `paused`.
- La lista se guarda en una caché en memoria. La caché se vacía cada vez que se confirma un cambio en
  `gateway_models`, `llm_models` o `llm_providers`. Con varios procesos de uvicorn, cada uno tiene su propia caché.

Ejemplo:

```bash
curl -X POST http://127.0.0.1:8080/gateway-models \
  -H "Authorization: Bearer <admin api_key>" \
  -H "Content-Type: application/json" \
  -d '{"model_name": "gpt-4o-mini"}'
```

## Ejecución de las pruebas

La prueba de conectividad comprueba que la aplicación puede crear la base de datos configurada en
`env/.env` y conectarse a ella. Desde la raíz del proyecto, con el entorno virtual activo:

```bash
pytest
```

La prueba de rendimiento ejecuta muchos hilos simultáneos que envían varias consultas distintas cada uno a través de la API
de chat. Después muestra una tabla como la del panel, la duración de la prueba y los tiempos de respuesta, en
milisegundos:

```bash
pytest tests/performance_test.py
```

Crea `db/ez_llm_gateway_test.db` a partir de `init_files/llm_models.json`, sobrescribiendo la de la ejecución
anterior, y no toca su propia base de datos. No se llama a ningún proveedor: un modelo simulado espera unos
segundos y devuelve texto aleatorio, o un error 404 en 1 de cada 20 llamadas a un modelo. Las constantes del
principio del archivo fijan el número de hilos y de consultas, el tiempo de espera y la longitud de los textos. `pytest` sin
argumentos no la ejecuta.

## Publicación en PyPI

```bash
python -m build                 # crea dist/*.whl y dist/*.tar.gz
python -m twine upload dist/*   # necesita una cuenta de PyPI y un token de API
```

Aumente `__version__` en `src/ez_llm_gateway/__init__.py` antes de cada versión.
