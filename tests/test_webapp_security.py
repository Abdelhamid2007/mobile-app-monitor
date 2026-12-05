"""Signing in without a password: passkeys (WebAuthn) for every role, and client certificates (mTLS)
required from the platform team. The tests play the authenticator themselves with openssl keys."""
import base64
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_webapp import PASSWORD, Client  # noqa: E402
from webapp import __main__ as cli  # noqa: E402
from webapp import auth, certs, webauthn  # noqa: E402
from webapp.server import App  # noqa: E402

ORIGIN = "https://monitor.test"


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def cbor(value):
    """Just enough CBOR to write what an authenticator sends."""
    def head(major, n):
        if n < 24:
            return bytes([major << 5 | n])
        if n < 256:
            return bytes([major << 5 | 24, n])
        if n < 65536:
            return bytes([major << 5 | 25]) + struct.pack(">H", n)
        return bytes([major << 5 | 26]) + struct.pack(">I", n)
    if isinstance(value, bool):
        return b"\xf5" if value else b"\xf4"
    if isinstance(value, int):
        return head(0, value) if value >= 0 else head(1, -1 - value)
    if isinstance(value, bytes):
        return head(2, len(value)) + value
    if isinstance(value, str):
        return head(3, len(value.encode())) + value.encode()
    if isinstance(value, list):
        return head(4, len(value)) + b"".join(cbor(v) for v in value)
    if isinstance(value, dict):
        return head(5, len(value)) + b"".join(cbor(k) + cbor(v) for k, v in value.items())
    raise TypeError(value)


class Authenticator:
    """A passkey on a device: one key pair, a credential id and a signature counter."""

    def __init__(self, tmp, kind="ec", counter=True):
        self.dir = tempfile.mkdtemp(dir=tmp)
        self.key = os.path.join(self.dir, "key.pem")
        self.kind, self.counter, self.count = kind, counter, 0
        self.id = os.urandom(16)
        if kind == "ec":
            subprocess.run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", self.key], check=True)
            der = subprocess.run(["openssl", "ec", "-in", self.key, "-pubout", "-outform", "DER"],
                                 check=True, capture_output=True).stdout
            point = der[-65:]
            self.cose = {1: 2, 3: -7, -1: 1, -2: point[1:33], -3: point[33:]}
        else:
            subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", self.key], check=True)
            der = subprocess.run(["openssl", "pkey", "-in", self.key, "-pubout", "-outform", "DER"],
                                 check=True, capture_output=True).stdout
            self.cose = {1: 1, 3: -8, -1: 6, -2: der[-32:]}

    def sign(self, data):
        path = os.path.join(self.dir, "data")
        with open(path, "wb") as f:
            f.write(data)
        if self.kind == "ec":
            args = ["openssl", "dgst", "-sha256", "-sign", self.key, path]
        else:
            args = ["openssl", "pkeyutl", "-sign", "-inkey", self.key, "-rawin", "-in", path]
        return subprocess.run(args, check=True, capture_output=True).stdout

    def auth_data(self, rp_id, attested=False, flags=0x05):
        if self.counter:
            self.count += 1
        data = hashlib.sha256(rp_id.encode()).digest()
        if attested:
            flags |= 0x40
        data += bytes([flags]) + struct.pack(">I", self.count if self.counter else 0)
        if attested:
            data += b"\x00" * 16 + struct.pack(">H", len(self.id)) + self.id + cbor(self.cose)
        return data

    def create(self, options, origin=ORIGIN, rp_id=None):
        client = json.dumps({"type": "webauthn.create", "challenge": options["challenge"], "origin": origin}).encode()
        att = cbor({"fmt": "none", "attStmt": {}, "authData": self.auth_data(rp_id or options["rp"]["id"], attested=True)})
        return {"id": b64url(self.id), "rawId": b64url(self.id), "type": "public-key",
                "response": {"clientDataJSON": b64url(client), "attestationObject": b64url(att), "transports": ["internal"]}}

    def get(self, options, origin=ORIGIN, rp_id=None, flags=0x05):
        client = json.dumps({"type": "webauthn.get", "challenge": options["challenge"], "origin": origin}).encode()
        auth_data = self.auth_data(rp_id or options["rpId"], flags=flags)
        signature = self.sign(auth_data + hashlib.sha256(client).digest())
        return {"id": b64url(self.id), "rawId": b64url(self.id), "type": "public-key",
                "response": {"clientDataJSON": b64url(client), "authenticatorData": b64url(auth_data),
                             "signature": b64url(signature), "userHandle": ""}}


class Base(unittest.TestCase):
    env = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "app.db")
        self.env = {"WEBAPP_ORIGIN": ORIGIN, **type(self).env}
        self.app = App(self.path, env=self.env, secure_cookies=False)
        for email, role in (("owner@p.ma", "owner"), ("ops@p.ma", "operator")):
            self.app.db.run("INSERT INTO users (org_id, email, name, role, password, created) VALUES (NULL,?,?,?,?,?)",
                            (email, "", role, auth.hash_password(PASSWORD), time.time()))
        self.owner = Client(self.app, "10.2.0.1")
        self.owner.login("owner@p.ma")
        self.owner.call("POST", "/api/admin/orgs", {"name": "Banque A", "admin_email": "a@a.ma", "admin_password": PASSWORD})
        self.a = Client(self.app, "10.2.0.3")
        self.a.login("a@a.ma")

    def tearDown(self):
        self.tmp.cleanup()

    def register(self, client, device=None, name="Téléphone"):
        device = device or Authenticator(self.tmp.name)
        status, options, _ = client.call("POST", "/api/passkeys/options")
        self.assertEqual(status, 200, options)
        status, data, _ = client.call("POST", "/api/passkeys", {"name": name, "credential": device.create(options)})
        self.assertEqual(status, 201, data)
        return device

    def passkey_login(self, device, ip="10.2.0.9", **kw):
        browser = Client(self.app, ip)
        status, options, _ = browser.call("POST", "/api/login/passkey/options")
        self.assertEqual(status, 200, options)
        status, data, _ = browser.call("POST", "/api/login/passkey", {"credential": device.get(options, **kw)})
        if status == 200:
            browser.csrf = data["csrf"]
        return browser, status, data


class Passkeys(Base):
    def test_every_role_signs_in_with_a_passkey(self):
        for client, email in ((self.owner, "owner@p.ma"), (self.a, "a@a.ma")):
            device = self.register(client)
            browser, status, data = self.passkey_login(device)
            self.assertEqual(status, 200, data)
            me = browser.call("GET", "/api/me")[1]
            self.assertEqual(me["email"], email)
            self.assertEqual(me["passkeys"], 1)
        actions = [r["action"] for r in self.owner.call("GET", "/api/admin/audit")[1]["events"]]
        self.assertIn("login.passkey", actions)
        self.assertIn("passkey.add", actions)

    def test_ed25519_keys_work_too(self):
        device = self.register(self.a, Authenticator(self.tmp.name, "ed25519"))
        self.assertEqual(self.passkey_login(device)[1], 200)

    def test_options_describe_the_site_and_exclude_known_keys(self):
        device = self.register(self.a)
        options = self.a.call("POST", "/api/passkeys/options")[1]
        self.assertEqual(options["rp"]["id"], "monitor.test")
        self.assertEqual(options["user"]["name"], "a@a.ma")
        self.assertEqual([e["id"] for e in options["excludeCredentials"]], [b64url(device.id)])
        self.assertEqual(self.a.call("POST", "/api/passkeys", {"credential": device.create(options)})[0], 409)

    def test_a_passkey_made_for_another_site_is_refused(self):
        device = Authenticator(self.tmp.name)
        options = self.a.call("POST", "/api/passkeys/options")[1]
        status, data, _ = self.a.call("POST", "/api/passkeys", {"credential": device.create(options, origin="https://evil.test")})
        self.assertEqual(status, 400)
        self.assertIn("origine", data["error"])
        options = self.a.call("POST", "/api/passkeys/options")[1]
        status, data, _ = self.a.call("POST", "/api/passkeys", {"credential": device.create(options, rp_id="evil.test")})
        self.assertEqual(status, 400)
        self.assertIn("autre site", data["error"])
        device = self.register(self.a)
        self.assertEqual(self.passkey_login(device, origin="https://evil.test")[1], 401)
        self.assertEqual(self.passkey_login(device, rp_id="evil.test")[1], 401)

    def test_a_challenge_is_used_once(self):
        device = self.register(self.a)
        browser = Client(self.app, "10.2.0.7")
        options = browser.call("POST", "/api/login/passkey/options")[1]
        answer = device.get(options)
        self.assertEqual(browser.call("POST", "/api/login/passkey", {"credential": answer})[0], 200)
        replay = Client(self.app, "10.2.0.8")
        self.assertEqual(replay.call("POST", "/api/login/passkey", {"credential": answer})[0], 400)
        # a challenge made up by the browser is unknown
        self.assertEqual(replay.call("POST", "/api/login/passkey", {"credential": device.get({"challenge": "abc",
                                                                                              "rpId": "monitor.test"})})[0], 400)

    def test_registration_challenge_belongs_to_the_person_who_asked(self):
        options = self.owner.call("POST", "/api/passkeys/options")[1]
        device = Authenticator(self.tmp.name)
        self.assertEqual(self.a.call("POST", "/api/passkeys", {"credential": device.create(options)})[0], 400)

    def test_a_bad_signature_or_a_counter_going_back_is_refused(self):
        device = self.register(self.a)
        self.assertEqual(self.passkey_login(device)[1], 200)
        device.count = 0   # a copy of the key replays an old counter
        _, status, data = self.passkey_login(device)
        self.assertEqual(status, 401)
        self.assertIn("compteur", data["error"])
        other = Authenticator(self.tmp.name)
        other.id = device.id   # same id, different key
        other.count = 50
        _, status, data = self.passkey_login(other)
        self.assertEqual(status, 401)
        self.assertIn("signature", data["error"])

    def test_keys_without_a_counter_are_accepted(self):
        device = self.register(self.a, Authenticator(self.tmp.name, counter=False))
        self.assertEqual(self.passkey_login(device)[1], 200)
        self.assertEqual(self.passkey_login(device)[1], 200)

    def test_user_presence_is_required(self):
        device = self.register(self.a)
        self.assertEqual(self.passkey_login(device, flags=0x04)[1], 401)

    def test_unknown_key_and_throttling(self):
        stranger = Authenticator(self.tmp.name)
        browser = Client(self.app, "10.9.9.9")
        statuses = []
        for _ in range(12):
            status, options, _ = browser.call("POST", "/api/login/passkey/options")
            if status == 200:
                status = browser.call("POST", "/api/login/passkey", {"credential": stranger.get(options)})[0]
            statuses.append(status)
        self.assertEqual(statuses[0], 401)
        self.assertEqual(statuses[-1], 429)

    def test_rename_and_remove(self):
        self.register(self.a)
        keys = self.a.call("GET", "/api/passkeys")[1]["passkeys"]
        self.assertEqual(keys[0]["name"], "Téléphone")
        pid = keys[0]["id"]
        self.assertEqual(self.a.call("PUT", f"/api/passkeys/{pid}", {"name": "iPhone"})[0], 200)
        self.assertEqual(self.a.call("GET", "/api/passkeys")[1]["passkeys"][0]["name"], "iPhone")
        # someone else cannot touch it
        self.assertEqual(self.owner.call("DELETE", f"/api/passkeys/{pid}")[0], 404)
        self.assertEqual(self.a.call("DELETE", f"/api/passkeys/{pid}")[0], 204)
        self.assertEqual(self.a.call("GET", "/api/passkeys")[1]["passkeys"], [])

    def test_a_removed_passkey_no_longer_signs_in(self):
        device = self.register(self.a)
        pid = self.a.call("GET", "/api/passkeys")[1]["passkeys"][0]["id"]
        self.a.call("DELETE", f"/api/passkeys/{pid}")
        self.assertEqual(self.passkey_login(device)[1], 401)


class PasswordOff(Base):
    def test_turning_off_passwords_needs_a_passkey(self):
        status, data, _ = self.a.call("PUT", "/api/me/security", {"password_login": False})
        self.assertEqual(status, 400)
        device = self.register(self.a)
        self.assertEqual(self.a.call("PUT", "/api/me/security", {"password_login": False})[0], 200)
        self.assertFalse(self.a.call("GET", "/api/me")[1]["password_login"])
        status, data = Client(self.app, "10.2.0.20").login("a@a.ma")
        self.assertEqual(status, 403)
        self.assertIn("clé d'accès", data["error"])
        self.assertEqual(self.passkey_login(device)[1], 200)
        # the last passkey stays while passwords are off
        pid = self.a.call("GET", "/api/passkeys")[1]["passkeys"][0]["id"]
        self.assertEqual(self.a.call("DELETE", f"/api/passkeys/{pid}")[0], 400)
        self.assertEqual(self.a.call("PUT", "/api/me/security", {"password_login": True})[0], 200)
        self.assertEqual(self.a.call("DELETE", f"/api/passkeys/{pid}")[0], 204)

    def test_owner_reset_brings_back_password_sign_in(self):
        self.register(self.a)
        self.a.call("PUT", "/api/me/security", {"password_login": False})
        uid = self.a.call("GET", "/api/me")[1]["id"]
        self.assertEqual(self.owner.call("POST", f"/api/admin/users/{uid}/password", {"password": "nouveau-pass-1"})[0], 200)
        self.assertEqual(Client(self.app, "10.2.0.21").login("a@a.ma", "nouveau-pass-1")[0], 200)


def pem_header(cert_pem, fmt):
    if fmt == "pem":
        return cert_pem.replace("\n", " ")   # Traefik/others fold the PEM onto one line
    if fmt == "escaped":
        return urllib.parse.quote(cert_pem)   # Nginx $ssl_client_escaped_cert
    der = base64.b64decode("".join(l for l in cert_pem.splitlines() if "-----" not in l))
    if fmt == "der64":
        return base64.b64encode(der).decode()   # Caddy
    return ":".join(f"{b:02X}" for b in hashlib.sha256(der).digest())   # fingerprint


class Certificates(Base):
    env = {"WEBAPP_MTLS": "staff"}

    def setUp(self):
        # certificates are made before the requirement is switched on
        self.env_on = type(self).env
        type(self).env = {}
        try:
            super().setUp()
        finally:
            type(self).env = self.env_on
        self.ops = Client(self.app, "10.2.0.2")
        self.ops.login("ops@p.ma")

    def require(self):
        self.app.env["WEBAPP_MTLS"] = "staff"

    def make(self, client, **body):
        status, data, _ = client.call("POST", "/api/certs", {"name": "Portable", "password": "secret-p12", **body})
        self.assertEqual(status, 201, data)
        return data

    def test_generated_certificate_opens_the_staff_pages(self):
        cert = self.make(self.owner)
        self.assertIn("BEGIN CERTIFICATE", cert["certificate"])
        p12 = base64.b64decode(cert["p12"])
        p12_path = os.path.join(self.tmp.name, "c.p12")
        with open(p12_path, "wb") as f:
            f.write(p12)
        listed = subprocess.run(["openssl", "pkcs12", "-in", p12_path, "-nokeys", "-passin", "pass:secret-p12"],
                                capture_output=True, text=True)
        if listed.returncode:   # OpenSSL 3 without the legacy provider still reads PBE-SHA1-3DES with -legacy
            listed = subprocess.run(["openssl", "pkcs12", "-legacy", "-in", p12_path, "-nokeys", "-passin", "pass:secret-p12"],
                                    capture_output=True, text=True)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("owner@p.ma", listed.stdout)
        self.require()
        self.assertEqual(self.owner.call("GET", "/api/admin/overview")[0], 403)
        for fmt in ("pem", "escaped", "der64", "fp"):
            self.owner.headers = {"HTTP_X_CLIENT_CERT": pem_header(cert["certificate"], fmt)}
            self.assertEqual(self.owner.call("GET", "/api/admin/overview")[0], 200, fmt)
        listing = self.owner.call("GET", "/api/certs")[1]
        self.assertTrue(listing["required"])
        self.assertTrue(listing["presented_known"])
        # the operator's own page is closed too until they have one
        self.assertEqual(self.ops.call("GET", "/api/ops/schedules")[0], 403)

    def test_certificate_is_checked_at_login(self):
        cert = self.make(self.owner)
        self.require()
        browser = Client(self.app, "10.2.0.30")
        status, data = browser.login("owner@p.ma")
        self.assertEqual(status, 403)
        self.assertIn("Certificat client requis", data["error"])
        browser.headers = {"HTTP_X_CLIENT_CERT": pem_header(cert["certificate"], "escaped")}
        self.assertEqual(browser.login("owner@p.ma")[0], 200)
        # a passkey does not replace the certificate for the team
        device = self.register(browser)
        self.assertEqual(self.passkey_login(device)[1], 403)

    def test_someone_elses_certificate_does_not_count(self):
        mine = self.make(self.ops)
        self.require()
        self.owner.headers = {"HTTP_X_CLIENT_CERT": pem_header(mine["certificate"], "der64")}
        self.assertEqual(self.owner.call("GET", "/api/admin/overview")[0], 403)
        self.ops.headers = {"HTTP_X_CLIENT_CERT": pem_header(mine["certificate"], "der64")}
        self.assertEqual(self.ops.call("GET", "/api/admin/overview")[0], 200)

    def test_clients_are_not_asked_for_a_certificate(self):
        self.require()
        self.assertEqual(self.a.call("GET", "/api/monitors")[0], 200)
        self.assertEqual(Client(self.app, "10.2.0.31").login("a@a.ma")[0], 200)
        self.assertEqual(self.a.call("GET", "/api/certs")[0], 403)

    def test_revocation_is_immediate(self):
        cert = self.make(self.owner)
        spare = self.make(self.owner, name="Secours")
        self.require()
        self.owner.headers = {"HTTP_X_CLIENT_CERT": pem_header(spare["certificate"], "fp")}
        self.assertEqual(self.owner.call("POST", f"/api/certs/{cert['id']}/revoke")[0], 200)
        self.owner.headers = {"HTTP_X_CLIENT_CERT": pem_header(cert["certificate"], "fp")}
        self.assertEqual(self.owner.call("GET", "/api/admin/overview")[0], 403)
        actions = [r["action"] for r in self.app.db.all("SELECT action FROM audit")]
        self.assertIn("cert.revoke", actions)

    def test_signing_a_request_keeps_the_key_on_the_device(self):
        key, csr = os.path.join(self.tmp.name, "k.pem"), os.path.join(self.tmp.name, "r.csr")
        subprocess.run(["openssl", "req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
                        "-keyout", key, "-out", csr, "-subj", "/CN=ops"], check=True, capture_output=True)
        with open(csr) as f:
            cert = self.make(self.ops, csr=f.read())
        self.assertNotIn("p12", cert)
        ca = os.path.join(self.tmp.name, "ca.pem")
        status, body, headers = self.ops.call("GET", "/api/certs/ca")
        self.assertEqual(status, 200)
        with open(ca, "wb") as f:
            f.write(body)
        leaf = os.path.join(self.tmp.name, "leaf.pem")
        with open(leaf, "w") as f:
            f.write(cert["certificate"])
        check = subprocess.run(["openssl", "verify", "-CAfile", ca, "-purpose", "sslclient", leaf], capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertEqual(self.ops.call("POST", "/api/certs", {"csr": "pas une demande"})[0], 400)

    def test_who_may_create_and_see_certificates(self):
        owner_id = self.owner.call("GET", "/api/me")[1]["id"]
        client_id = self.a.call("GET", "/api/me")[1]["id"]
        ops_id = self.ops.call("GET", "/api/me")[1]["id"]
        self.assertEqual(self.ops.call("POST", "/api/certs", {"user_id": owner_id, "password": "secret-p12"})[0], 403)
        self.assertEqual(self.owner.call("POST", "/api/certs", {"user_id": client_id, "password": "secret-p12"})[0], 404)
        self.make(self.owner, user_id=ops_id)
        self.make(self.owner)
        self.assertEqual(self.owner.call("POST", "/api/certs", {"password": "court"})[0], 400)
        self.assertEqual(self.owner.call("POST", "/api/certs", {"password": "secret-p12", "days": 5000})[0], 400)
        self.assertEqual(len(self.owner.call("GET", "/api/certs")[1]["certs"]), 2)
        mine = self.ops.call("GET", "/api/certs")[1]["certs"]
        self.assertEqual([c["email"] for c in mine], ["ops@p.ma"])
        owners = [c for c in self.owner.call("GET", "/api/certs")[1]["certs"] if c["email"] == "owner@p.ma"]
        self.assertEqual(self.ops.call("POST", f"/api/certs/{owners[0]['id']}/revoke")[0], 404)

    def test_command_line_gives_the_first_certificate(self):
        out = os.path.join(self.tmp.name, "moi.p12")
        cli.main(["cert", "--db", self.path, "--email", "owner@p.ma", "--out", out, "--password", "secret-p12"])
        self.assertTrue(os.path.getsize(out) > 0)
        self.assertEqual(oct(os.stat(out).st_mode & 0o777), "0o600")
        fp = self.app.db.one("SELECT fingerprint FROM client_certs")["fingerprint"]
        self.require()
        self.owner.headers = {"HTTP_X_CLIENT_CERT": fp}
        self.assertEqual(self.owner.call("GET", "/api/admin/overview")[0], 200)
        with self.assertRaises(SystemExit):
            cli.main(["cert", "--db", self.path, "--email", "a@a.ma", "--out", out, "--password", "secret-p12"])


class HeaderFormats(unittest.TestCase):
    def test_garbage_is_no_certificate(self):
        for value in ("", None, "abc", "-----BEGIN CERTIFICATE----- nope -----END CERTIFICATE-----", "zz" * 32):
            self.assertIsNone(certs.from_header(value), value)

    def test_cbor_round_trip(self):
        value = {1: 2, 3: -7, -1: 1, -2: b"\x01" * 32, "fmt": "none", "list": [True, False, 1000, 70000]}
        self.assertEqual(webauthn.cbor_decode(cbor(value))[0], value)


if __name__ == "__main__":
    unittest.main()
