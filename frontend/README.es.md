[English](README.md) | **Español**

# EZ LLM Gateway – Frontend

Interfaz de usuario en React + TypeScript para EZ LLM Gateway, compilada con Vite. Incluye las
pantallas de autorización, la ventana de chat y, para el administrador, las pantallas de modelos de la
pasarela, el editor de modelos LLM y el panel de control.

La interfaz está en inglés, así que los nombres de botones y pantallas aparecen aquí tal como se ven,
con su traducción cuando hace falta.

### Pantallas de autorización

- **Log in** (iniciar sesión, `/login`): correo electrónico y contraseña. Si los datos son correctos, la
  clave de API se guarda en el localStorage del navegador. Si la cuenta aún tiene una contraseña
  temporal (el primer inicio de sesión del administrador), se pasa directamente a la pantalla de cambio
  de contraseña.
- **Register** (registrarse, `/register`): correo electrónico y contraseña (al menos 8 caracteres,
  introducida dos veces). Al completarse, la nueva clave de API se muestra y se guarda en localStorage;
  el backend también la envía por correo si lo tiene configurado.
- **Change password** (cambiar la contraseña, `/change-password`): contraseña actual (o temporal) y
  contraseña nueva, introducida dos veces. El backend verifica la contraseña actual antes de guardar la
  nueva.

Al cerrar sesión (arriba a la derecha) se elimina la clave de API guardada.

### Ventana de chat

**Chat** (`/chat-window`, en la cabecera para cualquier usuario con la sesión iniciada): escriba una
consulta en el cuadro de texto y haga clic en **Submit** (enviar), o pulse Intro; Mayús+Intro añade una
línea nueva. La consulta va al grafo de estados del backend (`POST /chat`), que elige el modelo adecuado
más barato de la pasarela para la primera consulta y lo sigue usando. Para elegir usted el modelo,
selecciónelo en la lista desplegable **Model** (modelo), que muestra todos los modelos activos de la pasarela con
sus tipos: sus consultas irán a él hasta que cambie la selección. Al volver a **Automatic** (automático, la
opción predeterminada), la pasarela clasifica la siguiente consulta y vuelve a elegir. La conversación y las respuestas
aparecen en la sección situada encima del cuadro de texto, con el modelo que respondió a cada una. Las
imágenes, el audio y el vídeo se muestran o se reproducen ahí mismo, con un enlace **Download**
(descargar).

**Attach files** (adjuntar archivos) añade a la consulta hasta 5 archivos de texto, imagen (PNG, JPEG, WebP)
o audio (MP3, WAV) (`POST /chat/files`). Para modificar una imagen, adjúntela y describa el cambio; después
puede seguir pidiendo cambios sobre el resultado sin volver a adjuntarla.

**Submit to another model** (enviar a otro modelo) repite la última consulta con el modelo
seleccionado en la lista o, si no hay ninguno o ya la ha recibido, con el modelo más barato del mismo tipo que aún no la haya recibido; la respuesta nueva reemplaza a la anterior e indica a qué
otros modelos se consultó, y el chat sigue usando el modelo nuevo. Si un modelo falla, la pasarela
prueba por sí misma el siguiente modelo adecuado más barato; si fallan todos, la consulta permanece en el chat (marcada como "No answer", sin respuesta) para que pueda enviarla a otro modelo.

El backend recuerda la conversación hasta que se reinicia, así que las preguntas de seguimiento tienen contexto. **New chat**
(chat nuevo) empieza de cero con una sesión nueva (y la lista vuelve a **Automatic**). Los errores aparecen
en rojo y la consulta fallida vuelve al cuadro de texto. Al recargar la página también se inicia un chat
nuevo.

### Pantallas de modelos de la pasarela (solo para el administrador)

Aparecen en la cabecera como **Gateway models** cuando el administrador ha iniciado sesión. Los demás
usuarios ven un mensaje que indica que la pantalla es solo para el administrador (el backend también
rechaza sus peticiones).

- **Gateway models** (modelos de la pasarela, `/admin/models`): una tabla con los modelos de la pasarela,
  cada uno con un botón **Delete** (eliminar) que lo quita de la pasarela.
- **Add gateway model** (añadir un modelo a la pasarela, `/admin/models/add`): una tabla en la parte
  superior muestra los modelos que ya están en la pasarela (nombre, tipos y costes de entrada, de salida y
  de razonamiento por 1M de tokens); los modelos que guarde se añaden a ella de inmediato. Debajo, elija un
  modelo en la lista desplegable, que solo incluye los modelos activos que aún no están en la pasarela,
  cada uno con sus costes. Está agrupada por tipo (texto, imagen, audio, vídeo) y, dentro de cada grupo,
  ordenada del más barato al más caro, por coste de entrada y luego por coste de salida (por 1M de tokens);
  un modelo con varios tipos aparece en cada uno de ellos. Los modelos con algún coste desconocido van al
  final. Los modelos cuyos costes de entrada, salida y razonamiento son todos 0 llevan “(free)” (gratis)
  después del nombre. La descripción, el coste y el proveedor del modelo elegido, con la URL de la API de este,
  aparecen debajo de la lista. Su proveedor debe tener una clave de API guardada (pantalla **Providers**); después, haga clic en
  **Save** (guardar), o en **Cancel** (cancelar) para volver a la lista. Los errores (por ejemplo, que el
  modelo ya esté en la pasarela) aparecen en rojo; cuando se guarda correctamente se muestra “Model
  successfully saved to gateway.” en verde.

Los modelos proceden de la tabla `llm_models` del backend, que este rellena con su
`init_files/llm_models.json` cuando la tabla está vacía. Si la lista desplegable está vacía, busque un
error de importación en el registro del backend.

### Editor de modelos LLM (solo para el administrador)

Aparece en la cabecera como **LLM models** cuando el administrador ha iniciado sesión. Úselo para mantener
los modelos.

- **LLM models** (modelos LLM, `/admin/llm-models`): una tabla con todos los modelos de la tabla
  `llm_models` del backend (activos, inactivos y en pausa), con sus tipos, su estado y sus costes de entrada, de
  salida y de razonamiento por 1M de tokens (“—” si se desconocen).
  - **Type** (tipo), la lista desplegable situada encima de la tabla, limita la lista a los modelos que
    pueden producir texto, imagen, audio o vídeo; empieza en **All types** (todos los tipos), que muestra
    todos los modelos.
  - **All models** (todos los modelos, la opción predeterminada) y **Active only** (solo activos), junto a la
    lista **Type**, permiten ver todos los modelos o solo los activos; los dos filtros se aplican a la vez.
  - **Add model** (añadir un modelo, `/admin/llm-models/add`) abre el formulario vacío: **Save** añade el
    modelo (se rechaza un nombre que ya esté en uso) y vuelve a la lista.
  - **Edit** (editar), en cada fila, abre el modelo para modificarlo.
  - **Duplicate** (duplicar), en cada fila (`/admin/llm-models/<id>/duplicate`), abre el formulario para
    añadir un modelo con los valores de ese modelo: cambie el nombre y todo lo que sea distinto, y **Save**
    lo añade como un modelo nuevo.
  - **Test** (probar), en cada fila, abre una ventana emergente: haga clic en **Submit** (enviar) para mandar al
    modelo una consulta muy sencilla con la clave de API guardada para su proveedor. Muestra **Successful**
    (correcto) en verde o **Unsuccessful** (fallido) en rojo, con el motivo. El proveedor
    cobra la consulta. **Close** (cerrar) cierra la ventana.
  - **Inactivate** (desactivar), en la fila de un modelo activo o en pausa, cambia su estado a inactivo de inmediato: la
    pasarela ya no lo elige para chats nuevos y no se puede añadir a ella. Si ya está en la pasarela, sigue en ella
    marcado como inactivo, pero ya no aparece en la lista **Model** del chat. Los chats que ya lo usan lo conservan. Para volver a activarlo, cambie
    su estado en **Edit**.
  - **Pause** (pausar), en la fila de un modelo activo, lo desactiva por un tiempo: su estado pasa a ser en pausa, que
    tiene el mismo efecto que inactivo, pero indica que el modelo volverá a usarse. **Resume** (reanudar) lo vuelve a
    activar.
  - **Delete** (eliminar), en cada fila, pregunta "Delete permanently?" (¿eliminar definitivamente?) en la
    propia fila; **Yes, delete** (sí, eliminar) quita el modelo de `llm_models` y **Cancel** lo conserva.
    Si un modelo está en la pasarela, primero hay que quitarlo de ella.
  - **Export** (exportar) guarda todos los modelos, sean cuales sean los filtros, en
    `model_exports/llm_models_<fecha y hora>.json` en la carpeta del backend y muestra el nombre del archivo.
  - **Import** (importar) abre un cuadro de diálogo para elegir un archivo JSON con ese mismo formato, como
    una exportación o el `llm_models.json` del backend. Los modelos con un nombre nuevo se añaden, los que
    ya existen se actualizan y los que no están en el archivo se quedan como están. Si alguna entrada no es
    válida, no se importa nada y se muestran los errores.
- **Edit LLM model** (editar un modelo LLM, `/admin/llm-models/<id>`): todos los campos del modelo (el ID es
  de solo lectura). Elija su proveedor en la lista **Provider**. En **Output types** (tipos de salida), marque todos los tipos de salida que el modelo puede producir (al
  menos uno), y en **Input types** (tipos de entrada), lo que puede leer (el texto siempre está marcado): para
  los archivos adjuntos, la pasarela solo elige modelos que puedan leerlos. Los costes de entrada y de salida son números en USD por 1M de tokens (0 en un modelo nuevo);
  deje uno vacío si se desconoce o si el modelo no se cobra por token (por ejemplo, si se cobra por imagen).
  El coste de salida del razonamiento de texto es el precio de los tokens de razonamiento (0 de forma
  predeterminada). **Hourly cost limit** (límite de coste por hora) son los USD que el modelo puede costar en una hora
  antes de que el administrador reciba un correo; vacío significa el `DEFAULT_HOURLY_COST_LIMIT` del backend. **Save** guarda los cambios y vuelve a la lista, donde un mensaje verde lo confirma (los
  errores, como un nombre que ya usa otro modelo, aparecen en rojo). **Cancel** vuelve a la lista.

El backend importa su archivo `llm_models.json` por sí mismo solo cuando la tabla está vacía, así que un
reinicio nunca sobrescribe estos cambios; **Import** sí los sobrescribe en los modelos que estén en el
archivo.

### Proveedores (solo para el administrador)

Aparece en la cabecera como **Providers** cuando el administrador ha iniciado sesión.

- **Providers** (proveedores, `/admin/providers`): todos los proveedores, cada uno con un botón **Edit** (editar) y
  otro **Delete** (eliminar), que pide confirmación. No se puede eliminar un proveedor que aún tenga modelos LLM.
  **Add provider** (añadir un proveedor) está en la parte superior.
- **Add / Edit provider** (`/admin/providers/add`, `/admin/providers/<id>`): el nombre, la URL externa (la URL base de la API
  del proveedor compatible con OpenAI, a la que se envían las consultas) y la clave
  de API. La clave guardada nunca se muestra: deje el campo vacío para conservarla o marque la casilla para
  eliminarla.

### Panel de control (solo para el administrador)

**Dashboard** (`/admin/dashboard`, en la cabecera cuando el administrador ha iniciado sesión): una tabla con
todos los modelos de la pasarela, sus invocaciones correctas, sus invocaciones fallidas (en rojo si hay
alguna) y su coste en el período elegido. **Start date** (inicio) y **End date** (fin) son una fecha y
hora en su hora local: de forma predeterminada, hoy a las 12 de la noche y el momento actual. Al cambiar una se
vuelve a cargar la tabla; mientras no cambie el fin, **Refresh** lo adelanta al momento actual. El coste es tokens de entrada × coste de entrada, más
tokens de salida × coste de salida, más tokens de razonamiento × coste de razonamiento, por 1M de tokens (“—” si se
desconoce el precio del modelo). Los modelos con invocaciones fallidas tienen un botón **View errors** (ver errores);
muestra los errores del modelo en el período en una tabla al final del panel, cada mensaje distinto una sola vez, con
su recuento y la última vez que se produjo, y se cierra con **Close** (cerrar). Todo procede de las consultas del chat
(`POST /chat`). **Refresh** (actualizar) vuelve a cargar los números. **Send report** (enviar
informe) envía la tabla del período elegido al correo del administrador que ha iniciado sesión; el backend
debe tener configurado el correo.

## Requisitos

- Node.js 20.19 o posterior (o 22.12+)
- El backend en ejecución en el puerto 8080. Consulte el
  [README del backend](../backend/ez_llm_gateway/README.es.md).

## Instalación

```bash
cd frontend
npm install
```

## Ejecución

Inicie primero el backend y después ejecute:

```bash
npm run dev
```

Abra <http://localhost:3000>.

El frontend se ejecuta en el puerto **3000**. El servidor de Vite reenvía al backend, en el puerto **8080**,
todas las peticiones que empiezan por `/auth`, `/gateway-models`, `/llm-models`, `/llm-providers`, `/chat/files` y `/chat/media/`, además de
la propia `/chat`, de modo que el navegador solo se comunica con el puerto 3000 y el backend no necesita
configurar CORS. Para usar un backend en otra dirección, defina `BACKEND_URL`:

```bash
BACKEND_URL=http://127.0.0.1:9000 npm run dev                     # macOS / Linux / Git Bash
$env:BACKEND_URL="http://127.0.0.1:9000"; npm run dev             # Windows PowerShell
```

## Otros comandos

```bash
npm run build     # comprueba los tipos y compila en dist/
npm run preview   # sirve la aplicación compilada en el puerto 3000 (también reenvía las rutas de la API al backend)
npm run lint      # analiza el código con oxlint
```

## Estructura del código

```
src/
├── main.tsx              # punto de entrada
├── App.tsx               # cabecera, navegación, elige la pantalla según la URL actual
├── pages/                # Login, Register, ChangePassword, GatewayModels, AddGatewayModel,
│                         # LlmModels, TestModelDialog, EditLlmModel, Providers, EditProvider, Chat, Dashboard
│                         # (admin.tsx: restringe el acceso al administrador)
├── api.ts                # llamadas al backend (/auth, /gateway-models, /llm-models, /llm-providers, /chat)
├── session.ts            # usuario con la sesión iniciada y clave de API en localStorage
├── navigation.ts, Link.tsx  # enrutamiento mínimo en el cliente
├── components.tsx        # campo de formulario, alerta, cuadro de la clave de API
├── pricing.ts            # formato de los costes, etiqueta (free), orden del más barato al más caro
└── index.css             # estilos (claro y oscuro)
```
