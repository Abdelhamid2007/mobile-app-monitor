"""Business logic tests: each of the seven tests passes on a correct shop and catches its bug on a
broken one; the rules (production, consent, schedules); the web app (roles, agreements, CI hook,
continuous runs, load tests)."""
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from logictests import client as lclient  # noqa: E402
from logictests import demo_shop, engine, load, policy, templates  # noqa: E402
from webapp import auth  # noqa: E402
from webapp import logic as wlogic  # noqa: E402
from webapp.server import App  # noqa: E402
from tests.test_webapp import PASSWORD, Client  # noqa: E402

BUG_OF = {"concurrency": "oversell", "idempotency": "double_order", "authorization": "idor", "outage": "outage_crash",
          "integrity": "bad_total", "isolation": "session_mix", "transitions": "free_transitions"}


class EngineTest(unittest.TestCase):
    def play(self, test_id, bugs=(), mode="full", environment="staging"):
        server, shop, url = demo_shop.serve(bugs)
        try:
            return engine.run_test(test_id, demo_shop.profile(url, environment), demo_shop.SECRETS, mode), shop
        finally:
            server.shutdown()
            server.server_close()

    def test_every_test_passes_on_a_correct_shop_and_catches_its_bug(self):
        for test_id, bug in BUG_OF.items():
            with self.subTest(test=test_id):
                good, _ = self.play(test_id)
                self.assertEqual(good["status"], "passed", (good["summary"], good["checks"]))
                bad, _ = self.play(test_id, (bug,))
                self.assertEqual(bad["status"], "failed", (bad["summary"], bad["checks"]))
                self.assertTrue(bad["checks"] and bad["evidence"])

    def test_concurrency_never_leaves_negative_stock_when_correct(self):
        result, shop = self.play("concurrency")
        self.assertGreaterEqual(shop.products["1"]["stock"], 0)
        self.assertEqual(len([c for c in result["checks"] if c["ok"]]), 9)

    def test_evidence_never_shows_passwords_or_tokens(self):
        result, _ = self.play("authorization")
        dump = json.dumps(result["evidence"], ensure_ascii=False)
        self.assertNotIn(demo_shop.PASSWORD, dump)
        self.assertNotIn(demo_shop.ADMIN_KEY, dump)
        self.assertIn("•••", dump)

    def test_read_mode_creates_nothing(self):
        result, shop = self.play("authorization", mode="read", environment="production")
        self.assertEqual(result["status"], "skipped")   # no known order of B: nothing is created to get one
        self.assertEqual(shop.orders, {})

    def test_read_mode_transitions_checks_the_history(self):
        server, shop, url = demo_shop.serve(("free_transitions",))
        try:
            profile = demo_shop.profile(url, "production")
            shop.orders["7"] = {"id": "7", "email": "test-a@exemple.ma", "lines": [], "shipping": 0, "total": 0,
                                "status": "shipped", "history": ["pending", "shipped"]}
            profile["known_orders"] = {"A": "7"}
            result = engine.run_test("transitions", profile, demo_shop.SECRETS, "read")
            self.assertEqual(result["status"], "failed", result)
            self.assertIn("pending → shipped", result["summary"])
        finally:
            server.shutdown()
            server.server_close()

    def test_a_missing_action_skips_instead_of_failing(self):
        server, _, url = demo_shop.serve()
        try:
            profile = demo_shop.profile(url)
            del profile["actions"]["stock"]
            self.assertEqual(engine.run_test("concurrency", profile, demo_shop.SECRETS)["status"], "skipped")
            self.assertEqual(engine.run_test("concurrency", profile, {})["status"], "skipped")
            profile = demo_shop.profile(url)
            self.assertEqual(engine.run_test("isolation", profile, {})["status"], "error")   # secret missing
        finally:
            server.shutdown()
            server.server_close()

    def test_unreachable_shop_is_an_error_not_a_crash(self):
        r = engine.run_test("isolation", demo_shop.profile("http://127.0.0.1:9"), demo_shop.SECRETS, timeout=2)
        self.assertEqual(r["status"], "error")

    def test_verdict(self):
        self.assertEqual(engine.verdict([{"status": "passed"}, {"status": "skipped"}]), "passed")
        self.assertEqual(engine.verdict([{"status": "passed"}, {"status": "failed"}, {"status": "error"}]), "failed")
        self.assertEqual(engine.verdict([{"status": "skipped"}]), "skipped")

    def test_money(self):
        self.assertEqual(engine.money("1 299,90 MAD"), 1299.9)
        self.assertEqual(engine.money("1,299.90"), 1299.9)
        self.assertEqual(engine.money("12990", minor_units=True), 129.9)
        self.assertIsNone(engine.money("n/a"))


class ClientTest(unittest.TestCase):
    def test_resolve_keeps_types_and_reads_secrets(self):
        v = {"product": {"id": 12}, "account": {"email": "a@b.ma"}}
        self.assertEqual(lclient.resolve({"id": "{product.id}", "u": "/p/{product.id}", "k": "${KEY}"}, v, {"KEY": "s"}),
                         {"id": 12, "u": "/p/12", "k": "s"})
        with self.assertRaises(lclient.ProfileError):
            lclient.resolve("{nothing}", v, {})
        with self.assertRaises(lclient.ProfileError):
            lclient.resolve("${MISSING}", v, {})

    def test_lookup(self):
        data = {"items": [{"p": 1}, {"p": 2}], "a": {"b": [5]}}
        self.assertEqual(lclient.lookup(data, "items[*].p"), [1, 2])
        self.assertEqual(lclient.lookup(data, "a.b[0]"), 5)
        self.assertIsNone(lclient.lookup(data, "a.c"))

    def test_redact(self):
        self.assertEqual(lclient.redact({"password": "x", "user": {"api_key": "y", "name": "n"}}),
                         {"password": "•••", "user": {"api_key": "•••", "name": "n"}})


class PolicyTest(unittest.TestCase):
    def test_production_never_runs_write_tests(self):
        for trigger in policy.TRIGGERS:
            plan = dict((t, m) for t, m, _ in policy.plan("production", policy.IDS, trigger, True))
            self.assertTrue(all(plan[t] is None for t in policy.WRITE))
            self.assertTrue(all(plan[t] == "read" for t in policy.READ))

    def test_write_tests_need_staging_on_demand_and_consent(self):
        def mode(trigger, consent):
            return dict((t, m) for t, m, _ in policy.plan("staging", ["concurrency", "authorization"], trigger, consent))
        self.assertEqual(mode("manual", True), {"concurrency": "full", "authorization": "full"})
        self.assertEqual(mode("release", True)["concurrency"], "full")
        self.assertEqual(mode("manual", False), {"concurrency": None, "authorization": "read"})
        for trigger in ("weekly", "peak", "continuous"):
            self.assertEqual(mode(trigger, True), {"concurrency": None, "authorization": "read"})

    def test_continuous_keeps_only_read_tests(self):
        self.assertEqual(policy.allowed_continuous(policy.IDS), ["authorization", "isolation", "transitions"])


class TemplatesTest(unittest.TestCase):
    def test_every_template_is_valid(self):
        for name in templates.TEMPLATES:
            with self.subTest(template=name):
                templates.validate(templates.template(name))
        templates.validate(demo_shop.profile("http://127.0.0.1:1"))

    def test_woocommerce_covers_the_tests_but_outage(self):
        cov = templates.coverage(templates.template("woocommerce"))
        self.assertEqual([t for t, missing in cov.items() if missing], ["outage"])
        self.assertIn("WC_CONSUMER_KEY", templates.secrets_used(templates.template("woocommerce")))

    def test_plain_passwords_are_refused(self):
        p = templates.template("custom")
        p["accounts"]["A"]["password"] = "en-clair"
        with self.assertRaises(ValueError):
            templates.validate(p)
        p = templates.template("custom")
        p["environment"] = "prod"
        with self.assertRaises(ValueError):
            templates.validate(p)


class LoadTest(unittest.TestCase):
    def test_limits(self):
        plan = load.clean({"vus": 50, "duration_s": 300, "paths": ["/", "/produit/1"]}, "https://shop.ma/")
        self.assertEqual(plan["base_url"], "https://shop.ma")
        for bad in ({"vus": 0}, {"vus": 501}, {"duration_s": 5}, {"duration_s": 3600}, {"paths": ["http://autre.ma"]}):
            with self.assertRaises(load.LoadError):
                load.clean(bad, "https://shop.ma")

    def test_consent_window_host_and_size(self):
        now = time.time()
        plan = load.clean({"vus": 50, "duration_s": 300}, "https://shop.ma")
        consent = {"details": {"base_url": "https://shop.ma", "max_vus": 100, "max_duration_min": 10,
                               "window_start": now - 60, "window_end": now + 3600}}
        self.assertEqual(load.within_consent(plan, consent, now), "")
        self.assertIn("Aucun accord", load.within_consent(plan, None, now))
        self.assertIn("période", load.within_consent(plan, consent, now + 7200))
        self.assertIn("utilisateurs", load.within_consent(dict(plan, vus=200), consent, now))
        self.assertIn("autre adresse", load.within_consent(dict(plan, base_url="https://autre.ma"), consent, now))

    def test_script_and_summary(self):
        plan = load.clean({"vus": 10, "duration_s": 60, "p95_ms": 800}, "https://shop.ma")
        js = load.script(plan)
        self.assertIn('"target": 10', js)
        self.assertIn("p(95)<800", js)
        summary = {"metrics": {"http_req_duration": {"avg": 120, "p(95)": 300, "max": 900},
                               "http_req_failed": {"value": 0.002}, "http_reqs": {"count": 1000, "rate": 16.6}}}
        self.assertEqual(load.summarize(summary, plan), {"requests": 1000, "rps": 16.6, "avg_ms": 120, "p95_ms": 300,
                                                         "max_ms": 900, "error_rate": 0.2, "ok": True})

    @unittest.skipIf(load.shutil.which("k6"), "k6 est installé")
    def test_missing_k6_is_reported(self):
        plan = load.clean({"vus": 1, "duration_s": 30}, "https://shop.ma")
        self.assertIn("k6", load.run(plan)["error"])


class WebLogicTest(unittest.TestCase):
    def setUp(self):
        self.server, self.shop, self.url = demo_shop.serve()
        self.tmp = tempfile.TemporaryDirectory()
        self.env = {"LOGIC_SYNC": "1", "LOGIC_ALLOW_PRIVATE": "1", "LOGIC_SCREENSHOTS": "0"}
        self.app = App(os.path.join(self.tmp.name, "app.db"), env=self.env, secure_cookies=False)
        db = self.app.db
        for email, role in (("owner@test.ma", "owner"), ("ops@test.ma", "operator")):
            db.run("INSERT INTO users (org_id, email, name, role, password, created) VALUES (NULL,?,?,?,?,?)",
                   (email, email, role, auth.hash_password(PASSWORD), time.time()))
        self.owner, self.ops = Client(self.app), Client(self.app, "10.0.0.5")
        self.owner.login("owner@test.ma")
        self.ops.login("ops@test.ma")
        self.org = self.owner.call("POST", "/api/admin/orgs", {"name": "Boutique A", "plan": "pro", "admin_email": "admin@a.ma",
                                                               "admin_password": PASSWORD})[1]
        self.owner.call("POST", "/api/admin/orgs", {"name": "Boutique B", "plan": "pro", "admin_email": "admin@b.ma",
                                                    "admin_password": PASSWORD})
        self.a, self.b = Client(self.app, "10.0.0.2"), Client(self.app, "10.0.0.3")
        self.a.login("admin@a.ma")
        self.b.login("admin@b.ma")
        self.a.call("POST", "/api/team", {"email": "membre@a.ma", "password": PASSWORD, "role": "member"})
        self.member = Client(self.app, "10.0.0.4")
        self.member.login("membre@a.ma")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def suite(self, environment="staging", tests=None):
        status, data, _ = self.a.call("POST", "/api/logic/suites", {"name": "Boutique staging", "profile": demo_shop.profile(self.url, environment),
                                                                     "tests": tests or policy.IDS})
        self.assertEqual(status, 201, data)
        status, data, _ = self.a.call("PUT", f"/api/logic/suites/{data['id']}", {"secrets": demo_shop.SECRETS})
        self.assertEqual(status, 200, data)
        return data

    def test_catalog_lists_tests_and_templates(self):
        data = self.member.call("GET", "/api/logic/catalog")[1]
        self.assertEqual([t["id"] for t in data["tests"]], policy.IDS)
        self.assertEqual({t["id"] for t in data["templates"]}, {"woocommerce", "shopify", "youcan", "custom"})

    def test_create_from_template_and_secrets_are_never_returned(self):
        status, data, _ = self.a.call("POST", "/api/logic/suites", {"name": "Woo", "template": "woocommerce", "base_url": "https://staging.boutique.ma"})
        self.assertEqual(status, 201, data)
        self.assertEqual(data["base_url"], "https://staging.boutique.ma")
        s = self.suite()
        self.assertEqual(s["secrets"], {"DEMO_ADMIN_KEY": True, "DEMO_PASSWORD": True})
        self.assertNotIn(demo_shop.ADMIN_KEY, json.dumps(self.a.call("GET", f"/api/logic/suites/{s['id']}")[1]))

    def test_write_tests_are_skipped_without_the_clients_agreement(self):
        s = self.suite()
        status, run, _ = self.a.call("POST", f"/api/logic/suites/{s['id']}/run", {})
        self.assertEqual(status, 201, run)
        detail = self.a.call("GET", f"/api/logic/runs/{run['id']}")[1]
        by = {r["id"]: r for r in detail["results"]}
        self.assertTrue(all(by[t]["status"] == "skipped" for t in policy.WRITE))
        self.assertIn("Accord écrit", by["concurrency"]["summary"])
        self.assertEqual(self.shop.orders, {})   # nothing written on the shop

    def test_agreement_comes_from_a_client_admin_and_unlocks_write_tests(self):
        s = self.suite()
        body = {"kind": "staging", "signer_name": "Amina, directrice", "accept": True}
        self.assertEqual(self.owner.call("POST", f"/api/logic/suites/{s['id']}/consents?org={self.org['id']}", body)[0], 403)
        self.assertEqual(self.member.call("POST", f"/api/logic/suites/{s['id']}/consents", body)[0], 403)
        self.assertEqual(self.a.call("POST", f"/api/logic/suites/{s['id']}/consents", dict(body, accept=False))[0], 400)
        status, data, _ = self.a.call("POST", f"/api/logic/suites/{s['id']}/consents", body)
        self.assertEqual(status, 201, data)
        self.assertIn(self.url, data["consent"]["text"])
        self.assertEqual(self.a.call("POST", f"/api/logic/suites/{s['id']}/run", {})[0], 409)   # confirmation needed
        status, run, _ = self.a.call("POST", f"/api/logic/suites/{s['id']}/run", {"confirm": True})
        self.assertEqual(run["status"], "passed", run)
        self.assertEqual(run["counts"]["passed"], 7)
        audit = [r["action"] for r in self.app.db.all("SELECT action FROM audit")]
        self.assertIn("logic.consent.staging", audit)
        # Moving the suite to another address revokes the agreement
        profile = demo_shop.profile(self.url.replace("127.0.0.1", "localhost"))
        data = self.a.call("PUT", f"/api/logic/suites/{s['id']}", {"profile": profile})[1]
        self.assertIsNone(data["consent"])

    def test_production_suites_refuse_the_staging_agreement(self):
        s = self.suite("production")
        status, data, _ = self.a.call("POST", f"/api/logic/suites/{s['id']}/consents", {"kind": "staging", "signer_name": "Amina", "accept": True})
        self.assertEqual(status, 400)

    def test_roles_and_isolation_between_clients(self):
        s = self.suite()
        self.assertEqual(self.member.call("GET", f"/api/logic/suites/{s['id']}")[0], 200)
        self.assertEqual(self.member.call("POST", f"/api/logic/suites/{s['id']}/run", {})[0], 403)
        self.assertEqual(self.member.call("POST", "/api/logic/suites", {"name": "x", "template": "custom"})[0], 403)
        self.assertEqual(self.b.call("GET", f"/api/logic/suites/{s['id']}")[0], 404)
        run = self.a.call("POST", f"/api/logic/suites/{s['id']}/run", {"tests": ["isolation"]})[1]
        self.assertEqual(self.b.call("GET", f"/api/logic/runs/{run['id']}")[0], 404)
        self.assertEqual(self.ops.call("GET", f"/api/logic/runs/{run['id']}?org={self.org['id']}")[0], 200)

    def test_release_webhook_runs_the_suite(self):
        s = self.suite()
        token = self.a.call("POST", f"/api/logic/suites/{s['id']}/ci-token")[1]["token"]
        hook = Client(self.app, "10.0.0.9")
        self.assertEqual(hook.call("POST", "/api/logic/hooks/release", {})[0], 401)
        hook.headers = {"HTTP_X_LOGIC_TOKEN": "lgt_faux"}
        self.assertEqual(hook.call("POST", "/api/logic/hooks/release", {})[0], 401)
        hook.headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
        status, data, _ = hook.call("POST", "/api/logic/hooks/release", {"version": "v2.3.0"})
        self.assertEqual(status, 201, data)
        run = self.a.call("GET", f"/api/logic/runs/{data['run_id']}")[1]
        self.assertEqual(run["trigger"], "release")
        self.assertEqual(run["label"], "Release v2.3.0")

    def test_continuous_and_weekly_planning_play_only_read_tests(self):
        s = self.suite("production")
        self.assertEqual(self.a.call("PUT", f"/api/logic/suites/{s['id']}/planning", {"continuous_minutes": 5})[0], 400)
        data = self.a.call("PUT", f"/api/logic/suites/{s['id']}/planning",
                           {"continuous_minutes": 15, "weekly_active": True, "weekly_day": 2, "weekly_hour": 4,
                            "peaks": [{"at": time.time() + 3600, "label": "Black Friday"}]})[1]
        self.assertEqual(data["planning"]["continuous_minutes"], 15)
        self.assertEqual(wlogic.run_due(self.app.db, self.env, sync=True), 1)   # the peak first, within 24 h
        self.assertEqual(self.app.db.one("SELECT trigger FROM logic_runs ORDER BY id DESC")["trigger"], "peak")
        self.assertEqual(wlogic.run_due(self.app.db, self.env, sync=True), 1)
        run = self.app.db.one("SELECT * FROM logic_runs ORDER BY id DESC")
        self.assertEqual(run["trigger"], "continuous")
        self.assertEqual({t for t, _, _ in json.loads(run["plan"])}, set(policy.READ))
        self.assertEqual(self.shop.orders, {})
        self.assertEqual(wlogic.run_due(self.app.db, self.env, sync=True), 0)   # nothing more is due

    def test_private_targets_are_refused_unless_allowed(self):
        self.assertIn("privée", wlogic.target_problem({"base_url": self.url, "actions": {}}, {}))
        self.assertIn("privée", wlogic.target_problem({"base_url": "http://169.254.169.254/", "actions": {}}, {}))
        self.assertEqual(wlogic.target_problem({"base_url": self.url, "actions": {}}, {"LOGIC_ALLOW_PRIVATE": "1"}), "")

    def test_load_test_needs_a_written_agreement_and_the_platform_team(self):
        s = self.suite()
        sid = s["id"]
        body = {"vus": 5, "duration_s": 30, "paths": ["/"]}
        self.assertEqual(self.a.call("POST", f"/api/logic/suites/{sid}/load", body)[0], 403)   # client admins do not launch
        status, data, _ = self.ops.call("POST", f"/api/logic/suites/{sid}/load?org={self.org['id']}", body)
        self.assertEqual(status, 403)
        self.assertIn("accord", data["error"])
        now = time.time()
        consent = {"kind": "load", "signer_name": "Amina, directrice", "accept": True, "max_vus": 10, "max_duration_min": 5,
                   "window_start": now - 60, "window_end": now + 7200}
        self.assertEqual(self.a.call("POST", f"/api/logic/suites/{sid}/consents", consent)[0], 201)
        self.assertEqual(self.ops.call("POST", f"/api/logic/suites/{sid}/load?org={self.org['id']}", dict(body, vus=50))[0], 403)
        status, data, _ = self.ops.call("POST", f"/api/logic/suites/{sid}/load?org={self.org['id']}", body)
        self.assertEqual(status, 201, data)
        if not load.shutil.which("k6"):
            self.assertIn("k6", data["result"]["error"])
        status, js, headers = self.ops.call("GET", f"/api/logic/suites/{sid}/load-script?org={self.org['id']}&vus=5&duration_s=60")
        self.assertEqual(status, 200)
        self.assertIn(b"k6/http", js)


if __name__ == "__main__":
    unittest.main()
