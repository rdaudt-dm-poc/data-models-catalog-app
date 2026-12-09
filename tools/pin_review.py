"""Say what moving app.pin changes, for the data architect who approves the move.

Usage: python -m tools.pin_review OLD_PIN_FILE NEW_PIN_FILE [--out FILE]

OLD_PIN_FILE is app.pin on the base branch (may be empty), NEW_PIN_FILE the one in
the pull request. Both are data: nothing in them is executed. The app commits are
compared through the GitHub API (GH_TOKEN) and the result is a comment.
"""

import argparse
import json
import subprocess
import sys

from tools.paths import parse_pin

MARKER = "<!-- pin-review -->"
PAGE = 300  # the compare API lists at most this many files

# (prefix or name, what it is) in the order a data architect should care.
_FLAGGED = [
    ("config/people.yaml", "who is a data architect and who is on a project team"),
    ("standards/exceptions.yaml", "approved exceptions to the rules"),
    ("standards/", "the modeling rules"),
    ("schema/", "the shape of a model's model.yaml (platform, prefix and subject areas)"),
    ("platforms/", "the platforms and what a model file may contain on each"),
    ("tools/", "the code that runs the checks and the AI review"),
    ("requirements", "the software the checks install"),
]
_OTHER = [
    ("lineage/", "dependency data used for impact reports"),
    ("authoring/", "guidance for the modeling assistant"),
    ("tests/", "tests"),
    ("docs/", "documentation"),
]


def classify(name: str) -> tuple[str, bool]:
    """What a changed file is, and whether it changes what is enforced or who decides."""
    for prefix, meaning in _FLAGGED:
        if name == prefix or name.startswith(prefix):
            return meaning, True
    for prefix, meaning in _OTHER:
        if name.startswith(prefix):
            return meaning, False
    return "other", False


def _short(pin: dict) -> str:
    label = f" ({pin['tag']})" if pin.get("tag") else ""
    return f"`{pin['sha'][:12]}`{label}"


_LEAVING = {"added": "removed", "removed": "restored"}  # seen from the side being left


def render(old: dict | None, new: dict, result: dict, leaving: dict | None = None) -> str:
    """leaving: the comparison from the new commit to the old one, when the move goes backwards,
    because GitHub lists no files for a comparison whose head is behind its base."""
    arriving = result.get("files", [])
    leaves = (leaving or {}).get("files", [])
    entries = [(f, f["status"]) for f in arriving] + \
              [(f, _LEAVING.get(f["status"], "reverted")) for f in leaves]
    classified = sorted(((classify(f["filename"]), f, status) for f, status in entries),
                        key=lambda item: (not item[0][1], item[1]["filename"]))
    flagged = [(meaning, f, status) for (meaning, hot), f, status in classified if hot]
    rest = [(meaning, f, status) for (meaning, hot), f, status in classified if not hot]

    lines = [MARKER, "## App version change", "",
             f"This moves the app from {_short(old)} to {_short(new)} in `{new['repo']}`. "
             f"[Compare the two]({result.get('html_url', '')}).", ""]
    if result.get("behind_by"):
        lines += [f"**The new commit is not a descendant of the old one** (it is {result['behind_by']} "
                  "commit(s) behind: this moves backwards or sideways). "
                  "Files listed as removed, restored or reverted are changes the old version has and the new one lacks.", ""]
    if flagged:
        lines += ["### Needs a close look", "",
                  "These files change what is enforced or who decides:", ""]
        lines += [f"- `{f['filename']}` ({status}): {meaning}" for meaning, f, status in flagged]
        lines.append("")
    elif leaving is None and result.get("behind_by"):
        lines += ["GitHub could not list the files for this move. Compare the versions by hand.", ""]
    else:
        lines += ["No file that changes the rules, the checks or who decides is touched.", ""]
    if rest:
        lines += [f"### Other files ({len(rest)})", ""]
        lines += [f"- `{f['filename']}` ({status}): {meaning}" for meaning, f, status in rest[:40]]
        if len(rest) > 40:
            lines.append(f"- … and {len(rest) - 40} more")
        lines.append("")
    if len(arriving) >= PAGE or len(leaves) >= PAGE:
        lines += [f"The file list may be incomplete: GitHub lists at most {PAGE} files.", ""]
    commits = result.get("commits", [])
    if commits:
        lines += [f"### Commits ({result.get('total_commits', len(commits))})", ""]
        lines += [f"- `{c['sha'][:7]}` {c['commit']['message'].splitlines()[0]}" for c in commits[:30]]
        lines.append("")
    lines.append("This is information for the review: a data architect decides whether to approve the move.")
    return "\n".join(lines) + "\n"


def review(old_text: str, new_text: str, fetch) -> str:
    """The comment for a pull request that changes app.pin. fetch(repo, old, new) returns the comparison."""
    try:
        new = parse_pin(new_text, "app.pin in this pull request")
    except ValueError as error:
        return (f"{MARKER}\n## App version change\n\nThe new app.pin is not valid: {error}. "
                "The checks cannot run until it names a repository and a full commit id.\n")
    old = parse_pin(old_text, "app.pin on the base branch") if old_text.strip() else None
    if old is None:
        return (f"{MARKER}\n## App version change\n\nThis adds app.pin for the first time, "
                f"naming {_short(new)} in `{new['repo']}`. "
                "The app at that commit decides what is checked and who decides.\n")
    if old["repo"] != new["repo"]:
        return (f"{MARKER}\n## App version change\n\n**This changes the app to a different repository:** "
                f"`{old['repo']}` to `{new['repo']}`. The two cannot be compared. "
                f"Review the new repository, at {_short(new)}, as if it were new code.\n")
    if old["sha"] == new["sha"]:
        return (f"{MARKER}\n## App version change\n\nThe same app commit {_short(new)} is kept. "
                "Only the label changed.\n")
    try:
        result = fetch(new["repo"], old["sha"], new["sha"])
    except Exception as error:  # a missing comparison must not hide the move
        return (f"{MARKER}\n## App version change\n\nThis moves the app from {_short(old)} to {_short(new)} "
                f"in `{new['repo']}`, but GitHub could not compare the two: {error}. "
                "Compare them by hand before approving.\n")
    leaving = None
    if result.get("behind_by"):
        try:
            leaving = fetch(new["repo"], new["sha"], old["sha"])
        except Exception:  # render says the files could not be listed
            leaving = None
    return render(old, new, result, leaving)


def gh_compare(repo: str, old: str, new: str) -> dict:
    done = subprocess.run(["gh", "api", f"repos/{repo}/compare/{old}...{new}"],
                          capture_output=True, encoding="utf-8")
    if done.returncode:
        raise RuntimeError(done.stderr.strip())
    return json.loads(done.stdout)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("old")
    parser.add_argument("new")
    parser.add_argument("--out")
    args = parser.parse_args()
    read = lambda path: open(path, encoding="utf-8").read()
    text = review(read(args.old), read(args.new), gh_compare)
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
    else:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
