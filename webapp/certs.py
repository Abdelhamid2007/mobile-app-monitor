"""Client certificates (mTLS) for the platform team, with the openssl command.

The app keeps its own small certificate authority in <data>/pki/. The reverse proxy (Caddy,
Nginx) asks the browser for a certificate signed by this authority on the team's address and
passes it on in a header; the app then checks that the certificate belongs to the signed-in
person and has not been revoked. Revocation is immediate: the app checks the fingerprint at
every request, no revocation list to publish."""
import base64
import calendar
import hashlib
import os
import re
import secrets
import subprocess
import tempfile
import time
import urllib.parse


class CertError(ValueError):
    pass


def _run(args, input=None, env=None):
    try:
        r = subprocess.run(["openssl"] + args, input=input, capture_output=True, timeout=60,
                           env=dict({"PATH": os.environ.get("PATH", "/usr/bin:/bin")}, **(env or {})))
    except FileNotFoundError:
        raise CertError("openssl est introuvable sur le serveur.")
    if r.returncode != 0:
        raise CertError((r.stderr.decode(errors="replace").strip().splitlines() or ["openssl a échoué"])[0][:200])
    return r.stdout


def ensure_ca(pki_dir):
    """The authority's key and certificate, created on first use (10 years)."""
    key, cert = os.path.join(pki_dir, "ca.key"), os.path.join(pki_dir, "ca.pem")
    if not (os.path.isfile(key) and os.path.isfile(cert)):
        os.makedirs(pki_dir, mode=0o700, exist_ok=True)
        _run(["req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-keyout", key,
              "-out", cert, "-days", "3650", "-subj", "/O=mobile-app-monitor/CN=mobile-app-monitor client CA",
              "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign"])
        os.chmod(key, 0o600)
    return key, cert


def ca_pem(pki_dir):
    with open(ensure_ca(pki_dir)[1], encoding="ascii") as f:
        return f.read()


def fingerprint(cert_pem):
    der = _run(["x509", "-outform", "DER"], input=cert_pem.encode())
    return hashlib.sha256(der).hexdigest()


def describe(cert_pem):
    out = _run(["x509", "-noout", "-subject", "-enddate", "-serial", "-nameopt", "RFC2253"], input=cert_pem.encode()).decode()
    info = dict(line.split("=", 1) for line in out.strip().splitlines() if "=" in line)
    not_after = calendar.timegm(time.strptime(" ".join(info["notAfter"].replace(" GMT", "").split()), "%b %d %H:%M:%S %Y"))
    return {"subject": info.get("subject", "").strip(), "serial": info.get("serial", ""), "not_after": not_after}


def sign_csr(pki_dir, csr_pem, days):
    """Signs a request made on the person's own machine: their private key never leaves it."""
    if "BEGIN CERTIFICATE REQUEST" not in csr_pem or len(csr_pem) > 20000:
        raise CertError("Demande de certificat (CSR) attendue au format PEM.")
    _run(["req", "-verify", "-noout"], input=csr_pem.encode())   # the request is signed by its own key
    key, cert = ensure_ca(pki_dir)
    with tempfile.TemporaryDirectory() as tmp:
        csr, ext = os.path.join(tmp, "req.csr"), os.path.join(tmp, "ext.cnf")
        with open(csr, "w") as f:
            f.write(csr_pem)
        with open(ext, "w") as f:
            f.write("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=clientAuth\n")
        return _run(["x509", "-req", "-in", csr, "-CA", cert, "-CAkey", key, "-set_serial", "0x" + secrets.token_hex(16),
                     "-days", str(int(days)), "-sha256", "-extfile", ext]).decode()


def generate(pki_dir, common_name, password, days):
    """Key, certificate and a password-protected .p12 to import in the browser. The server keeps
    neither the key nor the .p12."""
    if len(password or "") < 8:
        raise CertError("Le mot de passe du fichier .p12 doit faire au moins 8 caractères.")
    cn = re.sub(r"[^\w@.+ -]", "", common_name)[:64] or "utilisateur"
    with tempfile.TemporaryDirectory() as tmp:
        key, csr = os.path.join(tmp, "key.pem"), os.path.join(tmp, "req.csr")
        _run(["req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-keyout", key,
              "-out", csr, "-subj", f"/O=mobile-app-monitor/CN={cn}"])
        with open(csr) as f:
            cert_pem = sign_csr(pki_dir, f.read(), days)
        cert = os.path.join(tmp, "cert.pem")
        with open(cert, "w") as f:
            f.write(cert_pem)
        # 3DES and SHA-1 MAC: the format macOS Keychain, Windows and Firefox all import
        p12 = _run(["pkcs12", "-export", "-inkey", key, "-in", cert, "-certfile", ensure_ca(pki_dir)[1],
                    "-name", f"mobile-app-monitor {cn}", "-keypbe", "PBE-SHA1-3DES", "-certpbe", "PBE-SHA1-3DES",
                    "-macalg", "sha1", "-passout", "env:MAM_P12_PASS"], env={"MAM_P12_PASS": password})
    return cert_pem, p12


def from_header(value):
    """SHA-256 fingerprint of the certificate the proxy passed on: a PEM (raw or URL-encoded, as
    Nginx's $ssl_client_escaped_cert), base64 DER (Caddy's certificate_der_base64) or a hex
    fingerprint. None when there is none."""
    value = (value or "").strip()
    if not value or value in ("-", "(null)"):
        return None
    if "%" in value:   # URL-encoded (Nginx $ssl_client_escaped_cert)
        value = urllib.parse.unquote(value)
    if value.startswith("-----BEGIN"):
        m = re.search(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----", value, re.S)
        value = re.sub(r"\s+", "", m.group(1)) if m else ""
    else:
        hexa = value.replace(":", "").lower()
        if re.fullmatch(r"[0-9a-f]{64}", hexa):
            return hexa
    try:
        der = base64.b64decode(value, validate=True)
    except ValueError:
        return None
    if len(der) < 64 or der[0] != 0x30:   # an X.509 certificate is a DER SEQUENCE
        return None
    return hashlib.sha256(der).hexdigest()
