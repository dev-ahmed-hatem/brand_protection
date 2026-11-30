# -*- coding: utf-8 -*-
"""Which mutating endpoints the frontend actually posts to."""
import pathlib
import re

BACK = pathlib.Path("backend/apps")
FRONT = pathlib.Path("frontend/src/lib")

ROUTER_PREFIX = {
    "auth_router": "/auth", "me_router": "/me", "users_router": "/users",
    "tenants_router": "/tenants", "platform_router": "/platform",
    "cases_router": "/cases", "portal_router": "/portal",
    "assets_router": "/assets", "takedown_router": "/takedowns",
    "escalation_router": "/escalations", "notifications_router": "/notifications",
    "reports_router": "/reports", "scoring_router": "/scoring",
    "integrations_router": "/integrations", "agents_router": "/agents",
    "audit_router": "/audit", "detection_router": "/detection",
    "public_router": "/public",
}

PARAM = re.compile(r"\{[^}]*\}|\$\{.*?\}")


def norm(path):
    return PARAM.sub("{}", path.strip("/").rstrip("/"))


op = re.compile(r'@(\w+)\.(post|patch|put|delete)\("([^"]*)"')
endpoints = []
for api in sorted(BACK.glob("*/api.py")):
    for router, method, path in op.findall(api.read_text(encoding="utf-8")):
        prefix = ROUTER_PREFIX.get(router, "/" + router.replace("_router", ""))
        endpoints.append((api.parent.name, method.upper(), prefix + path))

# Each delimiter is matched to its own closing mark: a backtick template may
# contain quotes inside ${...}, so "next quote of any kind" cuts it short.
VERB = r"\b(?:post|patch|put|del|callAuth)\s*(?:<[^>]*>)?\s*\(\s*"
call = re.compile(VERB + r"(?:`([^`]+)`|\"([^\"]+)\"|'([^']+)')")

# Server-action modules are where writes live, but not every POST is a
# write: `POST /scoring/simulate` asks the engine to score a hypothetical and
# stores nothing, so its caller is a read in `data.ts`. Scanning only
# "use server" modules left it permanently red while being wired, which is
# exactly the kind of thing this script exists to stop somebody believing.
# The source column says which module, so the distinction stays visible.
called = set()
sources = {}
for f in sorted(FRONT.glob("*.ts")):
    text = f.read_text(encoding="utf-8")
    if f.name == "api.ts":
        continue
    for groups in call.findall(text):
        path = next((g for g in groups if g), "")
        if not path.startswith("/"):
            continue
        called.add(norm(path))
        sources.setdefault(norm(path), set()).add(f.name)

by_app = {}
for app, method, path in endpoints:
    by_app.setdefault(app, []).append((method, path, norm(path) in called))

flat = [x for v in by_app.values() for x in v]
done = sum(1 for _, _, w in flat if w)
print(f"{done} of {len(flat)} non-GET endpoints are called by the frontend\n")
for app in sorted(by_app):
    rows = sorted(by_app[app], key=lambda r: r[1])
    n = sum(1 for _, _, w in rows if w)
    print(f"## {app}  ({n}/{len(rows)})")
    for method, path, w in rows:
        src = ",".join(sorted(sources.get(norm(path), []))) if w else ""
        print(f"  [{'x' if w else ' '}] {method:6} {path:50} {src}")
    print()

stray = called - {norm(p) for _, _, p in endpoints}
if stray:
    print("called but unmatched:", sorted(stray))
