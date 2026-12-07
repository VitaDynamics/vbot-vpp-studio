#!/usr/bin/env python3
"""Sync GitHub Releases and their binary assets to a Tencent CNB mirror repository.

Pure Python 3.10+ stdlib (no third-party dependencies).
Environment variables:
  CNB_TOKEN         (required) Tencent CNB access token with repo-contents:rw
  CNB_REPO_URL      (optional) e.g. https://cnb.cool/Vbot/vbot-vpp-studio(.git)
  CNB_REPO_SLUG     (optional) e.g. Vbot/vbot-vpp-studio (derived from CNB_REPO_URL if omitted)
  GITHUB_TOKEN      (required) GitHub Actions token (works for private and public repos)
  GITHUB_REPOSITORY (required) e.g. VitaDynamics/vbot-vpp-studio
  SYNC_TAG          (optional) Specific tag to sync (e.g. v1.0.0); empty syncs all published releases
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request


CNB_API = "https://api.cnb.cool"
GH_API = "https://api.github.com"


def normalize_cnb_slug(raw_url: str, raw_slug: str) -> str:
    if raw_slug.strip():
        return raw_slug.strip().strip("/").removesuffix(".git")
    url = raw_url.strip()
    if not url:
        raise SystemExit("Either CNB_REPO_SLUG or CNB_REPO_URL must be set")
    if "://" not in url:
        url = "https://" + url
    parsed = urllib.parse.urlparse(url)
    slug = parsed.path.strip("/").removesuffix(".git")
    if "/" not in slug:
        raise SystemExit(f"Could not parse CNB repo slug from: {raw_url!r}")
    return slug


def http_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    body: dict | None = None,
    allow_404: bool = False,
) -> dict | list | None:
    data = None
    req_headers = dict(headers)
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        if allow_404 and exc.code == 404:
            return None
        raise RuntimeError(f"HTTP {exc.code} {method} {url}: {err_body}") from exc


def fetch_github_releases(gh_repo: str, gh_token: str, target_tag: str) -> list[dict]:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {gh_token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "vbot-vpp-studio-cnb-sync",
    }
    if target_tag:
        rel = http_json(
            "GET",
            f"{GH_API}/repos/{gh_repo}/releases/tags/{urllib.parse.quote(target_tag, safe='')}",
            headers=headers,
            allow_404=True,
        )
        return [rel] if isinstance(rel, dict) else []

    releases = http_json(
        "GET",
        f"{GH_API}/repos/{gh_repo}/releases?per_page=30",
        headers=headers,
    )
    assert isinstance(releases, list)
    # Sync oldest -> newest so latest flag ends on newest release
    return [r for r in reversed(releases) if not r.get("draft")]


def download_github_asset(asset: dict, gh_token: str, dest: Path) -> None:
    req = urllib.request.Request(
        asset["url"],
        headers={
            "Accept": "application/octet-stream",
            "Authorization": f"Bearer {gh_token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "vbot-vpp-studio-cnb-sync",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        dest.write_bytes(resp.read())


def upload_bytes_put(upload_url: str, file_path: Path) -> None:
    data = file_path.read_bytes()
    req = urllib.request.Request(
        upload_url,
        data=data,
        headers={
            "Content-Type": "application/octet-stream",
            "Content-Length": str(len(data)),
        },
        method="PUT",
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        resp.read()


def sync_one_release(cnb_slug: str, cnb_token: str, gh_token: str, rel: dict, *, is_latest: bool) -> None:
    tag = rel["tag_name"]
    title = rel.get("name") or tag
    body = rel.get("body") or ""
    prerelease = bool(rel.get("prerelease", False))
    make_latest = "true" if (is_latest and not prerelease) else "false"

    cnb_headers = {
        "Accept": "application/vnd.cnb.api+json",
        "Authorization": f"Bearer {cnb_token}",
        "User-Agent": "vbot-vpp-studio-cnb-sync",
    }

    existing = http_json(
        "GET",
        f"{CNB_API}/{cnb_slug}/-/releases/tags/{urllib.parse.quote(tag, safe='')}",
        headers=cnb_headers,
        allow_404=True,
    )

    if isinstance(existing, dict) and existing.get("id"):
        release_id = str(existing["id"])
        print(f"[CNB] Updating existing release {tag} (id={release_id})")
        http_json(
            "PATCH",
            f"{CNB_API}/{cnb_slug}/-/releases/{release_id}",
            headers=cnb_headers,
            body={
                "name": title,
                "body": body,
                "draft": False,
                "prerelease": prerelease,
                "make_latest": make_latest,
            },
        )
    else:
        print(f"[CNB] Creating release {tag}")
        created = http_json(
            "POST",
            f"{CNB_API}/{cnb_slug}/-/releases",
            headers=cnb_headers,
            body={
                "tag_name": tag,
                "name": title,
                "body": body,
                "draft": False,
                "prerelease": prerelease,
                "make_latest": make_latest,
            },
        )
        assert isinstance(created, dict) and created.get("id"), f"Unexpected create release response: {created}"
        release_id = str(created["id"])

    assets = rel.get("assets") or []
    if not assets:
        print(f"[CNB] Release {tag} has no binary assets.")
        return

    with tempfile.TemporaryDirectory(prefix="cnb-assets-") as tmp:
        tmp_dir = Path(tmp)
        for asset in assets:
            name = asset["name"]
            local_file = tmp_dir / name
            print(f"[GH -> CNB] Downloading {tag}/{name} ({asset.get('size', 0)} bytes)")
            download_github_asset(asset, gh_token, local_file)
            size = local_file.stat().st_size

            print(f"[CNB] Requesting upload URL for {name} ({size} bytes)")
            up = http_json(
                "POST",
                f"{CNB_API}/{cnb_slug}/-/releases/{release_id}/asset-upload-url",
                headers=cnb_headers,
                body={
                    "asset_name": name,
                    "size": size,
                    "overwrite": True,
                },
            )
            assert isinstance(up, dict) and up.get("upload_url") and up.get("verify_url"), f"Unexpected upload URL response: {up}"

            print(f"[CNB] Uploading {name} via PUT")
            upload_bytes_put(up["upload_url"], local_file)

            print(f"[CNB] Confirming upload for {name}")
            http_json("POST", up["verify_url"], headers=cnb_headers)
            print(f"[CNB] Synced asset {tag}/{name} OK")


def main() -> int:
    cnb_token = os.environ.get("CNB_TOKEN", "").strip()
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    gh_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    target_tag = os.environ.get("SYNC_TAG", "").strip()

    if not cnb_token or not gh_token or not gh_repo:
        raise SystemExit("CNB_TOKEN, GITHUB_TOKEN, and GITHUB_REPOSITORY must be set")

    cnb_slug = normalize_cnb_slug(
        os.environ.get("CNB_REPO_URL", ""),
        os.environ.get("CNB_REPO_SLUG", ""),
    )
    print(f"Syncing releases from GitHub ({gh_repo}) -> CNB ({cnb_slug}), tag={target_tag or '<all>'}")

    releases = fetch_github_releases(gh_repo, gh_token, target_tag)
    if not releases:
        print("No published GitHub releases found to sync.")
        return 0

    for idx, rel in enumerate(releases):
        sync_one_release(
            cnb_slug,
            cnb_token,
            gh_token,
            rel,
            is_latest=(idx == len(releases) - 1),
        )

    # On full sync (no specific SYNC_TAG), prune stale CNB releases deleted on GitHub
    if not target_tag:
        cnb_headers = {
            "Accept": "application/vnd.cnb.api+json",
            "Authorization": f"Bearer {cnb_token}",
            "User-Agent": "vbot-vpp-studio-cnb-sync",
        }
        gh_tags = {r["tag_name"] for r in releases}
        cnb_releases = http_json("GET", f"{CNB_API}/{cnb_slug}/-/releases?page=1&page_size=50", headers=cnb_headers)
        if isinstance(cnb_releases, list):
            for crel in cnb_releases:
                ctag = crel.get("tag_name")
                cid = crel.get("id")
                if ctag and cid and ctag not in gh_tags:
                    print(f"[CNB] Pruning stale release {ctag} (id={cid})")
                    http_json("DELETE", f"{CNB_API}/{cnb_slug}/-/releases/{cid}", headers=cnb_headers)

    print(f"Synced {len(releases)} release(s) to https://cnb.cool/{cnb_slug}/-/releases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
