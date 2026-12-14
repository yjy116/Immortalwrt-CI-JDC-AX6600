#!/usr/bin/env python3
"""Stage the official, verified archive for one ambiguous firewall4 source revision."""
import argparse
import hashlib
import json
from pathlib import Path
import re

PACKAGE = Path("package/network/config/firewall4/Makefile")
SOURCE_COMMIT = "3722eadc088c3ab81389596ca9796112b436583a"
VERIFIED_HASH = "a95c6cfe419c7d4e22bda5608aa6e46c67dadc9c7096879702d614cc498759d0"
SOURCE_ARCHIVE = "firewall4-2026.11.08~3722eadc.tar.zst"
ARCHIVE_PATH = Path(__file__).resolve().parents[1] / "sources/firewall4" / SOURCE_ARCHIVE
ARCHIVE_URL = f"https://sources.openwrt.org/{SOURCE_ARCHIVE}"
EXPECTED_RECIPE = {"PKG_NAME": "firewall4", "PKG_SOURCE_PROTO": "git",
                   "PKG_SOURCE_URL": "$(PROJECT_GIT)/project/firewall4.git",
                   "PKG_SOURCE_DATE": "2026-11-08"}


def assignment(text, key):
    pattern = rf"^{re.escape(key)}[ \t]*(?::=|=)[ \t]*(\S+)[ \t\r]*$"
    matches = list(re.finditer(pattern, text, re.M))
    if len(matches) != 1:
        raise ValueError(f"Review firewall4 metadata: expected one {key} assignment")
    return matches[0]


def verify_recipe(text, root):
    for key, value in EXPECTED_RECIPE.items():
        if assignment(text, key)[1] != value:
            raise ValueError(f"Review changed firewall4 archive identity: {key}")
    overrides = r"^(?:PKG_SOURCE|PKG_SOURCE_SUBDIR|PKG_VERSION)[ \t]*[:?+]?="
    if re.search(overrides, text, re.M):
        raise ValueError("Review changed firewall4 archive name/subdirectory")
    download = (root / "include/download.mk").read_text(encoding="utf-8")
    if assignment(download, "PROJECT_GIT")[1] != "https://git.openwrt.org":
        raise ValueError("Review changed firewall4 source repository")


def stage_archive(root):
    data = ARCHIVE_PATH.read_bytes()
    if hashlib.sha256(data).hexdigest() != VERIFIED_HASH:
        raise ValueError("Bundled firewall4 archive SHA-256 mismatch")
    destination = root / "dl" / SOURCE_ARCHIVE
    if destination.exists():
        if hashlib.sha256(destination.read_bytes()).hexdigest() != VERIFIED_HASH:
            raise ValueError("firewall4 download cache SHA-256 mismatch")
        return "reused"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".zst.tmp")
    temporary.write_bytes(data)
    temporary.replace(destination)
    return "staged"


def install(root):
    path = root / PACKAGE
    original = path.read_bytes().decode("utf-8")
    commit = assignment(original, "PKG_SOURCE_VERSION")[1]
    mirror = assignment(original, "PKG_MIRROR_HASH")[1]
    state = "unmodified"
    if commit == SOURCE_COMMIT:
        verify_recipe(original, root)
        if mirror != VERIFIED_HASH:
            raise ValueError("Review unknown firewall4 hash for the same source revision")
        state = stage_archive(root)
    receipt = {
        "source_commit": commit,
        "declared_hash": mirror,
        "effective_hash": mirror,
        "state": state,
        "reviewed_commit": SOURCE_COMMIT,
        "reviewed_archive": SOURCE_ARCHIVE,
        "reviewed_archive_url": ARCHIVE_URL,
        "reviewed_archive_sha256": VERIFIED_HASH,
        "recipe_sha256": hashlib.sha256(original.encode("utf-8")).hexdigest(),
        "reviewed_verification": "Official OpenWrt archive SHA-256 and file tree compared with the pinned Git revision",
    }
    (root / "FIREWALL4-SOURCE.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"firewall4 source hash: {state}; {receipt['source_commit']}; {receipt['effective_hash']}")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    install(parser.parse_args().root)


if __name__ == "__main__":
    main()
