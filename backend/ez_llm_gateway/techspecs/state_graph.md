### State Graph

#### Application Type: Backend

This section will be a LangChain State Graph using a ChatPromptTemplate as an input.  The first node will be a classifier which will determine which model of the gateway models will handle the query.  This will be the criteria for selection.

- The type will be the first criteria(text, audio, video)
- After type, the cheapest model should be selected first

The should be an API that accepts the query and returns the reponse.  Session state should be preserved with checkpoints so that the gateway has a memory of the queries and the responses of a given session.  Once the chat stars with a given model that model is used on successive session queries.  The model used should be stored in the session state.  If the user is not satisfied with the responses he should be able to requery with a different model.

Please metrics table that is tied via a foreign key to the gateway models table.  It should contain the following fields.

- successful invocations
- failed invocations
- error message for failed invocations, reduced to 2 sentences maximum