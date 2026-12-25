### Admin Interface to select the llms for the llm gateway

#### Application Type: Frontend

There should be the following screens accessible only to the admin.  All API calls to the backend should be done with the API key in the request header, Authorization, bearer <API KEY>

- List the existing gateway lmms.  This should be a table with the model name and a delete button to remove the llm from the gateway
- Add a gateway llm chooser screen.  User will pick a model from the dropdown(only active models and models not in the gateway_llm table).  Everytime the admin selects a model, the description of the model, its cost should appear in a pop up dialog box.  When the admin clicks OK, the dialog box closes and there are 2 buttons, cancel and save.  There is also a text box for the API Key.  If the user hits cancel, the entry screen closes and the admin returns to the list screen.  If he hits save a request is made to the backend to add the model to the gateway llm table.  If the model already exists in the gateway llm table an error is returned.  If there is any error saving the selected model to the gateway_llms an error should be returned.  All errors should be displayed in red letters.  If the operation is successive a message in green appear, model successfully saved to gateway.