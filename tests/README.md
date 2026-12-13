# Tests

This folder contains test programs, checks and sample workloads for Native DX12 Linux.
For measurements and charts, see [Benchmark Results](../Benchmark%20Results/README.md).

## Running the Python CPU checks

On Linux, use Python 3.11 or newer (`python3`) and Node.js (`node`) on `PATH`.
The community tests use Node.js. One dependency test runs a temporary script
with `/usr/bin/python3`, so that interpreter must also be available.

Run the following command from the repository root.

```sh
python3 -I -B tests/run_cpu.py
```

The runner verifies the pinned files and runs the pull request CPU tests in
normal and optimized (`-O`) Python. It needs no prior build or GPU and stops
at the first failure.

Use `--mode normal` or `--mode optimized` for a single mode. The runner prints
a separate output directory for each mode under the system temporary directory
by default. The tests must be able to write and execute scripts there. If that
filesystem uses `noexec`, set `NDX12_TEST_ROOT` to an existing writable directory
outside the source tree on a filesystem that allows execution.

The fetch receipt tests check the output directory and all its parents.
Each must be owned by you or `root`. Any directory writable by the group
or others must also have the sticky bit set.

### Individual tests

To run only the build and runtime guard tests, set up a writable output
directory outside the source tree. The scripts keep their per-run results.

```sh
export NDX12_TEST_ROOT="$HOME/ndx12-test-output"
mkdir -p "$NDX12_TEST_ROOT"
python3 -I -B tests/test_build.py
python3 -I -B tests/test_runtime_guard.py
```

### Relocation tests

The quick check omits the relocation tests. To check the runtime in two
installation directories, run the full `test_runtime_release.py` file.
Use matching `project/runtime-inputs` from a completed build that includes
the `rtx` target. Replace `$HOME/ndx12-build` with your external build
directory if it differs from the example.

```sh
export NDX12_TEST_ROOT="$HOME/ndx12-test-output"
mkdir -p "$NDX12_TEST_ROOT"
export NDX12_RUNTIME_INPUTS="$HOME/ndx12-build/project/runtime-inputs"
python3 -I -B tests/test_runtime_release.py
```

See [Build and CPU validation](../docs/validation.md) for prerequisites, build
steps and the individual commands with `-O`. For container builds, see the
[container guide](../container/README.md).

## What is in this folder?

| File or folder | What it checks | Current evidence boundary |
| --- | --- | --- |
| [`run_cpu.py`](run_cpu.py) | Source integrity and the CPU test groups used by pull requests. | Runs without a build. Relocation tests run separately. |
| [`test_build.py`](test_build.py) | Source integrity, build inputs, dependency caches and expected build failures. | CPU-only tests; no GPU work. |
| [`test_runtime_guard.py`](test_runtime_guard.py) | How the runtime verifier responds to allowed and rejected operations. | CPU-only tests in separate processes; not a general security sandbox. |
| [`test_runtime_release.py`](test_runtime_release.py) | Installed runtime files, relocation, target selection and hardware-profile rejection. | CPU-only checks using controlled inputs; no graphics card is accessed. |
| [`amd/`](amd/) | RadeonSI adapter checks and sample HLSL shaders. | The adapter test uses CPU doubles and explicitly reports `GPU=NOT_RUN`. |
| [`intel/`](intel/) | D3D12 compute and graphics test programs, plus Gallium/Iris probes. | Source programs for specific workloads; their presence does not prove successful GPU execution in this release. |
| [`third_party/miniengine/`](third_party/miniengine/) | Original and adapted MiniEngine histogram shader, adaptation patch and licensing records. | A third-party test component, not proof of a completed GPU benchmark. |

The Intel samples cover compute calculations, triangle rendering, textured drawing and indexed drawing with depth testing. The Gallium probes examine selected driver operations.

## GPU tests and results

Passing these CPU checks does not demonstrate game compatibility or a GPU performance improvement. The recorded [NVIDIA RTX 4090 results](../Benchmark%20Results/NVIDIA/README.md) are documented separately. A simpler public GPU benchmark runner is still in development.

Third-party files retain their own terms. See [MiniEngine notices](third_party/miniengine/NOTICE.md) and its upstream license.
