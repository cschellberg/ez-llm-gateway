[English](README.md) | **Español**

# EZ LLM Gateway

Una pequeña pasarela autoalojada que se sitúa delante de los proveedores de LLM alojados. Los
usuarios conversan a través de una sola API (o de la interfaz web); la pasarela clasifica cada
consulta, elige el modelo adecuado más barato de los que el administrador ha puesto a disposición,
llama al proveedor y registra las invocaciones, los errores, el uso de tokens y el coste.

El repositorio tiene dos partes:

| Carpeta | Qué es | Detalles |
|---|---|---|
| [`backend/ez_llm_gateway`](backend/ez_llm_gateway/README.es.md) | API en Python: FastAPI, Pydantic, SQLAlchemy 2.0, LangChain, LangGraph | [README del backend](backend/ez_llm_gateway/README.es.md) |
| [`frontend`](frontend/README.es.md) | Interfaz web: React 19 + TypeScript, compilada con Vite | [README del frontend](frontend/README.es.md) |

## Funcionalidades

- **Cuentas y claves de API**: los usuarios se registran por sí mismos; cada petición lleva una clave
  de API (`Authorization: Bearer <api_key>`). El instalador crea el administrador, que debe
  reemplazar una contraseña temporal en su primer inicio de sesión.
- **Catálogo de modelos LLM** (`llm_models`): se importa de `init_files/llm_models.json` cuando la
  tabla está vacía y después lo mantiene el administrador (añadir, editar, eliminar, filtrar por
  tipo). Cada modelo tiene un tipo (texto, imagen, audio, vídeo), un estado y costes de entrada y de
  salida en USD por 1M de tokens.
- **Modelos de la pasarela**: el administrador elige qué modelos del catálogo ofrece la pasarela. La
  clave de API se guarda una vez por proveedor (la API nunca la devuelve).
- **Chat**: un grafo de estados de LangGraph clasifica el tipo de la consulta, usa el modelo activo
  más barato de ese tipo que haya en la pasarela y mantiene la conversación por sesión. Si un modelo
  falla, se prueba el siguiente más barato. **Submit to
  another model** (enviar a otro modelo) repite la misma pregunta con un modelo que aún no la haya
  respondido.
- **Panel de control**: por cada modelo de la pasarela, las invocaciones correctas y fallidas, los
  errores y el coste (tokens × coste por 1M de tokens) entre una fecha y hora de inicio y otra de fin,
  de forma predeterminada desde las 12 de la noche de hoy hasta ahora.
- **Documentación de la API**: Swagger UI en `/docs`, con una copia incluida en el repositorio en
  [`backend/ez_llm_gateway/docs/openapi.json`](backend/ez_llm_gateway/docs/openapi.json).

## Cómo encajan las piezas

```
Navegador ──> Servidor de desarrollo de Vite (puerto 3000) ──proxy /auth, /gateway-models, /llm-models, /chat──> Backend FastAPI (puerto 8080)
                                                                                                                      │
                                                                             SQLite / PostgreSQL / MySQL  <───────────┤
                                                              Proveedores de LLM (API compatibles con OpenAI) <───────┘
```

El navegador solo se comunica con el servidor de desarrollo del frontend, que reenvía las llamadas a
la API al backend, por lo que el backend no necesita configurar CORS.

## Estructura del repositorio

```
ez-llm-gateway/
├── README.md                    # versión en inglés de este archivo
├── README.es.md                 # este archivo
├── backend/
│   └── ez_llm_gateway/          # raíz del backend (ejecute aquí los comandos del backend)
│       ├── src/ez_llm_gateway/  # el paquete de Python (controllers, db, graph, ...)
│       ├── init_files/          # llm_models.json, los modelos iniciales
│       ├── scripts/             # install.sh / install.ps1
│       ├── techspecs/           # las especificaciones a partir de las que se construye el proyecto
│       ├── docs/openapi.json    # descripción OpenAPI de la API
│       ├── tests/               # pytest
│       ├── env/.env             # configuración y secretos (ignorado por git, lo escribe el instalador)
│       └── db/                  # base de datos SQLite (opción predeterminada)
└── frontend/                    # aplicación React (ejecute aquí los comandos del frontend)
    └── src/                     # páginas, cliente de la API, estilos
```

## Inicio rápido

Requisitos: **Python 3.11+** y **Node.js 20.19+ (o 22.12+)**.

**1. Instale el backend.** El instalador crea un entorno virtual; pide el correo electrónico del
administrador, el host y el puerto, la base de datos, la clave del LLM que se usa para clasificar las
consultas del chat y el servidor de correo; escribe `env/.env`; crea la base de datos; importa los modelos LLM iniciales y crea
el usuario administrador.

```bash
cd backend/ez_llm_gateway
./scripts/install.sh                                              # macOS / Linux / Git Bash
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1    # Windows PowerShell
```

**2. Inicie el backend** (desde `backend/ez_llm_gateway`):

```bash
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
python src/main.py                 # http://127.0.0.1:8080, comprobación de estado en /health
```

Las dependencias solo están en `.venv`, así que, si no lo activa, `python` no puede encontrarlas
(`No module named 'uvicorn'`). Para no tener que activarlo, ejecute `.venv/bin/python src/main.py`
(Windows: `.\.venv\Scripts\python.exe src\main.py`).

**3. Inicie el frontend** (en otra terminal):

```bash
cd frontend
npm install
npm run dev                        # http://localhost:3000
```

**4. Inicie sesión como administrador.** Si configuró el correo en el instalador, recibirá la contraseña temporal
por correo; si no, está en
`backend/ez_llm_gateway/email/<correo del administrador>.txt`. Inicie sesión con ella en
<http://localhost:3000>; se le pedirá que elija una contraseña nueva y el archivo, si existe, se eliminará.
Después, guarde las claves de API de sus proveedores en **Providers**, añada modelos a la pasarela y empiece a
chatear.

## Desarrollo

| Tarea | Dónde | Comando |
|---|---|---|
| Ejecutar el backend con recarga automática | `backend/ez_llm_gateway` | `python src/main.py --reload` |
| Ejecutar la prueba del backend | `backend/ez_llm_gateway` | `pytest` |
| Regenerar el archivo OpenAPI | `backend/ez_llm_gateway` | `python -m ez_llm_gateway.export_openapi` |
| Compilar el frontend | `frontend` | `npm run build` |
| Analizar el frontend con el linter | `frontend` | `npm run lint` |

Los secretos (`env/`) y el archivo con la contraseña del administrador (`email/`) están excluidos de
git. Consulte el [README del backend](backend/ez_llm_gateway/README.es.md) para ver la configuración,
la referencia completa de la API y el empaquetado, y el [README del frontend](frontend/README.es.md)
para ver todas las pantallas.

## Licencia

Copyright (c) 2026 SuccinctSolutions. Se puede usar, modificar y compartir libremente, pero no revender
a terceros. Consulte [LICENSE](LICENSE) (en inglés) para ver las condiciones y los datos de contacto.
