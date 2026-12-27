**English** | [Español](api_keys.es.md)

# Getting provider API keys

The models in `init_files/llm_models.json` come from five providers. To use a model, you need an API key
from its provider. One key normally works for all of that provider's models: store it once on the
**Providers** screen. To check that it works, use the **Test**
button on the **LLM models** screen.

Copy a key as soon as you create it, because some providers show it only once. Keep keys secret and never
commit them to git: anyone who has one can run up charges on your account. These steps were checked
against the providers' documentation in December 2026.

## Anthropic (Claude)

**Models:** `claude-…` | **API keys:** <https://platform.claude.com/keys/api-keys>

Sign in to the Claude Console, open the API keys page and click **Create key**. Give the key a name, choose
its expiry and scope, and copy it: the full key is shown only once. See Anthropic's
[API key guide](https://platform.claude.com/docs/en/get-api-key).

## Google (Gemini)

**Models:** `gemini-…` | **API keys:** <https://aistudio.google.com/api-keys>

Sign in to Google AI Studio with a Google account, accept the terms and click **Create API key** on the API
Keys page. A new key can take up to a minute to start working. There is a free tier, so billing is only
needed for the paid tier. A Gemini key is also what the gateway's default `LLM_MODEL` needs in
`LLM_API_KEY`. See Google's [API key guide](https://ai.google.dev/gemini-api/docs/api-key).

## OpenAI (GPT)

**Models:** `gpt-…` | **API keys:** <https://platform.openai.com/api-keys>

Sign in to the OpenAI Platform and create a key on the API keys page. Your first key requires verifying a
mobile phone number. API usage is billed separately from ChatGPT; if the account has no credits, add some on
the [billing page](https://platform.openai.com/account/billing/overview). See OpenAI's
[quickstart](https://developers.openai.com/api/docs/quickstart).

## xAI (Grok)

**Models:** `grok-…` | **API keys:** <https://console.x.ai/team/default/api-keys>

Create an account in the [xAI Console](https://console.x.ai), load it with credits, which are needed to
start using the API, and then create a key on the API Keys page. See xAI's
[getting started guide](https://docs.x.ai/docs/tutorial).

## Mistral AI

**Models:** `mistral-…` | **API keys:** <https://console.mistral.ai/api-keys>

Sign in to Mistral's console, on a plan with API access
([billing setup](https://docs.mistral.ai/admin/billing-usage/billing)). Go to **API Keys**, select **New
key**, enter a name and an expiration date, and copy the key: it is shown only once. See Mistral's
[API key guide](https://docs.mistral.ai/getting-started/quickstarts/studio/activate-and-generate-api-key).
