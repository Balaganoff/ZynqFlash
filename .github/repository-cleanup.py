"""One-off cleanup of the owner's explicit, frozen repository snapshot."""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = os.environ["GITHUB_REPOSITORY"]
assert REPO == "Balaganoff/ZynqFlash"
TOKEN = os.environ["GH_TOKEN"]
HEAD = os.environ["GITHUB_SHA"]
PLAN = json.loads(Path(".github/cleanup-plan.json").read_text())
assert PLAN["repository"] == REPO
ROOT = "https://api.github.com/repos/" + REPO + "/"
counts = {"branches": 0, "releases": 0, "runs": 0, "artifacts_direct": 0}

def api(method, path, payload=None, missing_ok=False):
    data = None if payload is None else json.dumps(payload).encode()
    for attempt in range(4):
        req = urllib.request.Request(
            ROOT + path, data=data, method=method,
            headers={"Authorization": "Bearer " + TOKEN,
                     "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28",
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as reply:
                raw = reply.read()
                result = json.loads(raw) if raw else None
            if method == "DELETE":
                time.sleep(1)
            return result
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and missing_ok:
                return None
            retry = exc.headers.get("Retry-After")
            if attempt < 3 and (exc.code in (429, 502, 503, 504) or retry):
                time.sleep(min(30, max(2, int(retry or 5))))
                continue
            raise RuntimeError(f"{method} {path}: HTTP {exc.code}") from None

def all_items(path, key):
    out = []
    page = 1
    while True:
        response = api("GET", f"{path}?per_page=100&page={page}")
        values = response[key]
        out.extend(values)
        if len(values) < 100:
            return out
        page += 1

def check_release():
    release = api("GET", "releases/" + str(PLAN["keep_release"]["id"]))
    assert release["tag_name"] == PLAN["keep_release"]["tag"]
    actual = sorted(
        ({key: a[key] for key in ("id", "name", "size")} for a in release["assets"]),
        key=lambda a: a["id"])
    expected = sorted(PLAN["keep_release"]["assets"], key=lambda a: a["id"])
    assert actual == expected, "The retained release assets changed"

# Validate retained download, current main and every old branch before deletion.
check_release()
main = api("GET", "git/ref/heads/main")
assert main["object"]["sha"] == HEAD, "main moved after this job was scheduled"
active = api("GET", "git/ref/heads/stage16-audio-a2")["object"]["sha"]
for branch in PLAN["branches"]:
    ref = api("GET", "git/ref/heads/" + branch["name"], missing_ok=True)
    if ref is None:
        continue
    assert ref["object"]["sha"] == branch["sha"], "Old branch moved: " + branch["name"]
    comparison = api("GET", "compare/" + branch["sha"] + "..." + HEAD)
    assert comparison["behind_by"] == 0, "Branch history is not retained: " + branch["name"]
for release in PLAN["releases"]:
    current = api("GET", "releases/" + str(release["id"]), missing_ok=True)
    if current is not None:
        assert current["tag_name"] == release["tag"]
        api("GET", "git/ref/tags/" + release["tag"])

for branch in PLAN["branches"]:
    ref = api("GET", "git/ref/heads/" + branch["name"], missing_ok=True)
    if ref is None:
        continue
    assert ref["object"]["sha"] == branch["sha"], "Branch changed during cleanup"
    api("DELETE", "git/refs/heads/" + branch["name"])
    counts["branches"] += 1
    print("Removed branch", branch["name"], flush=True)

for release in PLAN["releases"]:
    current = api("GET", "releases/" + str(release["id"]), missing_ok=True)
    if current is None:
        continue
    assert current["tag_name"] == release["tag"]
    api("DELETE", "releases/" + str(release["id"]))
    counts["releases"] += 1
    print("Removed obsolete release", release["tag"], flush=True)

for run in PLAN["runs"]:
    current = api("GET", "actions/runs/" + str(run["id"]), missing_ok=True)
    if current is None:
        continue
    assert current["head_sha"] == run["sha"], "Unexpected run commit"
    assert current["status"] == "completed", "Refusing to delete an active run"
    api("DELETE", "actions/runs/" + str(run["id"]))
    counts["runs"] += 1
    if counts["runs"] % 10 == 0:
        print("Removed old workflow runs", counts["runs"], flush=True)

# Run deletion normally removes artifacts; remove any remaining snapshot artifacts.
remaining = {a["id"]: a for a in all_items("actions/artifacts", "artifacts")}
for item in PLAN["artifacts"]:
    artifact = remaining.get(item["id"])
    if artifact is None:
        continue
    assert artifact["name"] == item["name"]
    assert artifact["size_in_bytes"] == item["size"]
    owner = artifact.get("workflow_run")
    if owner is None:
        assert api("GET", "actions/runs/" + str(item["run"]), missing_ok=True) is None
    else:
        assert owner["id"] == item["run"]
    api("DELETE", "actions/artifacts/" + str(item["id"]), missing_ok=True)
    counts["artifacts_direct"] += 1

check_release()
assert api("GET", "git/ref/heads/stage16-audio-a2")["object"]["sha"] == active
left = {a["id"] for a in all_items("actions/artifacts", "artifacts")}
counts["snapshot_artifacts_removed"] = sum(a["id"] not in left for a in PLAN["artifacts"])
counts["snapshot_artifact_bytes_removed"] = sum(a["size"] for a in PLAN["artifacts"] if a["id"] not in left)
print(json.dumps(counts, indent=2), flush=True)
Path(os.environ["GITHUB_STEP_SUMMARY"]).write_text(
    "# Repository cleanup completed\n\n```json\n" +
    json.dumps(counts, indent=2) + "\n```\n")
