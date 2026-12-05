"""Web application of mobile-app-monitor: a client space and the owner's dashboard.

Standard library only (Python 3.9+), on top of the monitor package:
  python3 -m webapp init  --db data/app.db --email you@example.ma        create the owner account
  python3 -m webapp serve --db data/app.db --port 8000                    web app + scheduler
See docs/fr/application-web.md.
"""
