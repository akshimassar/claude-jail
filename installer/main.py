"""python3 -I -B TREE/installer/main.py home REPO TREE
python3 -I -B TREE/installer/main.py desktop REPO TREE [--bump]
TREE is a fresh clone of REPO's main branch (see install-claude.sh); -I leaves the script's own
directory out of sys.path, so TREE is put there by hand."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from installer import claude_dir, core, desktop, home  # noqa: E402


def main(argv):
    if len(argv) >= 3 and argv[0] in ("home", "desktop"):
        what, repo, tree, rest = argv[0], argv[1], argv[2], argv[3:]
        try:
            claude_dir.check_links(tree)
            if what == "home" and not rest:
                return home.main(repo, tree)
            if what == "desktop":
                return desktop.main(repo, tree, rest)
        except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as e:
            core.warn(f"Error: {e}")
            return 1
        except KeyboardInterrupt:
            core.warn("\nInterrupted")
            return 130
    core.warn(__doc__.split("\nTREE")[0])
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
