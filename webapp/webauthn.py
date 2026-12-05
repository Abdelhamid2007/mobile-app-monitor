"""Passkeys (WebAuthn), with the standard library and the openssl command.

Registration: the browser's authenticator creates a key pair and returns its public key inside a
CBOR "attestation object"; we keep the public key (no attestation statement is checked: "none").
Login: the authenticator signs authenticatorData + SHA-256(clientDataJSON) with the private key,
which never leaves the device; we check the signature with the stored public key.

Algorithms: ES256 (-7, P-256), RS256 (-257) and EdDSA (-8, Ed25519): what phones, laptops and
security keys use."""
import base64
import hashlib
import json
import os
import struct
import subprocess
import tempfile

ES256, RS256, EDDSA = -7, -257, -8
ALGORITHMS = (ES256, EDDSA, RS256)
FLAG_UP, FLAG_UV, FLAG_AT = 0x01, 0x04, 0x40


class WebAuthnError(ValueError):
    pass


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64url(text):
    try:
        text = str(text)
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError):
        raise WebAuthnError("encodage base64url invalide")


# CBOR: only what attestation objects and COSE keys use
def cbor_decode(data, pos=0):
    def length(info, pos):
        if info < 24:
            return info, pos
        size = {24: 1, 25: 2, 26: 4, 27: 8}.get(info)
        if size is None or pos + size > len(data):
            raise WebAuthnError("CBOR invalide")
        return int.from_bytes(data[pos:pos + size], "big"), pos + size

    if pos >= len(data):
        raise WebAuthnError("CBOR tronqué")
    major, info = data[pos] >> 5, data[pos] & 31
    pos += 1
    if major == 7:
        simple = {20: False, 21: True, 22: None}
        if info in simple:
            return simple[info], pos
        raise WebAuthnError("CBOR : valeur non prise en charge")
    n, pos = length(info, pos)
    if major == 0:
        return n, pos
    if major == 1:
        return -1 - n, pos
    if major in (2, 3):
        if pos + n > len(data):
            raise WebAuthnError("CBOR tronqué")
        raw = data[pos:pos + n]
        return (raw if major == 2 else raw.decode()), pos + n
    if major == 4:
        items = []
        for _ in range(n):
            item, pos = cbor_decode(data, pos)
            items.append(item)
        return items, pos
    if major == 5:
        out = {}
        for _ in range(n):
            k, pos = cbor_decode(data, pos)
            v, pos = cbor_decode(data, pos)
            out[k] = v
        return out, pos
    raise WebAuthnError("CBOR : type non pris en charge")


# DER, to give openssl the public key as a PEM SubjectPublicKeyInfo
def _der(tag, body):
    n = len(body)
    if n < 128:
        size = bytes([n])
    else:
        raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
        size = bytes([0x80 | len(raw)]) + raw
    return bytes([tag]) + size + body


def _der_int(value):
    raw = value.lstrip(b"\x00") or b"\x00"
    if raw[0] & 0x80:
        raw = b"\x00" + raw
    return _der(0x02, raw)


def cose_to_pem(cose):
    """(PEM, algorithm) of a COSE public key."""
    alg, kty = cose.get(3), cose.get(1)
    if alg == ES256 and kty == 2 and cose.get(-1) == 1:
        x, y = cose.get(-2), cose.get(-3)
        if not (isinstance(x, bytes) and isinstance(y, bytes) and len(x) == len(y) == 32):
            raise WebAuthnError("clé P-256 invalide")
        der = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200") + b"\x04" + x + y
    elif alg == EDDSA and kty == 1 and cose.get(-1) == 6:
        x = cose.get(-2)
        if not (isinstance(x, bytes) and len(x) == 32):
            raise WebAuthnError("clé Ed25519 invalide")
        der = bytes.fromhex("302a300506032b6570032100") + x
    elif alg == RS256 and kty == 3:
        n, e = cose.get(-1), cose.get(-2)
        if not (isinstance(n, bytes) and isinstance(e, bytes) and len(n) >= 256):
            raise WebAuthnError("clé RSA invalide")
        algid = _der(0x30, _der(0x06, bytes.fromhex("2a864886f70d010101")) + b"\x05\x00")
        der = _der(0x30, algid + _der(0x03, b"\x00" + _der(0x30, _der_int(n) + _der_int(e))))
    else:
        raise WebAuthnError(f"algorithme de clé non pris en charge ({alg})")
    pem = base64.encodebytes(der).decode().replace("\n", "")
    lines = "\n".join(pem[i:i + 64] for i in range(0, len(pem), 64))
    return f"-----BEGIN PUBLIC KEY-----\n{lines}\n-----END PUBLIC KEY-----\n", alg


def verify_signature(pem, alg, signature, data):
    with tempfile.TemporaryDirectory() as tmp:
        paths = {k: os.path.join(tmp, k) for k in ("key.pem", "sig", "data")}
        for k, v in (("key.pem", pem.encode()), ("sig", signature), ("data", data)):
            with open(paths[k], "wb") as f:
                f.write(v)
        if alg == EDDSA:
            cmd = ["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", paths["key.pem"], "-rawin",
                   "-in", paths["data"], "-sigfile", paths["sig"]]
        else:
            cmd = ["openssl", "dgst", "-sha256", "-verify", paths["key.pem"], "-signature", paths["sig"], paths["data"]]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=15)
        except FileNotFoundError:
            raise WebAuthnError("openssl est introuvable sur le serveur")
        return r.returncode == 0


def parse_auth_data(auth):
    if len(auth) < 37:
        raise WebAuthnError("authenticatorData trop court")
    out = {"rp_id_hash": auth[:32], "flags": auth[32], "sign_count": struct.unpack(">I", auth[33:37])[0]}
    if out["flags"] & FLAG_AT:
        if len(auth) < 55:
            raise WebAuthnError("authenticatorData tronqué")
        n = struct.unpack(">H", auth[53:55])[0]
        out["credential_id"] = auth[55:55 + n]
        out["cose"], _ = cbor_decode(auth, 55 + n)
    return out


def check_client_data(raw, kind, challenge, origin):
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise WebAuthnError("clientDataJSON illisible")
    if data.get("type") != kind:
        raise WebAuthnError("type de cérémonie inattendu")
    if data.get("challenge") != challenge:
        raise WebAuthnError("défi inconnu ou expiré")
    if data.get("origin") != origin:
        raise WebAuthnError(f"origine inattendue : {data.get('origin')}")
    return data


def check_flags(parsed, rp_id, need_uv=False):
    if parsed["rp_id_hash"] != hashlib.sha256(rp_id.encode()).digest():
        raise WebAuthnError("la clé appartient à un autre site")
    if not parsed["flags"] & FLAG_UP:
        raise WebAuthnError("présence de l'utilisateur non confirmée")
    if need_uv and not parsed["flags"] & FLAG_UV:
        raise WebAuthnError("l'utilisateur n'a pas été vérifié (code ou biométrie)")


def verify_registration(credential, challenge, origin, rp_id):
    """Checks a navigator.credentials.create() answer. Returns the passkey to keep."""
    resp = credential.get("response") or {}
    client = unb64url(resp.get("clientDataJSON", ""))
    check_client_data(client, "webauthn.create", challenge, origin)
    att, _ = cbor_decode(unb64url(resp.get("attestationObject", "")))
    if not isinstance(att, dict) or not isinstance(att.get("authData"), bytes):
        raise WebAuthnError("attestationObject invalide")
    parsed = parse_auth_data(att["authData"])
    check_flags(parsed, rp_id)
    if "credential_id" not in parsed:
        raise WebAuthnError("aucune clé dans la réponse")
    if b64url(parsed["credential_id"]) != credential.get("id"):
        raise WebAuthnError("identifiant de clé incohérent")
    pem, alg = cose_to_pem(parsed["cose"])
    transports = [t for t in resp.get("transports") or [] if t in ("usb", "nfc", "ble", "internal", "hybrid", "smart-card")]
    return {"credential_id": credential["id"], "public_key": pem, "alg": alg, "sign_count": parsed["sign_count"],
            "transports": transports, "uv": bool(parsed["flags"] & FLAG_UV)}


def verify_assertion(credential, challenge, origin, rp_id, stored):
    """Checks a navigator.credentials.get() answer against the stored passkey.
    Returns the new signature counter."""
    resp = credential.get("response") or {}
    client = unb64url(resp.get("clientDataJSON", ""))
    check_client_data(client, "webauthn.get", challenge, origin)
    auth = unb64url(resp.get("authenticatorData", ""))
    parsed = parse_auth_data(auth)
    check_flags(parsed, rp_id)
    signed = auth + hashlib.sha256(client).digest()
    if not verify_signature(stored["public_key"], stored["alg"], unb64url(resp.get("signature", "")), signed):
        raise WebAuthnError("signature invalide")
    count, old = parsed["sign_count"], stored.get("sign_count") or 0
    if (count or old) and count <= old:   # a cloned authenticator replays an old counter
        raise WebAuthnError("compteur de signatures en recul : clé peut-être copiée")
    return count
