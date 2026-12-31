**English** | [Español](README.es.md)

# EZ LLM Gateway – Frontend

React + TypeScript user interface for the EZ LLM Gateway, built with Vite. It has the
authorization screens, the chat window, the admin's gateway model screens, the admin's LLM
model editor and the admin dashboard.

### Authorization screens


- **Log in** (`/login`): email and password. On success the API key is stored in the browser's
  localStorage. If the account still has a temporary password (the admin's first login), you are
  sent straight to the change password screen.
- **Register** (`/register`): email and password (at least 8 characters, entered twice). On success
  the new API key is shown and stored in localStorage; the backend also emails it if its mail settings are set.
- **Change password** (`/change-password`): current (or temporary) password and new password,
  entered twice. The backend verifies the current password before saving the new one.

Signing out (top right) removes the stored API key.

### Chat window

**Chat** (`/chat-window`, in the header for any signed-in user): type a query in the text box and
click **Submit** (or press Enter; Shift+Enter adds a new line). The query goes to the backend's
state graph (`POST /chat`), which picks the cheapest suitable gateway model for the first query and
keeps using it. To choose the model yourself, pick it in the **Model** dropdown, which lists every active model in
the gateway with its types: your queries go to it until you change the dropdown. Back on **Automatic** (the
default), the gateway classifies your next query and chooses again. The conversation and responses appear in the section above the text box, with the
model that answered each one. Images, audio and video are shown or played there, with a **Download** link.
**Submit to another model** asks your last query again with the
model picked in the dropdown or, if none is picked or it has already been asked, the
cheapest model of the same type that hasn't been queried with it yet; the new answer replaces the
old one, shows which models were also queried, and the chat keeps using the new model. If a model
fails, the gateway tries the next cheapest suitable one by itself; if they all fail, the query stays in the chat (marked "No answer") so you can send it to another model. The backend remembers the conversation until it's restarted, so follow-up questions have
context. **New chat** starts over with a fresh session (and the dropdown back on **Automatic**). Errors appear in
red, and the failed query is put back in the text box. Reloading the page also starts a new chat.

**Attach files** adds up to 5 text, image (PNG, JPEG, WebP) or audio (MP3, WAV) files to the query
(`POST /chat/files`). To modify an image, attach it and describe the change; you can then keep asking for
changes to the result without attaching it again.

### Gateway model screens (admin only)

Shown in the header as **Gateway models** when the admin is signed in. Other users see a message
that the screen is admin only (the backend also rejects their requests).

- **Gateway models** (`/admin/models`): a table of the models in the gateway, each with a **Delete**
  button that removes it from the gateway.
- **Add gateway model** (`/admin/models/add`): a table at the top shows the models already in
  the gateway (name, types, input, output and reasoning cost per 1M tokens); a model you save is added to it right away. Below it, pick a
  model from the dropdown, which lists only
  active models that aren't in the gateway yet, each with its costs. It is grouped by type (text,
  image, audio, video) and sorted cheapest first within each group, by input cost and then output
  cost (per 1M tokens); a model with several types is listed under each of them. Models with an unknown cost come last. Models whose input, output and
  reasoning costs are all 0 get “(free)” after their name. The picked model's description, cost, provider and the provider's API URL appear below the
  dropdown. An API key must be stored for its provider (**Providers** screen); then click **Save**, or **Cancel** to go back to the list. Errors (for example, the model is already in the gateway)
  appear in red; a successful save shows “Model successfully saved to gateway.” in green.

The models come from the backend's `llm_models` table, which the backend fills from its
`init_files/llm_models.json` when the table is empty. If the dropdown is empty, check the backend's log
for an import error.

### LLM model editor (admin only)

Shown in the header as **LLM models** when the admin is signed in. Use it to maintain the
models.

- **LLM models** (`/admin/llm-models`): a table of every model in the backend's `llm_models` table
  (active, inactive and paused) with its types, status, and input, output and reasoning cost per 1M tokens (“—” if unknown), and an **Edit** button per model.
  A **Type** dropdown above the table filters the list to models that can produce text, image, audio or video; it
  starts at **All types**, which shows every model. Next to it, **All models** (the default) and **Active only**
  switch between every model and just the active ones; both filters apply together.
  **Add model** (`/admin/llm-models/add`) opens the same form empty: **Save** adds the model (a
  name that's already used is refused) and returns to the list.
  **Duplicate** in a row (`/admin/llm-models/<id>/duplicate`) opens the add form filled with that
  model's values: change the name and anything else that differs, then **Save** adds it as a new model.
  **Test** in a row opens a popup: click **Submit** to send the model a very simple query with the API key
  stored for its provider. It shows **Successful** in green or **Unsuccessful** in red with the reason. The
  provider charges for the query. **Close** closes the popup.
  **Inactivate**, in the row of an active or paused model, sets its status to inactive at once: the gateway no longer
  chooses it for new chats, and it can't be added to the gateway. If it is already in the gateway it stays there, marked
  inactive, but it is no longer in the chat's **Model** dropdown. Chats already using it keep it. To activate it again, change its status under **Edit**.
  **Pause**, in the row of an active model, switches it off for a while: its status becomes paused, which has the same
  effect as inactive but shows that the model is meant to come back. **Resume** then makes it active again.
  Every row also has a **Delete** button: it asks "Delete permanently?" in the row, and **Yes,
  delete** removes the model from `llm_models` (**Cancel** keeps it). A model that is in the gateway
  must be removed from the gateway first.
  **Export** saves every model, whatever the filters show, to
  `model_exports/llm_models_<timestamp>.json` in the backend's folder and shows the file name.
  **Import** opens a file dialog for a JSON file in that same format, such as an export or the
  backend's `llm_models.json`. Models whose name is new are added, models that already exist are
  updated, and models that aren't in the file stay as they are. If any entry is invalid, nothing is
  imported and the errors are shown.
- **Edit LLM model** (`/admin/llm-models/<id>`): all fields of the model (the ID is read only). Choose its
  **Provider** in the dropdown. Tick
  every type of output the model can produce under **Output types** (at least one), and what it can
  read under **Input types** (text is always ticked); for attached files, the gateway only chooses models that read them. Input and output
  cost are numbers in USD per 1M tokens (0 for a new model); leave one empty if it's unknown or the model isn't priced
  per token (e.g. per image). Text reasoning output cost is the price of reasoning tokens (0 by default).
  **Hourly cost limit** is the USD the model may cost in an hour before the admin gets an email; empty means the
  backend's `DEFAULT_HOURLY_COST_LIMIT`.
  **Save** stores the changes and returns to the list, where a green message confirms it (errors such as a name another model
  already uses appear in red). **Cancel** returns to the list.

The backend imports its `llm_models.json` by itself only when the table is empty, so a restart never
overwrites these edits; **Import** does, for the models in the file.

### Providers (admin only)

Shown in the header as **Providers** when the admin is signed in.

- **Providers** (`/admin/providers`): every provider, each with an **Edit** and a **Delete** button (which asks
  for confirmation). A provider that still has LLM models can't be deleted. **Add provider** is at the top.
- **Add / Edit provider** (`/admin/providers/add`, `/admin/providers/<id>`): the name, the external URL (the base URL of
  the provider's OpenAI-compatible API, where the queries are sent) and the API key.
  A stored key is never shown: leave the field empty to keep it, or tick the box to remove it.

### Dashboard (admin only)

**Dashboard** (`/admin/dashboard`, in the header when the admin is signed in): a table of every
gateway model with its successful invocations, failed invocations (in red when above zero) and cost
in the chosen period. **Start date** and **End date** are a date and time in your
local time: by default today at 12 AM and the current time. Changing one reloads the table; until you change
the end, **Refresh** moves it to the current time. The cost is input tokens × input
cost plus output tokens × output cost plus reasoning tokens × reasoning cost, per 1M tokens (“—” if the
model's price is unknown). A model with failed invocations has a **View errors** button; it shows the
model's errors in the period in a table at the bottom, each different message once with its count and when it last
occurred, closed with **Close**. Everything comes from chat queries (`POST /chat`). **Refresh** reloads the numbers.
**Send report** emails the table for the chosen period to the signed-in admin; the backend's mail settings must be set.

## Requirements

- Node.js 20.19 or newer (or 22.12+)
- The backend running on port 8080. See `backend/ez_llm_gateway/README.md`.

## Install

```bash
cd frontend
npm install
```

## Run

Start the backend first, then:

```bash
npm run dev
```

Open <http://localhost:3000>.

The frontend runs on port **3000**. The Vite server forwards every request under `/auth`,
`/gateway-models`, `/llm-models` and `/llm-providers`, and `/chat` itself, to the backend on port **8080**, so the browser only talks to port 3000 and the backend needs no CORS
setup. To use a backend on another address, set `BACKEND_URL`:

```bash
BACKEND_URL=http://127.0.0.1:9000 npm run dev                     # macOS / Linux / Git Bash
$env:BACKEND_URL="http://127.0.0.1:9000"; npm run dev             # Windows PowerShell
```

## Other commands

```bash
npm run build     # type-check and build into dist/
npm run preview   # serve the built app on port 3000 (also forwards the API paths to the backend)
npm run lint      # lint with oxlint
```

## Code layout

```
src/
├── main.tsx              # entry point
├── App.tsx               # header, navigation, picks the screen for the current URL
├── pages/                # Login, Register, ChangePassword, GatewayModels, AddGatewayModel,
│                         # LlmModels, TestModelDialog, EditLlmModel, Providers, EditProvider, Chat, Dashboard
│                         # (admin.tsx: admin-only guard)
├── api.ts                # calls to the backend (/auth, /gateway-models, /llm-models, /llm-providers, /chat)
├── session.ts            # signed-in user and API key in localStorage
├── navigation.ts, Link.tsx  # minimal client-side routing
├── components.tsx        # form field, alert, API key box
├── pricing.ts            # cost formatting, (free) label, cheapest-first sorting
└── index.css             # styles (light and dark)
```
