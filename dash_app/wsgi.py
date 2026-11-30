"""WSGI entry point for production: gunicorn dash_app.wsgi:server"""

from dash_app.app import server  # noqa: F401
