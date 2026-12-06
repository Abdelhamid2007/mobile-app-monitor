"""Business logic tests from the command line.

    python3 -m logictests template woocommerce > profil.json       # a profile to fill in
    python3 -m logictests run --profile profil.json                  # the tests the policy allows
    python3 -m logictests run --profile profil.json --tests authorization,isolation --trigger continuous
    python3 -m logictests demo-shop --port 8090 --bugs idor,oversell # a shop to try them on

Secrets (${NAME} in the profile) are read from the environment. On staging, the write tests
(concurrency, idempotency, outage, integrity) need --consent: the client's agreement.
"""
import argparse
import json
import os
import sys
import time

from . import demo_shop, engine, policy, templates


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m logictests")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("template")
    t.add_argument("name", choices=sorted(templates.TEMPLATES) + ["demo"])
    r = sub.add_parser("run")
    r.add_argument("--profile", required=True)
    r.add_argument("--tests", default=",".join(policy.IDS))
    r.add_argument("--trigger", default="manual", choices=sorted(policy.TRIGGERS))
    r.add_argument("--consent", action="store_true", help="le client a donné son accord écrit (staging)")
    r.add_argument("--json", action="store_true")
    d = sub.add_parser("demo-shop")
    d.add_argument("--port", type=int, default=8090)
    d.add_argument("--bugs", default="")
    args = ap.parse_args(argv)

    if args.cmd == "template":
        profile = demo_shop.profile("http://127.0.0.1:8090") if args.name == "demo" else templates.template(args.name)
        print(json.dumps(profile, indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "demo-shop":
        bugs = [b for b in args.bugs.split(",") if b]
        server, _, url = demo_shop.serve(bugs, port=args.port)
        print(f"Boutique de démonstration sur {url} (bogues : {', '.join(bugs) or 'aucun'}). "
              f"Secrets : DEMO_ADMIN_KEY={demo_shop.ADMIN_KEY} DEMO_PASSWORD={demo_shop.PASSWORD}")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            server.shutdown()
        return 0
    with open(args.profile, encoding="utf-8") as f:
        profile = templates.validate(json.load(f))
    selected = [x for x in args.tests.split(",") if x in policy.IDS]
    plan = policy.plan(profile["environment"], selected, args.trigger, args.consent)
    results = engine.run_suite(profile, plan, dict(os.environ),
                               on_result=None if args.json else lambda x: print(f"{x['label']:<24} {x['status']:<8} {x['summary']}"))
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    return 1 if engine.verdict(results) in ("failed", "error") else 0


if __name__ == "__main__":
    sys.exit(main())
