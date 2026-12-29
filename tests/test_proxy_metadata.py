"""Reject drift between maintained pins, Makefiles and released assets."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts"))
from proxy_metadata import assignment, checked_hash, daede_metadata, honk_metadata, verify_provenance

CORE = "a" * 40
HASH = "b" * 64
PINS = {"CORE_COMMIT": CORE, "CORE_REPOSITORY": "https://github.com/daeuniverse/honk.git",
        "DOONA_COMMIT": "c" * 40, "DOONA_ARCHIVE": "doona-cccccccc-bbbbbbbbbbbb.tar.gz"}
CORE_MAKE = f"""PKG_VERSION:=2026.11.03
PKG_RELEASE:=1
CORE_COMMIT:={CORE}
HONK_SOURCE_TAG?=source-123
HONK_SOURCE_URL?=https://github.com/kenzok8/openwrt-honk/releases/download/$(HONK_SOURCE_TAG)
PKG_SOURCE:=$(HONK_ASSET)
PKG_SOURCE_URL?=$(HONK_SOURCE_URL)/
PKG_HASH:=$(HONK_HASH)
""" + "".join(f"HONK_ASSET_{arch}?=honk-core-$(CORE_COMMIT)-{arch.lower()}.tar.gz\n"
              f"HONK_HASH_{arch}?={HASH}\n" for arch in ("AARCH64", "X86_64", "ARMV7"))
UI_MAKE = f"""PKG_VERSION:=2026.11.03
PKG_RELEASE:=1
HONK_SOURCE_TAG?=source-123
PKG_SOURCE_URL?=https://github.com/kenzok8/openwrt-honk/releases/download/$(HONK_SOURCE_TAG)
PKG_SOURCE:={PINS['DOONA_ARCHIVE']}
PKG_HASH:={HASH}
"""
GATED_CORE = CORE_MAKE.replace("PKG_SOURCE:=", "ifneq ($(HONK_ASSET),)\nPKG_SOURCE:=", 1).replace(
    "PKG_HASH:=$(HONK_HASH)\n", "PKG_HASH:=$(HONK_HASH)\nelse\nPKG_SOURCE_URL:=\nendif\n", 1)
STABLE_CORE = GATED_CORE.split("HONK_ASSET_ARMV7?=")[0] + (
    "ifeq ($(ARCH),arm)\nHONK_ASSET:=$(HONK_ASSET_ARMV7)\nHONK_HASH:=$(HONK_HASH_ARMV7)\nendif\n")


class MetadataTests(unittest.TestCase):
    def test_reads_latest_makefile_hashes_not_historical_constants(self):
        result = honk_metadata(CORE_MAKE, UI_MAKE, PINS)
        self.assertEqual(result["source_tag"], "source-123")
        self.assertEqual(result["assets"]["aarch64"]["sha256"], HASH)
        self.assertEqual(result["assets"]["doona"]["name"], PINS["DOONA_ARCHIVE"])

    def test_mismatched_tag_and_pin_fail(self):
        for core, ui in ((CORE_MAKE, UI_MAKE.replace("source-123", "source-456")),
                         (CORE_MAKE.replace(CORE, "d" * 40), UI_MAKE)):
            with self.assertRaises(ValueError):
                honk_metadata(core, ui, PINS)

    def test_unsupported_architecture_url_clear_keeps_verified_assets(self):
        expected = honk_metadata(CORE_MAKE, UI_MAKE, PINS)
        self.assertEqual(honk_metadata(GATED_CORE, UI_MAKE, PINS), expected)
        indented = GATED_CORE.replace("\nPKG_SOURCE", "\n  PKG_SOURCE")
        self.assertEqual(honk_metadata(indented, UI_MAKE, PINS), expected)

    def test_stable_and_legacy_cores_match_only_their_own_provenance(self):
        stable = ["x86_64", "aarch64"]
        legacy = [*stable, "armv7"]
        for makefile, expected, other in ((STABLE_CORE, stable, legacy), (GATED_CORE, legacy, stable)):
            with self.subTest(expected=expected):
                assets = honk_metadata(makefile, UI_MAKE, PINS)["assets"]
                self.assertEqual(set(assets), {*expected, "doona"})
                core = {"repository": PINS["CORE_REPOSITORY"], "commit": CORE}
                declared = assets.keys() - {"doona"}
                verify_provenance({"core": {**core, "architectures": expected}}, PINS, declared)
                with self.assertRaisesRegex(ValueError, "architecture mismatch"):
                    verify_provenance({"core": {**core, "architectures": other}}, PINS, declared)

    def test_partial_architecture_declarations_fail(self):
        for prefix in ("HONK_HASH_ARMV7", "HONK_ASSET_ARMV7"):
            core = "\n".join(line for line in CORE_MAKE.splitlines() if not line.startswith(prefix))
            with self.subTest(missing=prefix), self.assertRaisesRegex(ValueError, prefix):
                honk_metadata(core, UI_MAKE, PINS)

    def test_missing_firmware_architecture_fails_even_with_other_valid_pairs(self):
        core = "\n".join(line for line in CORE_MAKE.splitlines() if "_AARCH64" not in line)
        with self.assertRaisesRegex(ValueError, "aarch64"):
            honk_metadata(core, UI_MAKE, PINS)

    def test_unrecognized_url_override_is_not_ignored(self):
        for core in (
            GATED_CORE.replace("$(HONK_ASSET),)", "$(ARCH),)"),
            GATED_CORE.replace("PKG_SOURCE_URL:=\n", "PKG_SOURCE_URL:=https://example.invalid\n"),
            GATED_CORE.replace("PKG_SOURCE_URL?=$(HONK_SOURCE_URL)/", "PKG_SOURCE_URL?=https://example.invalid"),
            GATED_CORE + "\n  PKG_SOURCE_URL:=https://example.invalid\n",
            CORE_MAKE + "\nPKG_SOURCE_URL:=\n",
        ):
            with self.subTest(core=core), self.assertRaises(ValueError):
                honk_metadata(core, UI_MAKE, PINS)

    def test_verified_release_tag_keeps_exact_urls_and_hashes(self):
        tag = "source-verified-20261117"
        result = honk_metadata(CORE_MAKE.replace("source-123", tag),
                               UI_MAKE.replace("source-123", tag), PINS)
        self.assertEqual(result["source_tag"], tag)
        for asset in result["assets"].values():
            self.assertEqual(asset["sha256"], HASH)
            self.assertEqual(asset["url"],
                f"https://github.com/kenzok8/openwrt-honk/releases/download/{tag}/{asset['name']}")

    def test_unversioned_or_unsafe_source_tags_fail(self):
        for tag in ("latest", "source-latest", "source-verified-latest", "source-verified-123",
                    "source-verified-20261117/other", "source-123?tag=other"):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                honk_metadata(CORE_MAKE.replace("source-123", tag),
                              UI_MAKE.replace("source-123", tag), PINS)

    def test_missing_or_skip_hash_fails(self):
        for value in ("SKIP", "", "b" * 63, "$(shell command)"):
            with self.assertRaises(ValueError):
                checked_hash(value)

    def test_duplicate_assignment_cannot_hide_override(self):
        for operator in (":=", "+="):
            with self.assertRaises(ValueError):
                assignment(f"PKG_HASH:=good\nPKG_HASH{operator}SKIP\n", "PKG_HASH")

    def test_moving_source_url_and_unsafe_asset_fail(self):
        for ui in (UI_MAKE.replace("$(HONK_SOURCE_TAG)", "staging"),
                   UI_MAKE.replace(PINS["DOONA_ARCHIVE"], "../bad.tar.gz")):
            with self.assertRaises(ValueError):
                honk_metadata(CORE_MAKE, ui, PINS)

    def test_provenance_must_match_maintainer_core_and_architecture(self):
        valid = {"core": {"repository": PINS["CORE_REPOSITORY"],
                          "commit": CORE, "architectures": ["aarch64", "armv7", "x86_64"]}}
        architectures = set(valid["core"]["architectures"])
        verify_provenance(valid, PINS, architectures)
        for update in ({"commit": "d" * 40}, {"architectures": ["x86_64"]},
                       {"architectures": [*architectures, "aarch64"]},
                       {"architectures": dict.fromkeys(architectures)},
                       {"repository": "https://example.invalid/core.git"}):
            with self.assertRaises(ValueError):
                verify_provenance({"core": {**valid["core"], **update}}, PINS, architectures)

    def test_daede_rejects_missing_or_mismatched_source_pins(self):
        pins = {"DAE_VERSION": "2026.10.30", "DAED_VERSION": "2026.10.30"}
        pins.update({name: CORE for name in ("CORE_COMMIT", "CORE_UPSTREAM_COMMIT",
                    "DAED_COMMIT", "WING_COMMIT", "OUTBOUND_COMMIT",
                    "QUICGO_BASE_COMMIT", "QUICGO_PERF_TIP")})
        makefiles = {name: f"PKG_VERSION:=2026.10.30\nPKG_RELEASE:=1\n"
                     f"PKG_SOURCE:={name}-src-2026.10.30-bbbbbbbbbbbb.tar.gz\n"
                     f"PKG_SOURCE_URL:=https://github.com/kenzok8/openwrt-daede/releases/download/{name}-src\n"
                     f"PKG_HASH:={HASH}\n" for name in ("dae", "daed")}
        makefiles["luci-app-daede"] = "PKG_VERSION:=1.15\nPKG_RELEASE:=6\n"
        self.assertEqual(daede_metadata(makefiles, pins)["assets"]["dae"]["sha256"], HASH)
        for changed in ({key: value for key, value in pins.items() if key != "CORE_COMMIT"},
                        {**pins, "DAED_VERSION": "2026.01.01"}):
            with self.assertRaises(ValueError):
                daede_metadata(makefiles, changed)


if __name__ == "__main__":
    unittest.main()
