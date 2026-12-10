"""Keep runtime start, config apply and package install separate from boot policy."""
import re

from proxy_metadata import require

BOOT_KEY = "honk.main.boot_enabled"
ENABLE_LINK = "/etc/init.d/honk enable >/dev/null 2>&1"
STATIC_WRITE = re.compile(r"""\buci\s+(?:-q\s+)?set\s+['"]?honk\.main\.boot_enabled=['"]?[01]\b""")
FORCED_LINK = re.compile(r"/etc/init\.d/honk[ \t]+enable[ \t]+>")
CONTROL_EDITS = (
    (f"\tuci -q set {BOOT_KEY}='1' || :\n", ""),
    (f" && uci set {BOOT_KEY}='1'", ""),
    (f"\tinitialized=1\n\t{ENABLE_LINK} || :\n", "\tinitialized=1\n"),
    (f"\t{ENABLE_LINK} || :\n\tinitialize_committed=1\n", "\tinitialize_committed=1\n"),
)
RPC_EDITS = (
    (f'\tif [ "$1" = 1 ]; then\n\t\tuci set {BOOT_KEY}=1 || return 1\n\tfi\n', ""),
    (f'\tif [ "$1" = 1 ]; then\n\t\t{ENABLE_LINK} || true\n\tfi\n', ""),
    (f" || ! uci set {BOOT_KEY}=1", ""),
    (f"\t\t{ENABLE_LINK} || true\n\t\tapply_failed=0\n", "\t\tapply_failed=0\n"),
)
SYNC_LINK = (f"if uci -q get {BOOT_KEY} | grep -qx 1; then /etc/init.d/honk enable; "
             "else /etc/init.d/honk disable; fi")
INSTALL_EDITS = tuple(
    (f"{newline}{ENABLE_LINK} || true{newline}", f"{newline}{SYNC_LINK}{newline}")
    for newline in ("\n", r"\n")
)


def preserve_boot_policy(text, edits):
    for original, replacement in edits:
        require(text.count(original) <= 1, "Honk boot adapter: duplicate upstream boot override")
        text = text.replace(original, replacement)
    require(not (STATIC_WRITE.search(text) or FORCED_LINK.search(text)),
            "Honk boot adapter: unrecognized upstream boot override")
    return text
