###Authorization

####Application Type: Backend

The DB table for users

email
hashed_password
is_active
api_key
role(admin, user)

Create an API key for the admin user and store it in the api_key column.  The API key will be used for authorization of requests to the backend as part of the request header, Authorization: Bearer <api_key>.  

You should create an initial password that has to changed upon login. The temporary password should be hashed and stored.  Until there is email access just store  the email and temporary password, unhashed in a file in the email folder.  The file will be named <email>.txt and contain the temporary password.  The user will be prompted to change the password upon first login.  The new password will be hashed and stored in the database.  The temporary password file will be deleted after the user changes their password.  The email directory will be git-ignored.  The admin user will be created upon first install of the backend. This email file is only for the admin not registered users.  

All other users will be simply the role user. There will be an authorization controller in the controllers directory.  It will have an api endpoint for the following

- login
- register (user name and password are specified, API key is generated and returned)
- change password (old password and new password are specified, old password is verified, new password is hashed and stored)
- activate/deactivate user (admin only, user email is specified, user is activated or deactivated)
