# Build and CPU validation

Run the CPU checks directly from the source tree, or fetch the pinned dependencies
and use `build.py` to compile the project. These checks verify source
integrity and CPU behavior without running or benchmarking GPU workloads.

## Quick CPU check

On Linux, use Python 3.11 or newer (`python3`) and Node.js (`node`) on `PATH`.
The community tests use Node.js. One dependency test runs a temporary script
with `/usr/bin/python3`, so that interpreter must also be available.

Run the following command from the repository root.

```sh
python3 -I -B tests/run_cpu.py
```

The [test runner](../tests/run_cpu.py) verifies the files listed in
`sources.lock.json` and runs the same CPU test groups as the pull request
workflow. You can run it without a prior build or a GPU.

- By default the runner uses normal Python first, then optimized Python (`-O`).
  Use `--mode normal` or `--mode optimized` to select one mode.
- The runner prints a separate output directory for each mode. By default it
  uses the system temporary directory. To choose another parent, set
  `NDX12_TEST_ROOT` to an existing writable directory outside the source tree.
  In either case, the filesystem must allow tests to execute temporary scripts
  there. A `noexec` mount will cause the dependency tests to fail.
- The fetch receipt tests check the output directory and all its parents.
  Each must be owned by you or `root`. Any directory writable by the group
  or others must also have the sticky bit set.
- The runner stops at the first failure. [Relocation tests](#relocation-tests)
  run separately because they need files from a completed build.

## CPU build

### Prerequisites

Install the [host prerequisites](../deps/README.md) or follow the
[build container guide](../container/README.md) for container setup and output
ownership. The project tools do not install system packages.

Run the following commands from the source root. The examples use separate
directories under `$HOME` for the cache and build output. Keep both outside
the source tree and keep the cache outside the build directory.

### Fetch dependencies

This step uses the network to download pinned sources into the cache.

```sh
python3 -I -B deps/prepare_deps.py fetch --cache "$HOME/ndx12-cache"
```

### Offline build

Choose a fresh build directory that is empty or does not yet exist.
The example uses two parallel jobs. The maximum is four.

```sh
python3 -I -B build.py --build-root "$HOME/ndx12-build" \
  --cache "$HOME/ndx12-cache" --jobs 2 --offline --targets intel,rtx,amd
```

On the host, `--offline` uses a network namespace for the dependency build
and rejects missing inputs. For OCI builds the container launcher supplies
`--network=none` and avoids a nested `unshare`. Keep the launch receipt.

A successful build writes `project/build-results.json` under the build directory.
It compiles the selected targets and runs CPU admission checks without launching
GPU work.

## CPU regression checks

### Individual tests

The [quick CPU check](#quick-cpu-check) already includes the build and runtime
guard tests. To run just those groups, create a writable output directory
outside the source tree. The scripts keep a separate subdirectory for each run.

```sh
export NDX12_TEST_ROOT="$HOME/ndx12-test-output"
mkdir -p "$NDX12_TEST_ROOT"
python3 -I -B tests/test_build.py
python3 -I -B -O tests/test_build.py
python3 -I -B tests/test_runtime_guard.py
python3 -I -B -O tests/test_runtime_guard.py
```

### Relocation tests

The quick check covers file access, target selection and input validation.
Running the full `test_runtime_release.py` file also installs the runtime in
two directories, compares the installed files byte for byte and verifies
both installations.

These relocation tests need matching runtime inputs from a completed build
that includes the `rtx` target. Adjust the build path below if you used a
different directory.

```sh
export NDX12_TEST_ROOT="$HOME/ndx12-test-output"
mkdir -p "$NDX12_TEST_ROOT"
export NDX12_RUNTIME_INPUTS="$HOME/ndx12-build/project/runtime-inputs"
python3 -I -B tests/test_runtime_release.py
python3 -I -B -O tests/test_runtime_release.py
```

The loader retains logical @PACKAGE@/, @HEADERS@/ and @ARTIFACTS@/ locators.
It checks traversal/symlink boundaries and reads metadata/content from the same
opened descriptor. /proc/self/fd is required. This is a trusted-interpreter
integrity boundary, not an OS sandbox for arbitrary native code or existing FDs.

## GPU use and current limits

There is currently no documented public plan generator or end-to-end NVIDIA
benchmark runner in this source export. `native_bootstrap.py` consumes an explicitly
pinned host/workload plan; a copied development plan is not a portable example.
The [recorded NVIDIA measurements](../Benchmark%20Results/NVIDIA/measurement-details.md)
therefore cannot be replayed as a public one-command demo yet.
The build container exposes no GPU devices and never enables execution.

No public runtime split or Intel/AMD removal is implied. Affine and ParallelSort
share admission and dependencies. CPU preparation, a saved receipt, code review
and fresh hardware execution are separate evidence levels.

The [tests directory](../tests/README.md) contains test code and sample workloads.
See the vendor pages for recorded results, charts and hardware limits.

- [NVIDIA RTX 4090 — measured experiments and execution checks](../Benchmark%20Results/NVIDIA/README.md)
- [AMD — CPU-side adapter checks](../Benchmark%20Results/AMD/README.md)
- [Intel — early Iris Xe development and test programs](../Benchmark%20Results/Intel/README.md)

## Recorded validation results

These results describe earlier revisions. The counts below apply to those runs
and can differ from the current test suite.

### CPU builds

An earlier real Podman build compiled all three selected CPU targets from a
verified local dependency cache. That receipt predates six runtime-input/template
changes: 172 of 178 input files match the later runtime input set. The later
production runtime stage passed CPU verification using existing pinned compiler
outputs; it did not repeat the full dependency/compiler build.

In a later validation on 2026-11-03, one public-endpoint fetch into a fresh
cache exited 0, followed by complete offline manifest verification: 13/13
entries passed. The same cache was reused and verified again for the build
below, without another fetch.

A recorded source revision then
passed one clean all-target CPU build in an existing immutable Podman toolchain
image: `--targets intel,rtx,amd`, `--jobs 2`, outer `--network=none`, no devices,
exit 0 in 516 seconds. All 18 dependency commands exited 0. Of 37 project
commands, 35 exited 0 and two expected refusals exited 1 with
`RTX_REJECT:DIRECT_PROFILE`. Installed runtime verification passed normally
and with `-O`: 177 files, 81 runtime pins, 61 packet pins and 43 modules.
AMD retains `full_frontend_link=false`; GPU execution was `NOT_RUN`.

The current documentation and source lock succeed those built bytes; no clean
rebuild of the current source revision is claimed here. The historical result does not provision a
clean host or transfer the recorded GPU qualification to rebuilt artifacts.
Bit-identical complete outputs across hosts or build roots are not promised.

### CPU regression tests

Recorded tests on the pinned source ran 20 build-test methods, 14 runtime-release
methods and one guard method containing 27 source-defined subcases per Python
mode. A subcase count is distinct from unittest method count. Runtime admission
checked 177 installed files, 81 runtime pins, 61 packet pins and 43 loaded modules.
Device access and native libraries were blocked in those admission checks;
CARD_INFO profile checks were mocked. These are CPU results, not device execution.

## Licensing

Andrew Kapica project-owned portions: Copyright (C) 2026 Andrew Kapica,
GPL-3.0-or-later; see [LICENSE](../LICENSE). Third-party originals, adaptations and declaration
material retain their applicable original terms and notices; see [NOTICE](../NOTICE) and
component licence files. This is not a blanket GPL relicensing of dependencies
or a clean-room claim.

The source distribution excludes dependency trees, build outputs, toolchain/OCI
images, credentials, private sessions and raw development evidence.
