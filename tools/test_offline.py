"""Run only the named regression tests; no live desktop input."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SUITES = """
combined_target dynamic_tracker ownership recovery_supervisor task_journal
timeline_view temporal_patch visual_action_wait visual_pipeline input_activity
idle_handback handoff mcp_handoff realtime workflow obstruction iteration
""".split()

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        run = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", *("test_" + s for s in SUITES)],
            cwd=Path(__file__).resolve().parents[1] / "scripts",
            env=dict(os.environ, LOCALAPPDATA=temp, PYTHONUTF8="1", FASTMCP_CHECK_FOR_UPDATES="off"),
        )
    sys.exit(run.returncode)
