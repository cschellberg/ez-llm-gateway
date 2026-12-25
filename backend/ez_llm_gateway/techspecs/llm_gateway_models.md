### LLM Gateway Models

#### Database Models
There will be a new table, called gateway_models which will contain the following

_model_api_key

It will have a foreign key that links it to the llm_models table

The APIs will contain the following endpoints

Add a model(limited to active models only)
Remove a model
List all models by doing a join with the gateway_models to the llm_models.  This list will be cached.  The cache will be deleted if there are changes to the gateway_models table or the llm_models table
