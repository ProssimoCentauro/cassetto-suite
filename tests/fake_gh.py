"""A tiny GitHub CLI for the contribution tests: answers the few `gh` commands Cassetto's contribution workspace uses,
with local bare repositories standing in for GitHub (FAKE_GH_DIR/remotes/<owner>/<name>.git).

FAKE_GH_DIR/signed_in   there: `gh auth status` says signed in (`gh auth login --web` makes it, after a code)
FAKE_GH_DIR/prs.json    the pull requests opened (`gh pr create`), with their arguments
FAKE_GH_DIR/calls.log   every command, one per line
"""
import json
import os
import shutil
import sys
from pathlib import Path

D = Path(os.environ["FAKE_GH_DIR"])
LOGIN, UID = "alice", 4242
UPSTREAM = os.environ.get("FAKE_GH_UPSTREAM", "cristianorocchi/cassetto-suite")


def bare(full: str) -> Path:
    owner, name = full.split("/")
    return D / "remotes" / owner / f"{name}.git"


def opt(args, name, default=""):
    return args[args.index(name) + 1] if name in args else default


def main(args):
    with open(D / "calls.log", "a", encoding="utf-8") as f:
        f.write(json.dumps(args) + "\n")
    signed = (D / "signed_in").exists()
    if args[:2] == ["auth", "status"]:
        print("Logged in" if signed else "You are not logged into any GitHub hosts.", file=sys.stderr)
        return 0 if signed else 1
    if args[:2] == ["auth", "login"]:
        print("! First copy your one-time code: ABCD-1234")
        print("Open this URL to continue in your web browser: https://github.com/login/device")
        sys.stdout.flush()
        (D / "signed_in").write_text("yes", encoding="utf-8")
        return 0
    if args[:2] == ["auth", "setup-git"]:
        return 0
    if not signed:
        print("To get started with GitHub CLI, please run:  gh auth login", file=sys.stderr)
        return 4
    if args[:2] == ["config", "get"]:
        print("https")
        return 0
    if args[:2] == ["api", "user"]:
        print(json.dumps({"login": LOGIN, "id": UID, "name": "Alice Example"}))
        return 0
    if args[0] == "api" and args[1].startswith("repos/"):
        full = args[1][len("repos/"):]
        if not bare(full).exists():
            print(json.dumps({"message": "Not Found"}))
            return 1
        out = {"full_name": full, "default_branch": "main"}
        if full != UPSTREAM:
            out["parent"] = {"full_name": UPSTREAM}
        print(json.dumps(out))
        return 0
    if args[:2] == ["repo", "fork"] and any(a == "--remote" or a.startswith("--remote=") for a in args):
        # as the real gh: the error, then the usage
        print("\n".join(["the `--remote` flag is unsupported when a repository argument is provided", "",
                         "Create a fork of a repository.", "", "USAGE", "  gh repo fork [<repository>] [flags]", "",
                         "FLAGS", "  --clone   Clone the fork", "  --remote  Add a git remote for the fork"]),
              file=sys.stderr)
        return 1
    if args[:2] == ["repo", "fork"]:
        src, dst = bare(args[2]), bare(f"{LOGIN}/{args[2].split('/')[1]}")
        if not dst.exists():
            shutil.copytree(src, dst)
            print(f"Created fork {LOGIN}/{args[2].split('/')[1]}", file=sys.stderr)
        else:
            print(f"{LOGIN}/{args[2].split('/')[1]} already exists", file=sys.stderr)
        return 0
    prs_file = D / "prs.json"
    prs = json.loads(prs_file.read_text(encoding="utf-8")) if prs_file.exists() else []
    if args[:2] == ["pr", "list"]:
        head = opt(args, "--head")
        print(json.dumps([{"url": p["url"], "headRepositoryOwner": {"login": LOGIN}} for p in prs
                          if p["head"].split(":", 1)[-1] == head]))
        return 0
    if args[:2] == ["pr", "create"]:
        body = Path(opt(args, "--body-file")).read_text(encoding="utf-8")
        url = f"https://github.com/{opt(args, '--repo')}/pull/{len(prs) + 1}"
        prs.append({"url": url, "repo": opt(args, "--repo"), "base": opt(args, "--base"), "head": opt(args, "--head"),
                    "title": opt(args, "--title"), "body": body, "draft": "--draft" in args})
        prs_file.write_text(json.dumps(prs), encoding="utf-8")
        print(url)
        return 0
    print(f"fake gh doesn't know {args}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
