"""The tests of the workflows' decisions (workflows.test.mjs), run with node's test runner."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_workflow_decisions():
    r = subprocess.run(["node", "--test", str(Path(__file__).with_name("workflows.test.mjs"))],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
