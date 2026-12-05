"""Signing in without a password: passkeys for everyone, and client certificates (mTLS) that the
platform team can be required to present. Mixed into server.App.

Env:
  WEBAPP_ORIGIN       the address people use, e.g. https://monitor.exemple.ma (passkeys are tied
                      to it); without it, the address the request came to
  WEBAPP_MTLS=staff   owner and operators must present a valid client certificate
  WEBAPP_MTLS_HEADER  the header in which the reverse proxy passes the certificate (X-Client-Cert)
"""
import base64
import json
import os
import secrets
import time
import urllib.parse

from . import certs, webauthn
from . import db as dbm
from .errors import HTTPError, number, text

CHALLENGE_TTL = 300


class Security:
    def security_routes(self, R):
        R("POST", r"/api/login/passkey/options", self.login_passkey_options, public=True)
        R("POST", r"/api/login/passkey", self.login_passkey, public=True)
        R("GET", r"/api/passkeys", self.list_passkeys)
        R("POST", r"/api/passkeys/options", self.passkey_options)
        R("POST", r"/api/passkeys", self.add_passkey)
        R("PUT", r"/api/passkeys/(\d+)", self.rename_passkey)
        R("DELETE", r"/api/passkeys/(\d+)", self.remove_passkey)
        R("PUT", r"/api/me/security", self.update_security)
        R("GET", r"/api/certs", self.list_certs, staff=True)
        R("POST", r"/api/certs", self.create_cert, staff=True)
        R("POST", r"/api/certs/(\d+)/revoke", self.revoke_cert, staff=True)
        R("GET", r"/api/certs/ca", self.download_ca, staff=True, raw=True)

    # Where passkeys live
    def origin(self, req):
        configured = self.env.get("WEBAPP_ORIGIN", "").rstrip("/")
        if configured:
            return configured
        scheme = req.environ.get("HTTP_X_FORWARDED_PROTO") or req.environ.get("wsgi.url_scheme", "http")
        host = req.environ.get("HTTP_X_FORWARDED_HOST") or req.environ.get("HTTP_HOST") or "localhost"
        return f"{scheme.split(',')[0].strip()}://{host.split(',')[0].strip()}"

    def rp_id(self, req):
        return urllib.parse.urlsplit(self.origin(req)).hostname or "localhost"

    def new_challenge(self, kind, user_id=None):
        challenge = webauthn.b64url(secrets.token_bytes(32))
        now = time.time()
        self.db.run("DELETE FROM challenges WHERE expires < ?", (now,))
        self.db.run("INSERT INTO challenges (challenge, kind, user_id, expires) VALUES (?,?,?,?)",
                    (challenge, kind, user_id, now + CHALLENGE_TTL))
        return challenge

    def take_challenge(self, credential, kind, user_id=None):
        """The challenge the browser signed, used once."""
        try:
            data = json.loads(webauthn.unb64url((credential.get("response") or {}).get("clientDataJSON", "")))
            challenge = str(data.get("challenge", ""))
        except (ValueError, webauthn.WebAuthnError, AttributeError):
            raise HTTPError(400, "Réponse de la clé d'accès illisible.")
        row = self.db.one("SELECT * FROM challenges WHERE challenge=? AND kind=? AND expires > ?",
                          (challenge, kind, time.time()))
        self.db.run("DELETE FROM challenges WHERE challenge=?", (challenge,))
        if not row or (user_id is not None and row["user_id"] != user_id):
            raise HTTPError(400, "Demande expirée : recommence.")
        return challenge

    # Passkeys of the signed-in person
    def list_passkeys(self, req, user):
        return {"passkeys": self.db.all("SELECT id, name, created, last_used, transports, alg FROM passkeys "
                                        "WHERE user_id=? ORDER BY created", (user["id"],)),
                "password_login": bool(user["password_login"]), "rp_id": self.rp_id(req)}

    def passkey_options(self, req, user):
        existing = self.db.all("SELECT credential_id, transports FROM passkeys WHERE user_id=?", (user["id"],))
        return {"challenge": self.new_challenge("create", user["id"]),
                "rp": {"id": self.rp_id(req), "name": "mobile-app-monitor"},
                "user": {"id": webauthn.b64url(f"mam-user-{user['id']}".encode()), "name": user["email"],
                         "displayName": user["name"] or user["email"]},
                "pubKeyCredParams": [{"type": "public-key", "alg": a} for a in webauthn.ALGORITHMS],
                "excludeCredentials": [{"type": "public-key", "id": e["credential_id"], "transports": json.loads(e["transports"])}
                                       for e in existing],
                "authenticatorSelection": {"residentKey": "required", "requireResidentKey": True,
                                           "userVerification": "preferred"},
                "attestation": "none", "timeout": CHALLENGE_TTL * 1000}

    def add_passkey(self, req, user):
        body = req.json()
        credential = body.get("credential") or {}
        challenge = self.take_challenge(credential, "create", user["id"])
        try:
            key = webauthn.verify_registration(credential, challenge, self.origin(req), self.rp_id(req))
        except webauthn.WebAuthnError as e:
            raise HTTPError(400, f"Clé d'accès refusée : {e}.")
        if self.db.one("SELECT 1 FROM passkeys WHERE credential_id=?", (key["credential_id"],)):
            raise HTTPError(409, "Cette clé d'accès est déjà enregistrée.")
        pid = self.db.run("INSERT INTO passkeys (user_id, credential_id, public_key, alg, sign_count, name, transports, created) "
                          "VALUES (?,?,?,?,?,?,?,?)",
                          (user["id"], key["credential_id"], key["public_key"], key["alg"], key["sign_count"],
                           text(body.get("name") or "Clé d'accès", "Nom", 1, 60), json.dumps(key["transports"]), time.time()))
        self.db.audit(user["id"], user["org_id"], "passkey.add", text(body.get("name") or "", "Nom", 0, 60))
        return 201, {"id": pid}

    def own_passkey(self, user, pid):
        row = self.db.one("SELECT * FROM passkeys WHERE id=? AND user_id=?", (int(pid), user["id"]))
        if not row:
            raise HTTPError(404, "Clé d'accès introuvable.")
        return row

    def rename_passkey(self, req, user, pid):
        row = self.own_passkey(user, pid)
        self.db.run("UPDATE passkeys SET name=? WHERE id=?", (text(req.json().get("name"), "Nom", 1, 60), row["id"]))
        return {"ok": True}

    def remove_passkey(self, req, user, pid):
        row = self.own_passkey(user, pid)
        left = self.db.one("SELECT COUNT(*) AS n FROM passkeys WHERE user_id=?", (user["id"],))["n"]
        if left <= 1 and not user["password_login"]:
            raise HTTPError(400, "C'est ta dernière clé d'accès : réactive d'abord la connexion par mot de passe.")
        self.db.run("DELETE FROM passkeys WHERE id=?", (row["id"],))
        self.db.audit(user["id"], user["org_id"], "passkey.remove", row["name"])
        return 204, None

    def update_security(self, req, user):
        allow = bool(req.json().get("password_login", True))
        if not allow and not self.db.one("SELECT 1 FROM passkeys WHERE user_id=?", (user["id"],)):
            raise HTTPError(400, "Ajoute d'abord une clé d'accès.")
        self.db.run("UPDATE users SET password_login=? WHERE id=?", (1 if allow else 0, user["id"]))
        self.db.audit(user["id"], user["org_id"], "security.password_login", "oui" if allow else "non")
        return {"password_login": allow}

    # Signing in with a passkey (no e-mail to type: the device offers its passkeys for this site)
    def login_passkey_options(self, req, _user):
        if self.throttle.blocked(f"passkey|{req.client_ip()}"):
            raise HTTPError(429, "Trop d'essais. Réessaie dans 15 minutes.")
        return {"challenge": self.new_challenge("get"), "rpId": self.rp_id(req), "allowCredentials": [],
                "userVerification": "preferred", "timeout": CHALLENGE_TTL * 1000}

    def login_passkey(self, req, _user):
        key = f"passkey|{req.client_ip()}"
        if self.throttle.blocked(key):
            raise HTTPError(429, "Trop d'essais. Réessaie dans 15 minutes.")
        credential = req.json().get("credential") or {}
        challenge = self.take_challenge(credential, "get")
        stored = self.db.one("SELECT * FROM passkeys WHERE credential_id=?", (str(credential.get("id", "")),))
        if not stored:
            self.throttle.fail(key)
            raise HTTPError(401, "Clé d'accès inconnue : elle a peut-être été supprimée.")
        try:
            count = webauthn.verify_assertion(credential, challenge, self.origin(req), self.rp_id(req), stored)
        except webauthn.WebAuthnError as e:
            self.throttle.fail(key)
            raise HTTPError(401, f"Clé d'accès refusée : {e}.")
        self.db.run("UPDATE passkeys SET sign_count=?, last_used=? WHERE id=?", (count, time.time(), stored["id"]))
        self.throttle.clear(key)
        user = self.db.one("SELECT * FROM users WHERE id=?", (stored["user_id"],))
        return self.start_session(req, user, "login.passkey")

    # Client certificates of the platform team
    @property
    def pki_dir(self):
        return os.path.join(os.path.dirname(os.path.abspath(self.db_path)), "pki")

    def mtls_required(self, user):
        return self.env.get("WEBAPP_MTLS", "off") == "staff" and user["role"] in dbm.STAFF

    def presented_cert(self, req):
        name = self.env.get("WEBAPP_MTLS_HEADER", "X-Client-Cert")
        return certs.from_header(req.header(name))

    def check_client_cert(self, req, user):
        if not self.mtls_required(user):
            return
        fp = self.presented_cert(req)
        ok = fp and self.db.one("SELECT 1 FROM client_certs WHERE fingerprint=? AND user_id=? AND revoked IS NULL "
                                "AND (not_after IS NULL OR not_after > ?)", (fp, user["id"], time.time()))
        if not ok:
            raise HTTPError(403, "Certificat client requis : passe par l'adresse de l'équipe avec ton certificat installé, "
                                 "ou demande-en un au propriétaire.")

    def list_certs(self, req, user):
        where, args = ("", ()) if user["role"] == "owner" else (" WHERE c.user_id=?", (user["id"],))
        rows = self.db.all("SELECT c.id, c.user_id, u.email, c.fingerprint, c.serial, c.subject, c.name, c.not_after, "
                           "c.created, c.revoked FROM client_certs c JOIN users u ON u.id=c.user_id" + where +
                           " ORDER BY c.revoked IS NOT NULL, c.created DESC", args)
        fp = self.presented_cert(req)
        return {"certs": rows, "required": self.env.get("WEBAPP_MTLS", "off") == "staff",
                "header": self.env.get("WEBAPP_MTLS_HEADER", "X-Client-Cert"), "presented": fp,
                "presented_known": bool(fp and any(r["fingerprint"] == fp and not r["revoked"] for r in rows))}

    def create_cert(self, req, user):
        body = req.json()
        target_id = int(body.get("user_id") or user["id"])
        if target_id != user["id"] and user["role"] != "owner":
            raise HTTPError(403, "Seul le propriétaire crée un certificat pour quelqu'un d'autre.")
        target = self.db.one("SELECT * FROM users WHERE id=? AND org_id IS NULL", (target_id,))
        if not target:
            raise HTTPError(404, "Membre de l'équipe plateforme introuvable.")
        days = int(number(body.get("days", 365), "Durée", 1, 825))
        name = text(body.get("name") or "Certificat", "Nom", 1, 60)
        try:
            if body.get("csr"):
                cert_pem, p12 = certs.sign_csr(self.pki_dir, str(body["csr"]), days), None
            else:
                cert_pem, p12 = certs.generate(self.pki_dir, target["email"], str(body.get("password", "")), days)
            info, fp = certs.describe(cert_pem), certs.fingerprint(cert_pem)
        except certs.CertError as e:
            raise HTTPError(400, f"Certificat impossible : {e}")
        cid = self.db.run("INSERT INTO client_certs (user_id, fingerprint, serial, subject, name, not_after, created, created_by) "
                          "VALUES (?,?,?,?,?,?,?,?)", (target["id"], fp, info["serial"], info["subject"], name,
                                                       info["not_after"], time.time(), user["id"]))
        self.db.audit(user["id"], None, "cert.create", f"{target['email']} {fp[:16]}")
        out = {"id": cid, "fingerprint": fp, "certificate": cert_pem, "not_after": info["not_after"]}
        if p12:
            out["p12"] = base64.b64encode(p12).decode()
        return 201, out

    def revoke_cert(self, req, user, cid):
        row = self.db.one("SELECT c.*, u.email FROM client_certs c JOIN users u ON u.id=c.user_id WHERE c.id=?", (int(cid),))
        if not row or (row["user_id"] != user["id"] and user["role"] != "owner"):
            raise HTTPError(404, "Certificat introuvable.")
        if not row["revoked"]:
            self.db.run("UPDATE client_certs SET revoked=? WHERE id=?", (time.time(), row["id"]))
            self.db.audit(user["id"], None, "cert.revoke", f"{row['email']} {row['fingerprint'][:16]}")
        return {"ok": True}

    def download_ca(self, req, user):
        try:
            body = certs.ca_pem(self.pki_dir).encode()
        except certs.CertError as e:
            raise HTTPError(500, str(e))
        return 200, [("Content-Type", "application/x-pem-file"),
                     ("Content-Disposition", 'attachment; filename="mobile-app-monitor-ca.pem"')], body
