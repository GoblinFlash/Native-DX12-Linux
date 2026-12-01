# <img src="charts/cube-matrix.svg" width="56" align="center" alt=""> Cube Matrix — compact GPU lighting representation

<sub>Research overview · experiments recorded 17–24 November 2026 · not a released benchmark feature</sub>

Cube Matrix investigates whether scene-lighting information can be represented more compactly and reconstructed through the experimental native D3D12 execution path on Linux. Its purpose is to measure the trade-off between storage size, reconstruction cost, lighting quality and final GPU execution time.

## What has been demonstrated

- Hardware was tested in **distinct stages**: early work on **GeForce RTX 2060 SUPER (SM75)**; most experiments on **RTX 4060 Ti (SM89)**; later reconstruction and lighting experiments on **RTX 4090 (SM89)**. The campaigns had different workloads and clock settings; they do not jointly qualify the same implementation across all three GPUs. The 17–20 November runs used NVIDIA Open driver 620.70.06 on Linux, without Vulkan runtime translation. The later Blackwell campaign is documented separately below.
- GPU reconstruction and selected lighting outputs were checked against independent CPU references, including negative controls, for the recorded test variants.
- The native compiler path was able to execute selected reconstruction workloads, including work using NVIDIA Tensor Cores.
- Reduced storage **did not consistently translate into shorter whole-frame execution**. Storage, decoder cost and lighting cost must be measured together.

### Recorded comparison chart

![Cube Matrix on RTX 4090: recorded strong versus constant load comparison](charts/cube-matrix-constant-loads.svg)

*RTX 4090 only. The original chart compares selected compiler load variants on the recorded GPU workloads; it is not a universal frame-performance comparison or evidence for other RTX models.* [Published summary CSV](data/cube-matrix-constant-loads.csv).

These statements describe the recorded experimental workloads, not an integrated general-purpose graphics engine. Neither a broader GPU-family qualification nor an equivalent Vulkan comparison is established by these tests.

## Blackwell update — 24 November 2026

The next Cube Matrix stage moves beyond compact data reconstruction to selective lighting and shadow evaluation. R6 combines lighting anchors with software voxel shadow traversal: pixels with compatible shadow anchors reuse the reconstructed result, while unresolved pixels enter the E list for further evaluation. The A2 + E2 variant uses spatially tiled work distribution (16 × 8 pixels per workgroup, four 8 × 4 warp tiles) and a matching exception-list pass. It builds on the earlier native Tensor Core reconstruction experiments; these are not timings of Tensor Cores alone.

**Test environment:** GeForce RTX 5060 Ti (Blackwell, SM120), NVIDIA Open driver 620.73.04, Linux kernel 7.0.0-44-generic, Plasma X11. GPU/memory clock lock requested at 2407/14001 MHz; reported GPU clock 2400 MHz. Separate campaigns SM120-060 (Camera 1) and SM120-061 (Camera 3), both on Sponza, with the original and a second sun direction.

### 4K lighting and shadow reconstruction

![4K lighting and shadow reconstruction on RTX 5060 Ti: previous FP16 NRCB versus R6 A2 + E2 for two Sponza camera views](charts/cube-matrix-r6-4k.svg)

| Workload | Camera 1 | Camera 3 |
| --- | ---: | ---: |
| 1080p — R6 A2 + E2, original sun | 527,584 ns | 276,016 ns |
| 1080p — previous R6, second sun | 556,784 ns | 547,504 ns |
| 1080p — R6 A2 + E2, second sun | 525,168 ns | 504,432 ns |
| 4K — previous FP16 NRCB, original sun | 3.70 ms | 1.13 ms |
| 4K — R6 A2 + E2, original sun | 1.72 ms | 961,760 ns |
| 4K — R6 A2 + E2, second sun | 1.72 ms | 1.71 ms |

The original-sun 4K comparison reduces the measured interval by **53.5% on Camera 1** and **14.9% on Camera 3**. The second sun raises Camera 3's R6 cost to 1.71 ms, demonstrating that the benefit depends on lighting and scene visibility. There is no matching previous-FP16 second-sun control at 4K.

**Measurement boundary:** 4K values are sums of four separately measured band-process medians, including their GPU launches and barriers. They are not timestamps for a single rendered frame or end-to-end rendering times. Both the previous FP16 NRCB and R6 paths use precomputed NRC anchors; the NRC anchor-generation pass is excluded from this comparison. Single-dispatch 4K and integrated anchor generation were not tested in these campaigns.

### Correctness and quality

Both R6 campaigns passed: 53/53 recorded rows each closed with image, volume and G-buffer data matching the CPU oracle bit for bit. All eight negative controls in each campaign produced the expected differences. Correctness against the selected algorithm's oracle is distinct from image quality against exact shadow traversal.

| 4K, original sun — comparison with exact shadow traversal (CPU-reference quality) | Camera 1 | Camera 3 |
| --- | ---: | ---: |
| PSNR | 61.70 dB | 75.26 dB |
| Differing pixels | 84 | 9 |

Reducing the number of required agreeing anchors from four to two cut the exception list by 74–84% in a CPU-reference study, but increased shadow errors and caused a 0.598 dB quality loss against the designated reference on Camera 1 at 1080p. That change was rejected. The four-anchor rule remains the selected variant. This CPU study was not a new GPU performance test.

[Measurement summary and per-band values (CSV)](data/cube-matrix-r6-5060ti.csv). Campaign identifiers: `SM120-060` and `SM120-061`. These are development results, not a released benchmark feature or general Blackwell qualification. No new scene assets, raw captures or adapted HDR images are distributed with this update.

## Status and limits

**Status: experimental GPU evidence for bounded workloads.** Tests on other scenes, more camera paths, dynamic scenes and subsequent runtime revisions require separate validation. The R6 A2 + E2 experiments are not integrated into a released benchmark package. Final packaging qualification and wider scene/hardware coverage remain open.

**Scene attribution:** Sponza model © 2010 Frank Meinl, Crytek, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), accessed through the Unity Classic Sponza repository. Experimental lighting data and render outputs are adaptations, not the original scene assets. The original report also evaluated measurements with an HDR sky subject to no-derivatives restrictions; adapted images and grids from that HDR source are not distributed here.

[Experiments overview](README.md) · [Benchmark Results](../Benchmark%20Results/README.md)

**Andrew Kapica — GoblinFlash.** AI-assisted development; experiment-specific results do not imply full D3D12 support.
