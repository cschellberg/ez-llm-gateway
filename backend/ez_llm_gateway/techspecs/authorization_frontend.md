### Application Authorization Frontend in React with Typescript

#### Application Type: Frontend

This frontend application is built using React with Typescript and serves as the user interface for interacting with the backend authorization APIs. It should contain the following screens

- Login Screen: A form where users can enter their email and password to log in. Upon successful login, the user should receive an API key which will be stored in local storage for subsequent requests.
- Register Screen: A form where new users can register by providing their email and password. Upon successful registration, the user should receive an API key which will be stored in local storage for subsequent requests.
- Change Password Screen: A form where users can change their password by providing their old password and new password. The old password should be verified before updating to the new password.

Code Location: ~\IdeaProjects\ez-llm-gateway\frontend

To start frontend use the vite platform.  Please create another Readme.md in the frontend directory with instructions on how to install and run the frontend application.  The frontend application will be run on port 3000.  The backend application will be run on port 8080.  The frontend application will make requests to the backend application for authorization.
