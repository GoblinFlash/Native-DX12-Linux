"""Run the source-only CPU checks used by pull requests."""
import argparse
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
MODES = {"normal": (), "optimized": ("-O",)}
CHECKS = (
    ("-c", 'import pathlib, runpy; runpy.run_path("build.py")["verify_sources"](pathlib.Path.cwd())'),
    ("tests/test_build.py",),
    ("container/test_launcher.py",),
    ("tests/test_benchmark_installer.py",),
    ("tests/test_runtime_guard.py",),
    # RelocationTests needs pinned runtime inputs from a completed build.
    ("tests/test_runtime_release.py", "ReaderTests", "TargetTests", "BootstrapTests"),
    ("tests/test_prepare_deps_extra_path.py",),
    ("deps/test_prepare_deps_offline.py",),
    ("deps/test_fetch_receipt.py",),
    ("-m", "unittest", "discover", "-s", "tests", "-p", "test_community*.py"),
    ("-m", "unittest", "discover", "-s", "tests", "-p", "test_intake*.py"),
    ("-m", "unittest", "discover", "-s", "tests", "-p", "test_pr19_intake.py"),
    ("tests/test_memory_backing.py",),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=MODES, help="Run one mode (default: run both).")
    args = parser.parse_args()
    parent = Path(os.environ.get("NDX12_TEST_ROOT") or tempfile.gettempdir()).resolve()
    if parent.is_relative_to(ROOT) or not parent.is_dir():
        sys.exit("NDX12_TEST_ROOT must be an existing directory outside the source tree.")

    for mode, flags in MODES.items():
        if args.mode and args.mode != mode:
            continue
        output = tempfile.mkdtemp(prefix=f"ndx12-cpu-{mode}-", dir=parent)
        print(f"[{mode}] NDX12_TEST_ROOT={output}", flush=True)
        env = dict(os.environ, NDX12_TEST_ROOT=output, TMPDIR=output)
        # Always exercise the verifier from the checkout whose pins were checked.
        env.pop("NDX12_VERIFIER_SOURCE", None)
        for check in CHECKS:
            command = [sys.executable, "-I", "-B", *flags, *check]
            print(shlex.join(command), flush=True)
            result = subprocess.run(command, cwd=ROOT, env=env)
            if result.returncode:
                return result.returncode if result.returncode > 0 else 128 - result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
