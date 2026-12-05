"""Results of the AI testers, read in the web app: downloads the encrypted artifacts of a run,
decrypts them with the private key (like scripts/collect.sh) and indexes each persona's
screens, findings and report.

Env: RESULTS_PRIVATE_KEY, the path of the private key setup.sh created
(~/.mobile-agent-testers/<owner>_<repo>.pem). Without it nothing can be read: the artifacts of
a public repository are encrypted on purpose."""
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import zipfile

from . import github

SCREEN = re.compile(r"^(\d{2,3})\.png$")
VIDEO = re.compile(r"^[\w.-]+\.(mp4|webm)$")
MAX_MEMBER = 100 * 2 ** 20
SEVERITIES = ("blocker", "major", "minor", "cosmetic")


class ResultsError(RuntimeError):
    pass


def private_key(env):
    path = env.get("RESULTS_PRIVATE_KEY", "")
    if not path or not os.path.isfile(path):
        raise ResultsError("RESULTS_PRIVATE_KEY n'est pas configuré sur le serveur : "
                           "indique le chemin de la clé privée créée par setup.sh.")
    return path


def decrypt(enc, key_bin, key_path):
    """The tgz bytes of one encrypted results archive."""
    try:
        password = subprocess.run(["openssl", "pkeyutl", "-decrypt", "-inkey", key_path, "-pkeyopt",
                                   "rsa_padding_mode:oaep"], input=key_bin, capture_output=True, check=True,
                                  timeout=30).stdout
        return subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-pass", "env:MAM_RESULTS_PASS"],
                              input=enc, capture_output=True, check=True, timeout=120,
                              env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                                   "MAM_RESULTS_PASS": password.decode().strip()}).stdout
    except FileNotFoundError:
        raise ResultsError("openssl est introuvable sur le serveur.")
    except subprocess.CalledProcessError:
        raise ResultsError("Déchiffrement impossible : la clé privée ne correspond pas à results_public.pem.")


def safe_extract(tgz, dest):
    """Extracts only plain files and folders that stay inside dest: the archive comes from jobs that
    ran untrusted code."""
    try:
        archive = tarfile.open(fileobj=io.BytesIO(tgz), mode="r:gz")
    except tarfile.TarError:
        raise ResultsError("Archive de résultats illisible.")
    root = os.path.realpath(dest)
    with archive:
        for m in archive.getmembers():
            target = os.path.realpath(os.path.join(root, m.name))
            if not (target == root or target.startswith(root + os.sep)):
                raise ResultsError(f"Archive refusée : {m.name} sort du dossier.")
            if m.isdir():
                os.makedirs(target, exist_ok=True)
            elif m.isfile():
                if m.size > MAX_MEMBER:
                    raise ResultsError(f"Archive refusée : {m.name} est trop gros.")
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with archive.extractfile(m) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
            else:
                raise ResultsError(f"Archive refusée : {m.name} n'est pas un fichier ordinaire.")


def collect(run_id, base_dir, env, urlopen=None, opener=None):
    """Downloads and decrypts every results-* artifact of the run into base_dir/<run_id>/.
    Returns the names of the artifacts read."""
    key = private_key(env)
    kwargs = {"urlopen": urlopen} if urlopen else {}
    arts = [a for a in github.artifacts(run_id, env, **kwargs) if a["name"].startswith("results-") and not a["expired"]]
    if not arts:
        raise ResultsError("Aucun résultat à lire : l'exécution tourne encore, ou ses résultats ont expiré (14 jours).")
    out = os.path.join(base_dir, str(int(run_id)))
    done = []
    for a in arts:
        dl = {"opener": opener} if opener else {}
        if urlopen:
            dl["plain_urlopen"] = urlopen
        data = github.download_artifact(a["id"], env, **dl)
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise ResultsError(f"{a['name']} : zip illisible.")
        names = z.namelist()
        for key_name in [n for n in names if n.endswith(".key.bin") and "/" not in n]:
            name = key_name[:-len(".key.bin")]
            if not re.match(r"^[\w.-]+$", name) or f"{name}.tgz.enc" not in names:
                continue
            dest = os.path.join(out, name)
            shutil.rmtree(dest, ignore_errors=True)
            os.makedirs(dest)
            safe_extract(decrypt(z.read(f"{name}.tgz.enc"), z.read(key_name), key), dest)
            done.append(name)
    return done


def _text(v, n=300):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:n]


def index(run_dir, personas=None):
    """One entry per persona found in a collected run: score, issues, screens, report, video."""
    personas = {p["id"]: p for p in (personas or [])}
    out = []
    if not os.path.isdir(run_dir):
        return out
    for artifact in sorted(os.listdir(run_dir)):
        results = os.path.join(run_dir, artifact, "results")
        if not os.path.isdir(results):
            continue
        for persona in sorted(os.listdir(results)):
            folder = os.path.join(results, persona)
            if not os.path.isdir(folder) or not re.match(r"^[\w.-]+$", persona):
                continue
            files = os.listdir(folder)
            entry = {"persona": persona, "artifact": artifact, "platform": personas.get(persona, {}).get("platform"),
                     "device": (personas.get(persona, {}).get("device") or {}).get("name") or
                     (personas.get(persona, {}).get("device") or {}).get("simulator"),
                     "locale": personas.get(persona, {}).get("locale"), "goal": personas.get(persona, {}).get("goal"),
                     "score": None, "issues": [],
                     "screens": sorted((f for f in files if SCREEN.match(f)), key=lambda f: int(SCREEN.match(f).group(1))),
                     "videos": sorted(f for f in files if VIDEO.match(f)),
                     "report": "report.md" in files}
            try:
                with open(os.path.join(folder, "findings.json"), encoding="utf-8") as f:
                    data = json.load(f)
                score = data.get("score")
                entry["score"] = float(score) if isinstance(score, (int, float)) and 0 <= score <= 10 else None
                for i in data.get("issues") or []:
                    if isinstance(i, dict):
                        sev = _text(i.get("severity"), 20).lower()
                        entry["issues"].append({"title": _text(i.get("title")), "severity": sev if sev in SEVERITIES else "minor",
                                                "screen": _text(i.get("screen"), 80),
                                                "screens": [_text(s, 5) for s in (i.get("screens") or []) if _text(s, 5)][:20]})
            except (OSError, ValueError, AttributeError):
                pass
            out.append(entry)
    return out


def file_path(run_dir, artifact, persona, name):
    """The path of a file a viewer may read (a screen, a video or the report), or None."""
    if not (re.match(r"^[\w.-]+$", artifact) and re.match(r"^[\w.-]+$", persona)):
        return None
    if not (SCREEN.match(name) or VIDEO.match(name) or name == "report.md"):
        return None
    path = os.path.join(run_dir, artifact, "results", persona, name)
    return path if os.path.isfile(path) else None
