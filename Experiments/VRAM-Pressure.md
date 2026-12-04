# VRAM Pressure — residency and recovery

<sub>RTX 4060 Ti (Ada) · RTX 5060 Ti (Blackwell) · NVIDIA Open 620.73.04 · 4 December 2026</sub>

> **Findings**
>
> - `UVM_MIGRATE` can return `NV_OK` even when part of a resource remains in system RAM. A later successful migration can also displace a resource migrated earlier in the same request.
> - With VRAM full, a refused migration (`NV_ERR_NO_MEMORY`, `0x51`) can leave a previously accessible GPU virtual address unusable. A subsequent Copy Engine read reproduced Xid 31 on the RTX 5060 Ti.
> - Verifying physical residency, rechecking the entire resource list and rolling attempted migrations back to the CPU (R1) preserved data and GPU access in the recorded pressure scenarios on both GPUs.

## Test environment

| | RTX 4060 Ti | RTX 5060 Ti |
| --- | ---: | ---: |
| Architecture | Ada / SM89 | Blackwell / SM120 |
| Environment | Linux VM | Linux VM |
| OS | Ubuntu 24.04 | EndeavourOS |
| Kernel | 6.8.0-151 | 7.3.6-arch1-2 |
| Driver | 620.73.04 Open | 620.73.04 Open |
| GPU / memory clocks | 2310 / 8751 MHz | 2392 / 14001 MHz |
| Power state during long run | P2 | P0 |
| Resource size | 32 MiB | 32 MiB |
| Execution | Direct RM/UVM and Copy Engine | Direct RM/UVM and Copy Engine |

## Results — 500 rounds per GPU

> **1,000/1,000 rounds · 16,000/16,000 verified readbacks · 1,500 GiB of Copy Engine transfers · zero new Xid errors in the two final long runs.**

| Metric | RTX 4060 Ti | RTX 5060 Ti |
| --- | ---: | ---: |
| Elapsed time (s) | 5,881.224 | 2,161.714 |
| RM heap capacity (B) | 16,776,364,032 | 16,682,450,944 |
| Peak RM heap occupancy | 99.848% | 99.884% |
| Remaining RM heap at allocation refusal (MiB) | 24.375 | 18.5 |
| Rounds passed | 500/500 | 500/500 |
| Full VRAM pressure cycles | 1,500 | 1,500 |
| Additional forced eviction cycles | 1,000 | 1,000 |
| UVM migration calls | 13,000 | 13,000 |
| Copy Engine transfers | 24,000 | 24,000 |
| Verified readback payload (GiB) | 250 | 250 |
| Copy Engine payload (GiB) | 750 | 750 |
| PCIe copy payload (GiB) | 593.8 | 593.8 |
| Local VRAM copy payload (GiB) | 156.2 | 156.2 |
| Per-round validation checks passed | 17,000/17,000 | 17,000/17,000 |
| Explicit timing checks passed | 7,500/7,500 | 7,500/7,500 |
| Incorrect / sentinel / poison words | 0 / 0 / 0 | 0 / 0 / 0 |
| New kernel records / Xid | 0 / 0 | 0 / 0 |
| Process exit code | 0 | 0 |

The reported heap percentage is `(heap capacity − remaining heap) / heap capacity`. Both cards refused further 2 MiB RM allocations at the recorded floor. Each round includes three full-pressure scenarios and two additional eviction cycles. Each verified readback comprises three 32 MiB copies: sentinel upload, resource copy and readback. The 26,000 migration calls cover 812.5 GiB of requested ranges; this is **not** an additional measured transfer volume, because some calls fail or do not move all pages.

## Timings

![VRAM Pressure: RTX 4060 Ti and RTX 5060 Ti, median 32 MiB transfer and migration times](charts/vram-pressure.svg)

| Operation | RTX 4060 Ti (ns) | RTX 5060 Ti (ns) |
| --- | ---: | ---: |
| VRAM copy — median | 646,144 | 548,416 |
| VRAM copy — min / max | 645,632 / 726,720 | 547,360 / 549,984 |
| PCIe copy — median | 5,484,672 | 2,384,480 |
| PCIe copy — min / max | 5,444,608 / 6,011,616 | 2,384,320 / 2,397,984 |
| MakeResident — placed | 11,452,380.5 | 4,985,180.5 |
| Re-promotion — placed | 11,587,612.5 | 4,988,061 |
| MakeResident — 0x51 refusal | 188,608.5 | 60,734 |
| Re-promotion — 0x51 refusal | 264,669.5 | 82,850.5 |
| R1 after refusal — pages already in RAM | 324,155 | 279,459 |
| Rollback group — mixed placement | 3,484,896.5 | 4,215,957.5 |
| Migration returning 0 with eight blocks off GPU | 14,197,178.5 | 7,004,378 |
| Page-level residency check per 32 MiB | 141,386,905 | 63,282,403 |

Copy timings are GPU timestamp intervals; migration timings are host ioctl elapsed times, not end-to-end MakeResident latency. The page-level check is a separate host diagnostic. Different VM hosts, PCIe paths and clock states prevent attributing the timing differences solely to the GPU architecture.

## Residency checks

| Scenario | Expected result | RTX 4060 Ti | RTX 5060 Ti |
| --- | --- | ---: | ---: |
| S1 — silent eviction | Detect eviction and restore local access via both MakeResident and pre-submit | 500/500 | 500/500 |
| S2 — VRAM full | `0x51`, R1, correct PCIe read, later VRAM restore | 500/500 | 500/500 |
| S4 — two resources compete for space | Detect later migration displacing earlier resource; rollback both | 500/500 | 500/500 |
| S5 — 16 MiB room for a 32 MiB resource | Reject incomplete placement; R1 and later full restoration | 500/500 | 500/500 |

> **S4 — list revalidation:** both individual migrations can return success, yet the earlier resource may have been evicted by the later one. Rechecking the entire list detected this in every round. After rollback, both 32 MiB resources had 8,192 CPU pages and zero GPU pages.
>
> **S5 — partial migration:** the raw migration returned `NV_OK` with 4,096 of 8,192 pages in VRAM and 4,096 in RAM on both GPUs in every round. The residency policy rejected the incomplete placement and returned the entire resource to RAM. Full restoration was verified after pressure was released.

The implementation checks 2 MiB blocks rather than relying on a majority-location response for the full allocation. Independent 4 KiB page queries verified successful promotions during these runs. Whole-2-MiB movement was observed in the tested aligned 32 MiB objects; it is not assumed to be a universal hardware guarantee.

### Recovery control — RTX 5060 Ti

Earlier isolated tests reproduced the mapping fault and checked two repairs at full VRAM. The no-repair control and the second repetition of each repair used the same binary and sequence.

| Recovery | Call time, run 1 (ns) | Call time, run 2 (ns) | Outcome |
| --- | ---: | ---: | --- |
| None | — | — | Xid 31; GPU read failed |
| R1: `UVM_MIGRATE` to CPU | 300,504 | 287,108 | 2/2 PASS; 0 new Xid |
| R2: Unset + Set AccessedBy | 1,836,504 | 1,822,998 | 2/2 PASS; 0 new Xid |

R1 was selected. Both repairs restored PCIe access without freeing the pressure allocations. A new pattern written in RAM was verified after restoration to VRAM. R1 costs in the longer campaigns are shown separately in the timing table.

## Memory accounting

| Metric | RTX 4060 Ti | RTX 5060 Ti |
| --- | ---: | ---: |
| RM heap free before campaign (B) | 16,234,643,456 | 16,425,615,360 |
| RM heap free at every round end (B) | 16,198,795,264 | 16,337,338,368 |
| Initial-to-final RM free difference (MiB) | 34.1875 | 84.1875 |
| nvidia-smi used before (MiB) | 517 | 243 |
| nvidia-smi used after (MiB) | 517 | 243 |

No progressive loss of free RM heap was observed across the 500 completed rounds on either card. The initial-to-final heap difference is retained in the table; these results do not prove the absence of all leaks. The Ada VM also showed an unattributed 48 MiB increase during an earlier one-round pilot, before the recorded long campaign.

## Updated build

| Check | RTX 4060 Ti | RTX 5060 Ti |
| --- | ---: | ---: |
| Additional rounds after review fixes | 7/7 | 7/7 |
| Verified readbacks | 112/112 | 112/112 |
| Per-round checks | 238/238 | 238/238 |
| New kernel records | 0 | 0 |

The long campaigns used the identical earlier binary. Following review, the revised build passed 50/50 CPU tests (including seven regressions that fail on the predecessor) and the separate seven-round GPU runs above. The revised build has not yet repeated the 500-round campaign. Final independent review of these corrections remains open; four corrected error paths have not been exercised by the current tests.

## Evidence and scope

[Measurement summary CSV](data/vram-pressure-results.csv) — four run records, clock and memory data, transfer counts, migration timing distributions, and SHA-256 identities of the tested binaries and original result files. The CSV is a derived summary, not the raw captures.

Both long tests used 32 MiB aligned objects, one native probe process and one Copy Engine channel per card. R1 failure was exercised in the CPU model, not reproduced on real hardware. Other resource sizes, concurrent GPU clients, other driver releases and shader execution through a general D3D12 application remain outside this qualification. The work is experimental and not part of benchmark v0.1.9. The measurements do not directly reproduce the proprietary Vulkan UMD VA-remapping sequence.

[Experiments overview](README.md) · [Benchmark Results](../Benchmark%20Results/README.md)
