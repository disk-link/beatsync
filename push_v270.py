import base64
import json
import os
import subprocess
import urllib.request

REPO = "disk-link/beatsync"
ROOT = os.path.dirname(os.path.abspath(__file__))
TOKEN = subprocess.run(["C:\\Program Files\\GitHub CLI\\gh.exe", "auth", "token"],
                       capture_output=True, text=True, check=True).stdout.strip()


def api(method, path, data=None):
    url = "https://api.github.com" + path
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Authorization", "Bearer " + TOKEN)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "beatsync-release")
    if body:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def rel(p):
    return os.path.relpath(os.path.join(ROOT, p), ROOT).replace("\\", "/")


files = []
for d, _, names in os.walk(os.path.join(ROOT, "app")):
    if "__pycache__" in d or os.sep + "build" in d or os.sep + "dist" in d:
        continue
    for n in names:
        if n.endswith((".py", ".spec", ".txt")):
            files.append(rel(os.path.relpath(os.path.join(d, n), ROOT)))
for d, _, names in os.walk(os.path.join(ROOT, "core", "src")):
    for n in names:
        if n.endswith(".rs"):
            files.append(rel(os.path.relpath(os.path.join(d, n), ROOT)))
for n in ("README.md", "CHANGELOG.md", "VERSIONING.md", "LICENSE"):
    if os.path.exists(os.path.join(ROOT, n)):
        files.append(n)
for n in os.listdir(os.path.join(ROOT, "docs")):
    if n.endswith(".md"):
        files.append("docs/" + n)

files = sorted(set(files))
print("files", len(files))

head = api("GET", f"/repos/{REPO}/git/ref/heads/master")["object"]["sha"]
commit = api("GET", f"/repos/{REPO}/git/commits/{head}")
base_tree = commit["tree"]["sha"]
print("head", head[:8], "tree", base_tree[:8])

entries = []
for p in files:
    full = os.path.join(ROOT, p.replace("/", os.sep))
    raw = open(full, "rb").read()
    blob = api("POST", f"/repos/{REPO}/git/blobs",
               {"content": base64.b64encode(raw).decode(), "encoding": "base64"})
    entries.append({"path": p, "mode": "100644", "type": "blob", "sha": blob["sha"]})
    print("blob", p, len(raw))

tree = api("POST", f"/repos/{REPO}/git/trees", {"base_tree": base_tree, "tree": entries})
new_commit = api("POST", f"/repos/{REPO}/git/commits", {
    "message": "release: v2.7.0 — preview 1:1 / word karaoke / cover intro / export formats / undo / drag-drop / presets",
    "tree": tree["sha"], "parents": [head]})
print("commit", new_commit["sha"][:8])
api("PATCH", f"/repos/{REPO}/git/refs/heads/master", {"sha": new_commit["sha"], "force": False})
print("master updated")
try:
    api("POST", f"/repos/{REPO}/git/refs", {"ref": "refs/tags/v2.7.0", "sha": new_commit["sha"]})
    print("tag v2.7.0 created")
except Exception as e:
    print("tag exists?", e)
print("DONE", new_commit["sha"])
