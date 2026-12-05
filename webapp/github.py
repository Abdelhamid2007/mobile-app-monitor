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
