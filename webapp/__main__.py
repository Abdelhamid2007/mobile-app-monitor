"""Web application: client space and owner dashboard.

    python -m webapp init --db data/app.db --email moi@exemple.ma     # creates the owner account
    python -m webapp serve --db data/app.db --port 8000                # serves the app and runs checks
"""
import argparse
import getpass
import os
import sys
import time
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from . import auth
from . import db as dbm
from .scheduler import Scheduler
from .server import App


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class QuietHandler(WSGIRequestHandler):
    def log_request(self, code="-", size="-"):
        if str(code).startswith(("4", "5")):
            super().log_request(code, size)


def init(args):
    db = dbm.DB(args.db)
    password = args.password or os.environ.get("WEBAPP_OWNER_PASSWORD") or getpass.getpass("Mot de passe (10 caractères minimum) : ")
    problem = auth.password_problem(password)
    if problem:
        sys.exit(problem)
    existing = db.one("SELECT id FROM users WHERE email=?", (args.email,))
    if existing:
        db.run("UPDATE users SET password=?, role='owner', org_id=NULL WHERE id=?", (auth.hash_password(password), existing["id"]))
        print(f"Compte propriétaire mis à jour : {args.email}")
    else:
        db.run("INSERT INTO users (org_id, email, name, role, password, created) VALUES (NULL,?,?,?,?,?)",
               (args.email, args.name, "owner", auth.hash_password(password), time.time()))
        print(f"Compte propriétaire créé : {args.email}")


def serve(args):
    os.makedirs(os.path.dirname(os.path.abspath(args.db)), exist_ok=True)
    scheduler = None
    if not args.no_scheduler:
        scheduler = Scheduler(dbm.DB(args.db), every=args.every)
        scheduler.start()
    app = App(args.db, scheduler=scheduler)
    if not os.path.exists(os.path.join(os.path.dirname(__file__), "static", "index.html")):
        print("Attention : l'interface n'est pas compilée (cd web && npm ci && npm run build).", flush=True)
    with make_server(args.host, args.port, app, server_class=ThreadingWSGIServer, handler_class=QuietHandler) as httpd:
        print(f"Application web sur http://{args.host}:{args.port}" +
              ("" if scheduler else " (vérifications automatiques désactivées)"), flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m webapp", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    i = sub.add_parser("init", help="crée ou met à jour le compte propriétaire")
    i.add_argument("--db", default=os.environ.get("WEBAPP_DB", "data/app.db"))
    i.add_argument("--email", required=True)
    i.add_argument("--name", default="")
    i.add_argument("--password", help="sinon WEBAPP_OWNER_PASSWORD ou saisie masquée")
    s = sub.add_parser("serve", help="lance l'application web")
    s.add_argument("--db", default=os.environ.get("WEBAPP_DB", "data/app.db"))
    s.add_argument("--host", default=os.environ.get("WEBAPP_HOST", "127.0.0.1"))
    s.add_argument("--port", type=int, default=int(os.environ.get("WEBAPP_PORT", "8000")))
    s.add_argument("--every", type=int, default=30, help="secondes entre deux tours de vérification")
    s.add_argument("--no-scheduler", action="store_true", help="ne lance pas les vérifications automatiques")
    args = p.parse_args(argv)
    {"init": init, "serve": serve}[args.command](args)


if __name__ == "__main__":
    main()
