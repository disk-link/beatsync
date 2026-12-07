import base64
import json
import os
import subprocess
import urllib.request

REPO = "disk-link/beatsync"
ROOT = os.path.dirname(os.path.abspath(__file__))
TOKEN = subprocess.run(["C:\\Program Files\\GitHub CLI\\gh.exe", "auth", "token"],
                       capture_output=True, text=True, check=True).stdout.strip()
CHANGED = [
    "app/gui.py", "app/presets.py", "app/project_builder.py", "app/i18n.py",
    "core/src/main.rs", "CHANGELOG.md",
    "app/tests/test_lyrics_io.py", "app/tests/test_project_io.py",
    "app/tests/test_presets.py", "app/tests/test_analysis_cache.py",
]


def api(method, path, data=None):
    req = urllib.request.Request("https://api.github.com" + path,
                                 data=json.dumps(data).encode() if data else None,
                                 method=method)
    req.add_header("Authorization", "Bearer " + TOKEN)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "beatsync-release")
    if data:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


head = api("GET", f"/repos/{REPO}/git/ref/heads/master")["object"]["sha"]
base_tree = api("GET", f"/repos/{REPO}/git/commits/{head}")["tree"]["sha"]
entries = []
for p in CHANGED:
    raw = open(os.path.join(ROOT, p.replace("/", os.sep)), "rb").read()
    blob = api("POST", f"/repos/{REPO}/git/blobs",
               {"content": base64.b64encode(raw).decode(), "encoding": "base64"})
    entries.append({"path": p, "mode": "100644", "type": "blob", "sha": blob["sha"]})
    print("blob", p, len(raw))
tree = api("POST", f"/repos/{REPO}/git/trees", {"base_tree": base_tree, "tree": entries})
commit = api("POST", f"/repos/{REPO}/git/commits", {
    "message": "release: v2.8.0 — layout guard, preset library, portable build, tests",
    "tree": tree["sha"], "parents": [head]})
api("PATCH", f"/repos/{REPO}/git/refs/heads/master", {"sha": commit["sha"]})
try:
    api("POST", f"/repos/{REPO}/git/refs", {"ref": "refs/tags/v2.8.0", "sha": commit["sha"]})
except Exception as e:
    print("tag", e)
print("DONE", commit["sha"])
