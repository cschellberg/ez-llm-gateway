### LLM General Data Initialization

The current problem is that there are so many llm to choose from that it is for difficult for an admin to choose the models  for his gateway.  This will be the initial step to create a JSON array file that lists all the most common modules accessible on line.  To do this query I will use an OPEN AI endpoint with the free version of gemini.  It will use the LangChain libraries.  It will store the data in the llm_data/llm_data.json file.    We will only use online models not local models.  The data will be stored in a JSON array with the following fields.

- model_name
- model_description
- model_url
- costs
- model_type (text, image, audio, video)
- status (active, inactive)

There will be a chron job run every 24 hours at 12:30AM local time.  It will rename the old file to llm_data/llm_data.json.bak and create a new llm_data.json file.  The cron job should run as part of the backend application.  The cron job will be located in the backend/ez_llm_gateway/src/cron directory.  The cron job will be run using the APScheduler library.  If there is no file on startup of the backend application, the llm initialization will be run to create one.

The installation scripts should be changed to include the Open AI model(which defaults to the free version of Gemini) and the API-KEY needed.