"""Create a public upstream fork and add a new UI-only branch. Requires GitHub CLI."""
import argparse
import json
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UPSTREAM = "ffroliva/gflow-cli"
BRANCH = "handu-flow-ui"
FILES = (".gitignore", "README.md", "LICENSE", "requirements.txt", "handu.py", "flow_ui.py",
         "publish.py", "install.cmd", "tests/test_flow.py", "tests/test_offline.py",
         "tests/test_publish.py")


def api(path, data=None, missing_ok=False):
    args = ["gh", "api", "--hostname", "github.com", path]
    if data is not None:
        args += ["--method", "POST", "--input", "-"]
    result = subprocess.run(args, capture_output=True, input=json.dumps(data).encode()
                            if data is not None else None)
    if result.returncode:
        if missing_ok and b"HTTP 404" in result.stderr:
            return None
        raise SystemExit(result.stderr.decode(errors="replace"))
    return json.loads(result.stdout)


def publish(account, execute=False):
    if not re.fullmatch(r"[a-zA-Z0-9-]{1,39}", account):
        raise SystemExit("Invalid account")
    entries = []
    for name in FILES:
        path = ROOT / name
        if not path.resolve().is_relative_to(ROOT) or path.is_symlink():
            raise SystemExit("Unexpected file path")
        entries.append(dict(path=name, mode="100644", type="blob", content=path.read_text("utf-8")))
    repo = account + "/gflow-cli"
    base = "repos/" + repo
    target = "https://github.com/" + repo + "/tree/" + BRANCH
    print("Public fork:", target)
    print("Files:", ", ".join(FILES))
    if not execute:
        print("Preview only. Add --publish to create the fork and branch.")
        return
    if api("user")["login"].lower() != account.lower():
        raise SystemExit("Wrong GitHub account. Check gh auth status.")
    info = api(base, missing_ok=True)
    if info is None:
        api("repos/" + UPSTREAM + "/forks", {"default_branch_only": True})
        for _ in range(30):
            time.sleep(2)
            info = api(base, missing_ok=True)
            if info is not None and info.get("size"):
                break
    if not info or info.get("parent", {}).get("full_name") != UPSTREAM or not info.get("fork"):
        raise SystemExit("Fork unavailable or different repository. No branch written.")
    if info["full_name"].lower() != repo.lower() or not info["permissions"]["push"]:
        raise SystemExit("Cannot push to expected fork.")
    if api(base + "/git/ref/heads/" + BRANCH, missing_ok=True):
        raise SystemExit("Branch already exists. No changes made.")
    parent = api(base + "/git/ref/heads/develop")["object"]["sha"]
    # New snapshot only. Upstream history stays on the fork, without upstream entry points here.
    tree = api(base + "/git/trees", {"tree": entries})["sha"]
    commit = api(base + "/git/commits", {"message": "Add visible Flow UI MCP with manual verification",
                 "tree": tree, "parents": [parent]})["sha"]
    ref = "refs/heads/" + BRANCH
    api(base + "/git/refs", {"ref": ref, "sha": commit})
    if api(base + "/git/ref/heads/" + BRANCH)["object"]["sha"] != commit:
        raise SystemExit("Verify published branch in GitHub.")
    print("Verified", target, commit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--account", required=True)
    parser.add_argument("--publish", action="store_true")
    opts = parser.parse_args()
    publish(opts.account, opts.publish)
