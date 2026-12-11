from .production import *

# Compose binds the web port to loopback for local HTTP testing.
CSRF_COOKIE_SECURE = False
SESSION_COOKIE_SECURE = False
LANGUAGE_COOKIE_SECURE = False
WIKIMEDIA_OAUTH_ALLOW_LOOPBACK_HTTP = True
