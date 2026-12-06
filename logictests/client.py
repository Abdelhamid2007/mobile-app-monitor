"""A virtual customer: its own cookies, its own variables, and the HTTP calls of a profile.

A profile action is a request template:

    {"method": "POST", "path": "/wp-json/wc/store/v1/cart/add-item",
     "headers": {"Cart-Token": "{cart_token}"}, "json": {"id": "{product.id}", "quantity": "{qty}"},
     "extract": {"order_id": "json:order_id", "cart_token": "header:Cart-Token"},
     "ok": [200, 201]}

"{name}" is read from the variables (the customer's own, then the suite's: product, account...),
"${NAME}" from the suite's secrets, then the server's environment. A value that is exactly one
placeholder keeps its type (a number stays a number). "auth" is "basic" (with "user" and
"password") or "bearer" (with "token").

Extract rules: "status", "header:Name", "json:a.b[0].c", "json:items[*].price" (a list),
"count:json:items" (length of a list), "regex:pattern" (first group, or the whole match),
"regexall:pattern" (every match, a list), "cookie:name".

"before": ["get_cart"] runs other actions first (to fetch a fresh nonce, for example).
"""
import base64
import http.cookiejar
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

PLACEHOLDER = re.compile(r"\{([a-zA-Z_][\w.]*)\}")
SECRET = re.compile(r"\$\{([A-Z][A-Z0-9_]*)\}")
MAX_BODY = 2 * 1024 * 1024
EXCERPT = 400
SENSITIVE = re.compile(r"(pass(word)?|pwd|secret|token|key|authorization|cookie|nonce)", re.I)


class ProfileError(ValueError):
    """The profile is incomplete or wrong (missing action, unknown variable...)."""


class Response:
    def __init__(self, status, headers, body, elapsed_ms, url):
        self.status, self.headers, self.body, self.ms, self.url = status, headers, body, elapsed_ms, url
        self._json = None

    @property
    def text(self):
        return self.body.decode("utf-8", "replace")

    def json(self):
        if self._json is None:
            try:
                self._json = json.loads(self.body or b"null")
            except ValueError:
                self._json = False
        return None if self._json is False else self._json


def lookup(data, dotted):
    """data["a"]["b"]... for "a.b"; lists by index ("items.0" or "items[0]"); [*] maps over a list."""
    parts = [p for p in re.split(r"\.|\[|\]", dotted) if p != ""]

    def walk(value, rest):
        if not rest:
            return value
        key, rest = rest[0], rest[1:]
        if key == "*":
            if not isinstance(value, list):
                return None
            return [walk(v, rest) for v in value]
        if isinstance(value, list):
            try:
                return walk(value[int(key)], rest)
            except (ValueError, IndexError):
                return None
        if isinstance(value, dict):
            return walk(value.get(key), rest) if key in value else None
        return None
    return walk(data, parts)


def resolve(value, variables, secrets):
    """Fills the placeholders of a template (strings, lists and dicts, recursively)."""
    if isinstance(value, dict):
        return {k: resolve(v, variables, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, variables, secrets) for v in value]
    if not isinstance(value, str):
        return value

    def secret(m):
        if m.group(1) not in secrets:
            raise ProfileError(f"le secret {m.group(1)} n'est pas défini")
        return str(secrets[m.group(1)])
    value = SECRET.sub(secret, value)
    whole = PLACEHOLDER.fullmatch(value)
    if whole:
        found = lookup(variables, whole.group(1))
        if found is None:
            raise ProfileError(f"variable inconnue : {{{whole.group(1)}}}")
        return found

    def var(m):
        found = lookup(variables, m.group(1))
        if found is None:
            raise ProfileError(f"variable inconnue : {{{m.group(1)}}}")
        return str(found)
    return PLACEHOLDER.sub(var, value)


def extract(rule, response, jar=None):
    if rule == "status":
        return response.status
    kind, _, arg = rule.partition(":")
    if kind == "header":
        for k, v in response.headers.items():
            if k.lower() == arg.lower():
                return v
        return None
    if kind == "json":
        return lookup(response.json(), arg)
    if kind == "count":
        found = extract(arg, response, jar)
        return len(found) if isinstance(found, (list, dict)) else 0
    if kind == "regexall":
        return [m if isinstance(m, str) else m[0] for m in re.findall(arg, response.text)]
    if kind == "regex":
        m = re.search(arg, response.text)
        return (m.group(1) if m.groups() else m.group(0)) if m else None
    if kind == "cookie" and jar is not None:
        return next((c.value for c in jar if c.name == arg), None)
    raise ProfileError(f"règle d'extraction inconnue : {rule}")


def redact(value):
    """A copy of headers or a body without passwords, tokens and keys, for the report."""
    if isinstance(value, dict):
        return {k: ("•••" if SENSITIVE.search(str(k)) else redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class VirtualClient:
    """One customer (or the shop's back office): cookies, variables, and a log of its calls."""

    def __init__(self, profile, name, secrets=None, variables=None, timeout=20, log=None, opener_factory=None):
        self.profile, self.name = profile, name
        self.secrets = dict(secrets or {})
        self.vars = dict(variables or {})
        self.timeout = timeout
        self.jar = http.cookiejar.CookieJar()
        self.log = log if log is not None else []
        handlers = [urllib.request.HTTPCookieProcessor(self.jar)]
        if not profile.get("follow_redirects", True):
            handlers.append(NoRedirect())
        self.opener = (opener_factory or urllib.request.build_opener)(*handlers)

    def has(self, action):
        return action in (self.profile.get("actions") or {})

    def url(self, path):
        if path.startswith(("http://", "https://")):
            return path
        return self.profile["base_url"].rstrip("/") + "/" + path.lstrip("/")

    def call(self, action, **extra):
        """Runs a profile action; returns (response, extracted values). The extracted values are
        also kept in the client's variables for the next calls (a cart token, a nonce...)."""
        spec = (self.profile.get("actions") or {}).get(action)
        if not spec:
            raise ProfileError(f"action « {action} » absente du profil")
        for first in spec.get("before") or []:   # e.g. read the cart to get a fresh nonce
            if first == action:
                raise ProfileError(f"l'action « {action} » s'appelle elle-même")
            self.call(first, **extra)
        variables = {"product": self.profile.get("product") or {}, **self.profile.get("vars", {}), **self.vars, **extra}
        method = spec.get("method", "GET").upper()
        url = self.url(resolve(spec.get("path", "/"), variables, self.secrets))
        if spec.get("query"):
            q = resolve(spec["query"], variables, self.secrets)
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(q)
        headers = {"User-Agent": "mobile-app-monitor/logic-tests", "Accept": "application/json, text/html;q=0.9"}
        headers.update({k: str(v) for k, v in resolve(self.profile.get("headers", {}), variables, self.secrets).items()})
        headers.update({k: str(v) for k, v in resolve(spec.get("headers", {}), variables, self.secrets).items()})
        auth = spec.get("auth") or self.profile.get("auth")
        if auth:
            auth = resolve(auth, variables, self.secrets)
            if auth.get("type") == "basic":
                headers["Authorization"] = "Basic " + base64.b64encode(
                    f"{auth.get('user', '')}:{auth.get('password', '')}".encode()).decode()
            elif auth.get("type") == "bearer":
                headers["Authorization"] = f"Bearer {auth.get('token', '')}"
        data, shown = None, None
        if "json" in spec:
            body = resolve(spec["json"], variables, self.secrets)
            data, shown = json.dumps(body).encode(), body
            headers["Content-Type"] = "application/json"
        elif "form" in spec:
            body = resolve(spec["form"], variables, self.secrets)
            data, shown = urllib.parse.urlencode(body).encode(), body
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        started = time.monotonic()
        try:
            with self.opener.open(req, timeout=self.timeout) as r:
                response = Response(r.status, dict(r.headers), r.read(MAX_BODY), 0, r.geturl())
        except urllib.error.HTTPError as e:
            response = Response(e.code, dict(e.headers or {}), e.read(MAX_BODY) if e.fp else b"", 0, url)
        except (urllib.error.URLError, OSError) as e:
            response = Response(0, {}, str(getattr(e, "reason", e)).encode(), 0, url)
        response.ms = round((time.monotonic() - started) * 1000)
        values = {}
        for key, rule in (spec.get("extract") or {}).items():
            values[key] = extract(rule, response, self.jar)
        self.vars.update({k: v for k, v in values.items() if v is not None})
        self.log.append({"client": self.name, "action": action, "method": method,
                         "url": url.split("?")[0], "status": response.status, "ms": response.ms,
                         "request": redact(shown) if shown is not None else None,
                         "response": response.text[:EXCERPT], "extracted": redact(values), "ts": time.time()})
        return response, values

    def ok(self, action, response):
        spec = self.profile["actions"][action]
        return response.status in spec.get("ok", [200, 201, 202, 204]) or \
            (not spec.get("ok") and 200 <= response.status < 300)

    def cookies(self):
        """The cookies, in Playwright's format, to open a page as this customer."""
        return [{"name": c.name, "value": c.value, "domain": c.domain, "path": c.path or "/"} for c in self.jar]
