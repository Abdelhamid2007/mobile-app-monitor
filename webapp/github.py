"""AI test runs: starts the agent-testers workflow on GitHub and lists its runs.

Env: GITHUB_TOKEN (a fine-grained token with Actions: read and write on the repository),
GITHUB_REPO (owner/name, default Abdelhamid2007/mobile-app-monitor)."""
import json
import os
import urllib.error
import urllib.request

WORKFLOW = "agent-testers.yml"
API = "https://api.github.com"
INPUTS = ("android_personas", "ios_personas", "web_personas", "web_url", "brief", "source_repo", "app_id", "model")


class GitHubError(RuntimeError):
    pass


def settings(env=None):
    env = os.environ if env is None else env
    return env.get("GITHUB_TOKEN", ""), env.get("GITHUB_REPO", "Abdelhamid2007/mobile-app-monitor")


def call(method, path, body=None, env=None, urlopen=urllib.request.urlopen):
    token, _ = settings(env)
    if not token:
        raise GitHubError("GITHUB_TOKEN n'est pas configuré sur le serveur.")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "mobile-app-monitor"})
    try:
        with urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise GitHubError(f"GitHub a refusé la demande (HTTP {e.code}).")
    except OSError as e:
        raise GitHubError(f"GitHub injoignable ({type(e).__name__}).")


def dispatch(inputs, env=None, urlopen=urllib.request.urlopen):
    _, repo = settings(env)
    clean = {k: str(v) for k, v in inputs.items() if k in INPUTS and str(v).strip()}
    call("POST", f"/repos/{repo}/actions/workflows/{WORKFLOW}/dispatches", {"ref": "main", "inputs": clean}, env, urlopen)
    return clean


def runs(env=None, urlopen=urllib.request.urlopen, limit=20):
    _, repo = settings(env)
    data = call("GET", f"/repos/{repo}/actions/workflows/{WORKFLOW}/runs?per_page={limit}", None, env, urlopen)
    return [{"id": r.get("id"), "status": r.get("status"), "conclusion": r.get("conclusion"),
             "created": r.get("created_at"), "url": r.get("html_url"), "title": r.get("display_title")}
            for r in data.get("workflow_runs", [])]


def _run_view(r):
    return {"id": r.get("id"), "status": r.get("status"), "conclusion": r.get("conclusion"),
            "created": r.get("created_at"), "updated": r.get("updated_at"), "url": r.get("html_url"),
            "title": r.get("display_title"), "event": r.get("event"), "branch": r.get("head_branch"),
            "actor": (r.get("triggering_actor") or r.get("actor") or {}).get("login")}


def run(run_id, env=None, urlopen=urllib.request.urlopen):
    _, repo = settings(env)
    return _run_view(call("GET", f"/repos/{repo}/actions/runs/{int(run_id)}", None, env, urlopen))


def jobs(run_id, env=None, urlopen=urllib.request.urlopen):
    """The jobs of a run (one per persona and per build) with their steps: the runners' work."""
    _, repo = settings(env)
    data = call("GET", f"/repos/{repo}/actions/runs/{int(run_id)}/jobs?per_page=100", None, env, urlopen)
    return [{"id": j.get("id"), "name": j.get("name"), "status": j.get("status"), "conclusion": j.get("conclusion"),
             "started": j.get("started_at"), "completed": j.get("completed_at"), "url": j.get("html_url"),
             "runner": j.get("runner_name"), "labels": j.get("labels") or [],
             "steps": [{"name": s.get("name"), "status": s.get("status"), "conclusion": s.get("conclusion"),
                        "number": s.get("number"), "started": s.get("started_at"), "completed": s.get("completed_at")}
                       for s in j.get("steps") or []]}
            for j in data.get("jobs", [])]


def cancel(run_id, env=None, urlopen=urllib.request.urlopen):
    _, repo = settings(env)
    call("POST", f"/repos/{repo}/actions/runs/{int(run_id)}/cancel", None, env, urlopen)


def rerun_failed(run_id, env=None, urlopen=urllib.request.urlopen):
    _, repo = settings(env)
    call("POST", f"/repos/{repo}/actions/runs/{int(run_id)}/rerun-failed-jobs", None, env, urlopen)


def artifacts(run_id, env=None, urlopen=urllib.request.urlopen):
    _, repo = settings(env)
    data = call("GET", f"/repos/{repo}/actions/runs/{int(run_id)}/artifacts?per_page=100", None, env, urlopen)
    return [{"id": a.get("id"), "name": a.get("name"), "bytes": a.get("size_in_bytes"), "expired": a.get("expired")}
            for a in data.get("artifacts", [])]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def download_artifact(artifact_id, env=None, opener=None, plain_urlopen=urllib.request.urlopen, limit=200 * 2 ** 20):
    """The zip of an artifact. GitHub answers with a redirect to a signed storage address,
    which must be fetched without the token."""
    token, repo = settings(env)
    if not token:
        raise GitHubError("GITHUB_TOKEN n'est pas configuré sur le serveur.")
    opener = opener or urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request(f"{API}/repos/{repo}/actions/artifacts/{int(artifact_id)}/zip", headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "mobile-app-monitor"})
    try:
        resp = opener.open(req, timeout=60)
        location = None
        data = resp.read(limit + 1)
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303, 307, 308):
            raise GitHubError(f"GitHub a refusé le téléchargement (HTTP {e.code}).")
        location = e.headers.get("Location")
    except OSError as e:
        raise GitHubError(f"GitHub injoignable ({type(e).__name__}).")
    if location:
        try:
            with plain_urlopen(urllib.request.Request(location, headers={"User-Agent": "mobile-app-monitor"}), timeout=120) as r:
                data = r.read(limit + 1)
        except OSError as e:
            raise GitHubError(f"Téléchargement de l'artefact impossible ({type(e).__name__}).")
    if len(data) > limit:
        raise GitHubError("Artefact trop gros.")
    return data
