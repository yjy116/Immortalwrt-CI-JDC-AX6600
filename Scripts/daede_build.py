#!/usr/bin/env python3
"""Select the DAE and DAED main packages without editing linker flags."""
import argparse
from pathlib import Path
import re

from proxy_metadata import require

PACKAGES = {"dae": "github.com/daeuniverse/dae", "daed": "github.com/daeuniverse/dae-wing"}
BUILD_TARGET = "GO_PKG_BUILD_PKG"
MAIN_VALUE = "$(GO_PKG)"


def recipe_assignments(text, name):
    pattern = (rf"^[ \t]*(?:(?:override|export)[ \t]+)*{name}[ \t]*"
               r"(?P<operator>[:+?!]*=)[ \t]*(?P<value>[^#\n]*)(?:#[^\n]*)?$")
    matches = list(re.finditer(pattern, text, re.M))
    for match in matches:
        require(match["operator"] in ("=", ":=", "::=", ":::="),
                f"Unexpected {name} assignment operator: {match['operator']}")
        require(not text[:match.start()].endswith("\\\n") and not match[0].endswith("\\"),
                f"Unexpected continued {name} assignment")
    return matches


def select_main_package(text, package):
    anchors = recipe_assignments(text, "GO_PKG")
    require(len(anchors) == 1 and anchors[0]["value"].strip() == package,
            f"Expected one GO_PKG assignment for {package}")
    targets = recipe_assignments(text, BUILD_TARGET)
    if targets:
        require(len(targets) == 1 and targets[0]["value"].strip() in (MAIN_VALUE, package),
                f"Unexpected {BUILD_TARGET} assignment for {package}")
        return text
    # Insert after a complete assignment, never at a diff line number.
    end = anchors[0].end()
    return f"{text[:end]}\n{BUILD_TARGET}:={MAIN_VALUE}{text[end:]}"


def prepare_build_recipes(source):
    updates = {}
    for name, package in PACKAGES.items():
        path = source / name / "Makefile"
        updates[path] = select_main_package(path.read_text(encoding="utf-8"), package)
    for path, recipe in updates.items():
        path.write_text(recipe, encoding="utf-8", newline="\n")
    print("DAEDE: selected main Go packages without changing upstream linker flags")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    prepare_build_recipes(parser.parse_args().source)
