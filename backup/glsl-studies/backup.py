#!/usr/bin/env python3
"""Back up the pinned public upstream without changing its files or hi/main."""
from __future__ import annotations

import base64
import concurrent.futures
from email.utils import parsedate_to_datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile


HERE = Path(__file__).resolve().parent
SPEC = json.loads((HERE / "snapshot.json").read_text(encoding="utf-8"))
SOURCE = SPEC["source"]
TARGET = SPEC["target"]
TOKEN = os.environ["GH_TOKEN"]
assert SOURCE == "gokayfem/glsl-studies"
assert TARGET == os.environ.get("GITHUB_REPOSITORY") == "jianbaorui07-dot/hi"
WORK = Path(tempfile.mkdtemp(prefix="glsl-studies-backup-"))
MIRROR = WORK / "upstream.git"
OUT = WORK / "deliverables"
OUT.mkdir()
TAG = SPEC["release_tag"] + "-" + os.environ["GITHUB_RUN_ID"] + "-" + os.environ["GITHUB_RUN_ATTEMPT"]


def run(args, *, cwd=None, env=None, check=True):
    result = subprocess.run(args, cwd=cwd, env=env, text=True, capture_output=True)
    if check and result.returncode:
        detail = (result.stdout + result.stderr).replace(TOKEN, "[redacted]")
        raise RuntimeError(f"{args[0]} failed ({result.returncode}): {detail[-5000:]}")
    return result


def git(*args, check=True, env=None):
    return run(["git", "--git-dir", str(MIRROR), *args], check=check, env=env)


def api(path, *, method="GET", data=None):
    payload = None if data is None else json.dumps(data).encode()
    request = urllib.request.Request(
        "https://api.github.com/" + path,
        data=payload,
        method=method,
        headers={
            "Authorization": "Bearer " + TOKEN,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "hi-glsl-studies-backup",
        },
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def digest_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return "sha256:" + digest.hexdigest()


def refs(repo=MIRROR):
    output = run(["git", "--git-dir", str(repo), "for-each-ref", "--format=%(refname) %(objectname)"]).stdout
    return dict(line.split(" ", 1) for line in output.splitlines())


print("Fetching all upstream Git objects and refs", flush=True)
main_before = api(f"repos/{TARGET}/git/ref/heads/main")["object"]["sha"]
run(["git", "clone", "--mirror", f"https://github.com/{SOURCE}.git", str(MIRROR)])
# Freeze the independently recorded snapshot even if the public upstream advances.
for ref, sha in SPEC["refs"].items():
    assert ref.startswith(("refs/heads/", "refs/tags/", "refs/pull/"))
    if git("cat-file", "-e", sha, check=False).returncode:
        git("fetch", "origin", sha)
    git("update-ref", ref, sha)
for ref in set(refs()) - set(SPEC["refs"]):
    git("update-ref", "-d", ref)
assert refs() == SPEC["refs"]
assert git("rev-parse", "main").stdout.strip() == SPEC["source_commit"]
assert git("rev-parse", "main^{tree}").stdout.strip() == SPEC["source_tree"]
git("fsck", "--full", "--strict")

tree_bytes = subprocess.check_output(["git", "--git-dir", str(MIRROR), "ls-tree", "-rlz", "main"])
actual_files = []
for item in tree_bytes.split(b"\0"):
    if item:
        metadata, path = item.split(b"\t", 1)
        mode, kind, sha, size = metadata.decode().split()
        actual_files.append({"path": path.decode(), "mode": mode, "type": kind, "sha": sha, "size": int(size)})
assert actual_files == SPEC["files"], "Upstream working tree differs from the captured snapshot"

bundle = OUT / "glsl-studies-complete.bundle"
git("bundle", "create", str(bundle), "--all")
git("bundle", "verify", str(bundle))
restored = WORK / "restore-check.git"
run(["git", "clone", "--mirror", str(bundle), str(restored)])
assert refs(restored) == SPEC["refs"], "Bundle did not preserve every ref"
run(["git", "--git-dir", str(restored), "fsck", "--full", "--strict"])
source_zip = OUT / "glsl-studies-source-fbd8580.zip"
git("archive", "--format=zip", "--output=" + str(source_zip), SPEC["source_commit"])
with zipfile.ZipFile(source_zip) as archive:
    assert archive.testzip() is None
    members = {item.filename: item for item in archive.infolist() if not item.is_dir()}
    assert set(members) == {item["path"] for item in SPEC["files"]}
    for item in SPEC["files"]:
        data = archive.read(item["path"])
        blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        assert blob == item["sha"] and len(data) == item["size"]
print(f"Verified {len(actual_files)} files, {len(SPEC['refs'])} refs, and a full bundle restore", flush=True)

# Try the normal authenticated Git transport. A permission rejection is preserved
# in the report; the exact bundle remains the complete-history deliverable.
mapped_refs = {}
for ref, sha in SPEC["refs"].items():
    if ref.startswith("refs/heads/"):
        destination = "refs/heads/backup/glsl-studies/" + ref.removeprefix("refs/heads/")
    elif ref.startswith("refs/tags/"):
        destination = "refs/tags/backup/glsl-studies/releases/" + ref.removeprefix("refs/tags/")
    else:
        destination = "refs/tags/backup/glsl-studies/pull/" + ref.removeprefix("refs/pull/")
    mapped_refs[destination] = sha
auth = base64.b64encode(("x-access-token:" + TOKEN).encode()).decode()
write_env = dict(os.environ)
write_env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader", "GIT_CONFIG_VALUE_0": "AUTHORIZATION: basic " + auth})
push = git("push", "--atomic", f"https://github.com/{TARGET}.git", *[sha + ":" + ref for ref, sha in mapped_refs.items()], env=write_env, check=False)
push_text = (push.stdout + push.stderr).replace(TOKEN, "[redacted]").replace(auth, "[redacted]")
mirror_result = {"success": push.returncode == 0, "exit_code": push.returncode, "detail": push_text[-12000:], "refs": mapped_refs}
if push.returncode == 0:
    remote_refs = dict((ref, sha) for sha, ref in (line.split("\t", 1) for line in run(["git", "ls-remote", f"https://github.com/{TARGET}.git"], env=write_env).stdout.splitlines()))
    assert all(remote_refs.get(ref) == sha for ref, sha in mapped_refs.items())
    print("Original commits successfully mirrored to 71 namespaced refs", flush=True)
else:
    print("Native Git mirror was rejected; preserving complete Git history in the verified bundle", flush=True)
    print(push_text[-3000:], flush=True)

# Public asset downloads do not consume the repository token's API allowance.
limit_lock = threading.Lock()
next_request = 0.0


def pace():
    global next_request
    while True:
        with limit_lock:
            now = time.monotonic()
            if now >= next_request:
                next_request = now + 0.25
                return
            delay = next_request - now
        time.sleep(min(delay, 5))


def cooldown(delay):
    global next_request
    with limit_lock:
        next_request = max(next_request, time.monotonic() + delay)


def download_asset(task):
    release, item = task
    name = item["name"]
    assert Path(name).name == name and name not in (".", "..")
    tag = release["tag_name"]
    assert Path(tag).name == tag
    expected = item["digest"]
    assert expected.startswith("sha256:")
    path = WORK / "release-assets" / tag / name
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    for attempt in range(6):
        try:
            pace()
            request = urllib.request.Request(item["browser_download_url"], headers={"User-Agent": "hi-glsl-studies-backup"})
            with urllib.request.urlopen(request, timeout=180) as response, part.open("wb") as handle:
                shutil.copyfileobj(response, handle, 1024 * 1024)
            assert part.stat().st_size == item["size"], "Asset byte count differs"
            assert digest_file(part) == expected, "Asset SHA-256 differs"
            part.replace(path)
            return {"path": tag + "/" + name, "size": item["size"], "sha256": expected}
        except (OSError, urllib.error.URLError, AssertionError) as error:
            if attempt == 5:
                raise
            retry_after = (getattr(error, "headers", None) or {}).get("Retry-After", "")
            delay = min(60, 5 * (2 ** attempt))
            if retry_after.isdigit():
                delay = max(0.25, float(retry_after))
            elif retry_after:
                try:
                    delay = max(0.25, parsedate_to_datetime(retry_after).timestamp() - time.time())
                except (ValueError, TypeError, OverflowError):
                    pass
            if getattr(error, "code", None) in (429, 503):
                cooldown(delay)
            else:
                time.sleep(delay)
    raise RuntimeError("Unreachable download state")


tasks = [(release, item) for release in SPEC["releases"] for item in release["assets"]]
verified_assets = []
print(f"Downloading and verifying {len(tasks)} release assets", flush=True)
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
    futures = [pool.submit(download_asset, task) for task in tasks]
    for future in concurrent.futures.as_completed(futures):
        verified_assets.append(future.result())
        if len(verified_assets) % 50 == 0 or len(verified_assets) == len(tasks):
            print(f"Verified release assets: {len(verified_assets)}/{len(tasks)}", flush=True)
assert len(verified_assets) == 1653
assert sum(item["size"] for item in verified_assets) == 1419351026
for release in SPEC["releases"]:
    tag = release["tag_name"]
    archive_path = OUT / ("glsl-studies-" + tag + ".zip")
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        archive.writestr("release.json", json.dumps(release, ensure_ascii=False, indent=2) + "\n")
        for item in release["assets"]:
            relative = tag + "/" + item["name"]
            archive.write(WORK / "release-assets" / relative, relative)
    with zipfile.ZipFile(archive_path) as archive:
        assert archive.testzip() is None
    print("Archived " + tag, flush=True)

main_after = api(f"repos/{TARGET}/git/ref/heads/main")["object"]["sha"]
report = {
    "source": SOURCE,
    "target": TARGET,
    "backup_release_tag": TAG,
    "source_commit": SPEC["source_commit"],
    "source_tree": SPEC["source_tree"],
    "tracked_file_count": len(actual_files),
    "tracked_file_bytes": sum(item["size"] for item in actual_files),
    "refs_count": len(SPEC["refs"]),
    "commit_count": int(git("rev-list", "--all", "--count").stdout),
    "git_fsck_passed": True,
    "bundle_restore_verified": True,
    "source_zip_all_blobs_verified": True,
    "release_asset_count": len(verified_assets),
    "release_asset_bytes": sum(item["size"] for item in verified_assets),
    "release_assets": sorted(verified_assets, key=lambda item: item["path"]),
    "native_git_mirror": mirror_result,
    "hi_main_before": main_before,
    "hi_main_after": main_after,
    "workflow_run": f"https://github.com/{TARGET}/actions/runs/{os.environ['GITHUB_RUN_ID']}",
}
(OUT / "BACKUP-VERIFICATION.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
shutil.copyfile(HERE / "snapshot.json", OUT / "UPSTREAM-SNAPSHOT.json")
notes = f"""# GLSL Studies — exact upstream backup

Source: https://github.com/{SOURCE}/commit/{SPEC['source_commit']}

- All **1,931 source files** are unchanged; the source ZIP was checked against every original Git blob.
- The complete Git bundle preserves **71 refs** (34 branches, 3 tags, 34 pull-request refs) and **231 commits**. A fresh mirror restore and `git fsck --full --strict` both passed.
- All **1,653 original release assets**, totalling **1,419,351,026 bytes**, were checked against upstream byte counts and SHA-256 digests. The three ZIPs preserve original filenames and bytes.
- Original `LICENSE`, `credit.md`, `THIRD_PARTY_NOTICES.md`, author information, and history remain intact.
- Native browseable Git mirror: **{'successful' if mirror_result['success'] else 'not available with the current workflow token; use the complete bundle'}**.
- This job does not change `hi/main`. Main before: `{main_before}`; after: `{main_after}`.

## Open or restore

For source files, download and unzip `glsl-studies-source-fbd8580.zip`.

For the complete upstream Git repository:

```sh
git clone --mirror glsl-studies-complete.bundle glsl-studies.git
git clone glsl-studies.git glsl-studies
```

For animation files, unzip each corresponding previews ZIP. Original README links are preserved exactly and still point to upstream; the same animation bytes are independently saved in these archives.

Check `SHA256SUMS` and `BACKUP-VERIFICATION.json` for evidence. GitHub issues, discussions, stars and account settings are not Git objects and are not copied. This backs up the linked `glsl-studies` project; the separate `shader-skills` repository is not included.
"""
(OUT / "README-BACKUP.md").write_text(notes, encoding="utf-8")
files = sorted(path for path in OUT.iterdir() if path.is_file())
(OUT / "SHA256SUMS").write_text("".join(digest_file(path).removeprefix("sha256:") + "  " + path.name + "\n" for path in files))
files.append(OUT / "SHA256SUMS")
assert all(path.stat().st_size < 2_000_000_000 for path in files)

try:
    release = api(f"repos/{TARGET}/releases/tags/{TAG}")
    assert release["draft"], "Refusing to modify an already published backup release"
    assert report["workflow_run"] in release["body"], "Existing draft is not from this backup run"
except urllib.error.HTTPError as error:
    if error.code != 404:
        raise
    release = api(f"repos/{TARGET}/releases", method="POST", data={
        "tag_name": TAG,
        "target_commitish": os.environ["GITHUB_SHA"],
        "name": "GLSL Studies full backup — 2026-12-14",
        "body": notes + "\n\nBackup run: " + report["workflow_run"],
        "draft": True,
        "prerelease": True,
        "make_latest": "false",
    })
existing = {item["name"]: item for item in api(f"repos/{TARGET}/releases/{release['id']}/assets?per_page=100")}
for path in files:
    if path.name in existing:
        item = existing[path.name]
        assert item["size"] == path.stat().st_size and item.get("digest") == digest_file(path), "Existing backup asset differs; refusing to overwrite"
        continue
    print("Uploading " + path.name + f" ({path.stat().st_size} bytes)", flush=True)
    run(["gh", "release", "upload", TAG, str(path), "--repo", TARGET])
uploaded = {item["name"]: item for item in api(f"repos/{TARGET}/releases/{release['id']}/assets?per_page=100")}
for path in files:
    item = uploaded[path.name]
    assert item["size"] == path.stat().st_size, "Remote archive size differs"
    assert item.get("digest") == digest_file(path), "Remote archive SHA-256 differs"
release = api(f"repos/{TARGET}/releases/{release['id']}", method="PATCH", data={"draft": False, "prerelease": True, "make_latest": "false", "body": notes})
print("BACKUP_COMPLETE " + release["html_url"], flush=True)
with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
    summary.write(notes + "\n\nRelease: " + release["html_url"] + "\n\nAll uploaded archive sizes and SHA-256 digests verified.\n")
