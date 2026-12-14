"""Exercise the source-aware staging of the official firewall4 archive."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "Scripts/owrt_firewall4.py"
PACKAGE = Path("package/network/config/firewall4/Makefile")
COMMIT = "3722eadc088c3ab81389596ca9796112b436583a"
UPSTREAM_HASH = "a95c6cfe419c7d4e22bda5608aa6e46c67dadc9c7096879702d614cc498759d0"
REPACK_HASH = "9ce4fee1c5f90e5b097216ef49c8ec981adc5911939622d031f555d103a58ba3"
ARCHIVE = "firewall4-2026.11.08~3722eadc.tar.zst"
RECIPE = f"""include $(TOPDIR)/rules.mk
PKG_NAME:=firewall4
PKG_RELEASE:=2
PKG_SOURCE_PROTO:=git
PKG_SOURCE_URL=$(PROJECT_GIT)/project/firewall4.git
PKG_SOURCE_DATE:=2026-11-08
PKG_SOURCE_VERSION:={COMMIT}
PKG_MIRROR_HASH:={UPSTREAM_HASH}
include $(INCLUDE_DIR)/package.mk
$(eval $(call BuildPackage,firewall4))
"""


class FirewallArchive(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / PACKAGE).parent.mkdir(parents=True)
        download = self.root / "include/download.mk"
        download.parent.mkdir()
        download.write_text("PROJECT_GIT = https://git.openwrt.org\n", encoding="utf-8")

    def apply(self, recipe, *, script=SCRIPT):
        path = self.root / PACKAGE
        path.write_text(recipe, encoding="utf-8", newline="\n")
        result = subprocess.run([sys.executable, str(script), str(self.root)],
                                text=True, capture_output=True, timeout=10)
        return result, path.read_text(encoding="utf-8")

    def test_official_archive_is_staged_without_changing_recipe(self):
        result, changed = self.apply(RECIPE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(changed, RECIPE)
        archive = self.root / "dl" / ARCHIVE
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), UPSTREAM_HASH)
        receipt = json.loads((self.root / "FIREWALL4-SOURCE.json").read_text())
        self.assertEqual(receipt["source_commit"], COMMIT)
        self.assertEqual(receipt["declared_hash"], UPSTREAM_HASH)
        self.assertEqual(receipt["effective_hash"], UPSTREAM_HASH)
        self.assertEqual(receipt["state"], "staged")

    def test_verified_download_is_reused(self):
        result, _ = self.apply(RECIPE)
        self.assertEqual(result.returncode, 0, result.stderr)
        archive = self.root / "dl" / ARCHIVE
        archive_stat = archive.stat()
        result, changed = self.apply(RECIPE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(changed, RECIPE)
        self.assertEqual(archive.stat().st_mtime_ns, archive_stat.st_mtime_ns)
        receipt = json.loads((self.root / "FIREWALL4-SOURCE.json").read_text())
        self.assertEqual(receipt["state"], "reused")

    def test_unknown_bytes_in_download_cache_are_rejected(self):
        archive = self.root / "dl" / ARCHIVE
        archive.parent.mkdir()
        archive.write_bytes(b"not a verified archive")
        result, changed = self.apply(RECIPE)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("firewall4 download cache SHA-256 mismatch", result.stderr)
        self.assertEqual(changed, RECIPE)
        self.assertEqual(archive.read_bytes(), b"not a verified archive")

    def test_corrupt_bundled_archive_is_rejected_before_staging(self):
        bundle = self.root / "local-ci"
        script = bundle / "Scripts" / SCRIPT.name
        script.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPT, script)
        archive = bundle / "sources/firewall4" / ARCHIVE
        archive.parent.mkdir(parents=True)
        archive.write_bytes(b"corrupt bundle")

        result, changed = self.apply(RECIPE, script=script)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Bundled firewall4 archive SHA-256 mismatch", result.stderr)
        self.assertEqual(changed, RECIPE)
        self.assertFalse((self.root / "dl").exists())
        self.assertFalse((self.root / "FIREWALL4-SOURCE.json").exists())

    def test_future_upstream_revision_is_unchanged(self):
        recipe = RECIPE.replace(COMMIT, "f" * 40).replace(UPSTREAM_HASH, "a" * 64)
        result, changed = self.apply(recipe)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(changed, recipe)
        receipt = json.loads((self.root / "FIREWALL4-SOURCE.json").read_text())
        self.assertEqual(receipt["state"], "unmodified")
        self.assertEqual(receipt["effective_hash"], "a" * 64)
        self.assertFalse((self.root / "dl").exists())

    def test_unknown_same_revision_metadata_is_rejected_without_writing(self):
        recipes = (RECIPE.replace(UPSTREAM_HASH, "a" * 64),
                   RECIPE.replace(UPSTREAM_HASH, REPACK_HASH),
                   RECIPE.replace("2026-11-08", "2026-11-09"),
                   RECIPE.replace("PKG_SOURCE_PROTO:=git", "PKG_SOURCE_PROTO:=svn"),
                   RECIPE.replace("$(PROJECT_GIT)/project", "https://example.invalid/project"),
                   RECIPE + "PKG_SOURCE:=different.tar.zst\n",
                   RECIPE + "PKG_SOURCE_SUBDIR:=different\n",
                   RECIPE + "PKG_VERSION:=different\n",
                   RECIPE + f"PKG_MIRROR_HASH:={REPACK_HASH}\n")
        for recipe in recipes:
            with self.subTest(recipe=recipe):
                result, changed = self.apply(recipe)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(changed, recipe)
                self.assertFalse((self.root / "FIREWALL4-SOURCE.json").exists())

    def test_changed_project_git_is_not_silently_rebound(self):
        (self.root / "include/download.mk").write_text(
            "PROJECT_GIT = https://example.invalid\n", encoding="utf-8")
        result, changed = self.apply(RECIPE)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(changed, RECIPE)


if __name__ == "__main__":
    unittest.main()
