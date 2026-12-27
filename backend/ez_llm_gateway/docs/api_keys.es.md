[English](api_keys.md) | **Español**

# Cómo obtener las claves de API de los proveedores

Los modelos de `init_files/llm_models.json` son de cinco proveedores. Para usar un modelo necesita una clave
de API de su proveedor. Normalmente, una misma clave sirve para todos los modelos de ese proveedor: guárdela una
sola vez en la pantalla **Providers**. Para comprobar que funciona, use el botón **Test** de la pantalla **LLM models**.

Copie la clave en cuanto la cree, porque algunos proveedores solo la muestran una vez. Manténgala en secreto y
no la suba nunca a git: cualquiera que la tenga puede generar cargos en su cuenta. Estos pasos se comprobaron
con la documentación de los proveedores en diciembre de 2026.

## Anthropic (Claude)

**Modelos:** `claude-…` | **Claves de API:** <https://platform.claude.com/keys/api-keys>

Inicie sesión en Claude Console, abra la página de claves de API y haga clic en **Create key**. Póngale un
nombre, elija su caducidad y su alcance, y cópiela: la clave completa solo se muestra una vez. Consulte la
[guía de claves de API](https://platform.claude.com/docs/en/get-api-key) de Anthropic.

## Google (Gemini)

**Modelos:** `gemini-…` | **Claves de API:** <https://aistudio.google.com/api-keys>

Inicie sesión en Google AI Studio con una cuenta de Google, acepte las condiciones y haga clic en **Create API
key** en la página de claves. Una clave nueva puede tardar hasta un minuto en funcionar. Hay un nivel
gratuito, así que la facturación solo hace falta para el nivel de pago. El `LLM_MODEL` predeterminado de la
pasarela también necesita una clave de Gemini en `LLM_API_KEY`. Consulte la
[guía de claves de API](https://ai.google.dev/gemini-api/docs/api-key) de Google.

## OpenAI (GPT)

**Modelos:** `gpt-…` | **Claves de API:** <https://platform.openai.com/api-keys>

Inicie sesión en OpenAI Platform y cree una clave en la página de claves de API. Para la primera clave hay que
verificar un número de teléfono móvil. El uso de la API se factura aparte de ChatGPT; si la cuenta no tiene
crédito, añádalo en la [página de facturación](https://platform.openai.com/account/billing/overview). Consulte
la [guía de inicio rápido](https://developers.openai.com/api/docs/quickstart) de OpenAI.

## xAI (Grok)

**Modelos:** `grok-…` | **Claves de API:** <https://console.x.ai/team/default/api-keys>

Cree una cuenta en la [consola de xAI](https://console.x.ai), cárguela con crédito, necesario para empezar a
usar la API, y cree una clave en la página de claves de API. Consulte la
[guía de introducción](https://docs.x.ai/docs/tutorial) de xAI.

## Mistral AI

**Modelos:** `mistral-…` | **Claves de API:** <https://console.mistral.ai/api-keys>

Inicie sesión en la consola de Mistral, con un plan que incluya acceso a la API
([configuración de la facturación](https://docs.mistral.ai/admin/billing-usage/billing)). Vaya a **API Keys**,
seleccione **New key**, introduzca un nombre y una fecha de caducidad, y copie la clave: solo se muestra una
vez. Consulte la
[guía de claves de API](https://docs.mistral.ai/getting-started/quickstarts/studio/activate-and-generate-api-key)
de Mistral.
