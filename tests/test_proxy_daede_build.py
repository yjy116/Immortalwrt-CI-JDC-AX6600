"""Exercise the DAEDE recipe edit with real GNU Make expansion."""
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts"))
from daede_build import select_main_package

WING = "github.com/daeuniverse/dae-wing"
DAE = "github.com/daeuniverse/dae"
VERSION = "2026.11.28"
TARGET = "GO_PKG_BUILD_PKG:=$(GO_PKG)"
WING_RECIPE = "\n".join((
    f"PKG_VERSION:={VERSION}",
    f"GO_PKG:={WING}",
    "GO_PKG_LDFLAGS_X:= " + "\\",
    "\t$(GO_PKG)/db.AppName=daed " + "\\",
    "\t$(GO_PKG)/db.AppVersion=$(PKG_VERSION)",
    "",
))


def evaluate_make(recipe):
    # OpenWrt's Go helper turns each GO_PKG_LDFLAGS_X word into an -X argument.
    probe = r"""
GO_PKG_BUILD_PKG?=$(GO_PKG)/...
$(info BUILD_TARGET=$(GO_PKG_BUILD_PKG))
$(info LINKER_FLAGS=$(patsubst %,-X %,$(GO_PKG_LDFLAGS_X)))
verify: ;
"""
    result = subprocess.run(
        [os.environ.get("MAKE", "make"), "-rsR", "--no-print-directory", "-f", "-", "verify"],
        input=recipe + probe, text=True, capture_output=True, check=True, timeout=10,
    )
    return dict(line.split("=", 1) for line in result.stdout.splitlines())


class DaedeBuildTests(unittest.TestCase):
    def test_daed_selects_main_and_preserves_both_linker_symbols(self):
        result = evaluate_make(select_main_package(WING_RECIPE, WING))
        self.assertEqual(result["BUILD_TARGET"], WING)
        self.assertEqual(result["LINKER_FLAGS"],
                         f"-X {WING}/db.AppName=daed -X {WING}/db.AppVersion={VERSION}")

    def test_dae_preserves_other_assignments(self):
        recipe = f"GO_PKG:={DAE}\nGO_PKG_EXCLUDES:=control/kern/tests\n"
        updated = select_main_package(recipe, DAE)
        self.assertEqual(updated, recipe.replace(f"GO_PKG:={DAE}\n",
                                                f"GO_PKG:={DAE}\n{TARGET}\n"))
        self.assertEqual(evaluate_make(updated)["BUILD_TARGET"], DAE)

    def test_already_correct_target_is_left_alone(self):
        recipe = WING_RECIPE + TARGET + "\n"
        self.assertEqual(select_main_package(recipe, WING), recipe)

    def test_invalid_or_ambiguous_package_assignment_is_rejected(self):
        recipes = (WING_RECIPE.replace(WING, DAE), WING_RECIPE + f"GO_PKG:={WING}\n",
                   "OTHER:= " + "\\\n" + WING_RECIPE.split("\n", 1)[1])
        for recipe in recipes:
            with self.subTest(recipe=recipe), self.assertRaisesRegex(ValueError, "GO_PKG"):
                select_main_package(recipe, WING)

    def test_wrong_duplicate_or_continued_target_is_rejected(self):
        # The previous zero-context insertion landed inside this exact continuation.
        broken = WING_RECIPE.replace("\t$(GO_PKG)/db.AppVersion", TARGET + "\n\t$(GO_PKG)/db.AppVersion")
        expanded = evaluate_make(broken)
        self.assertEqual(expanded["BUILD_TARGET"], WING + "/...")
        self.assertIn(f"-X GO_PKG_BUILD_PKG:={WING}", expanded["LINKER_FLAGS"])
        recipes = (broken, WING_RECIPE + TARGET + "\n" + TARGET + "\n",
                   WING_RECIPE + "GO_PKG_BUILD_PKG:=$(GO_PKG)/...\n",
                   WING_RECIPE + "GO_PKG_BUILD_PKG+=$(GO_PKG)\n")
        for recipe in recipes:
            with self.subTest(recipe=recipe), self.assertRaisesRegex(ValueError, "GO_PKG_BUILD_PKG"):
                select_main_package(recipe, WING)


if __name__ == "__main__":
    unittest.main()
