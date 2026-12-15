# AGENTS.md — Native DX12 Linux

Instructions for contributors and AI coding agents.

## 1. Project scope

Native DX12 Linux is an experimental native Linux implementation of a Direct3D 12 subset without Vulkan/VKD3D runtime translation.

A SPIR-V conversion step does not imply the use of a Vulkan runtime. Do not claim full D3D12 compatibility, game support or performance improvements without supporting evidence.

## 2. Contribution rules

- Read the relevant source code and documentation before making changes.
- Keep changes focused and preserve unrelated work.
- Discuss major architectural changes and new hardware support before implementation.
- Do not silently change dependencies, source pins, test expectations or historical results.
- Do not manually edit generated benchmark reports. Use the existing reporting tools.
- Keep commit messages short. Explain why the change was needed, not what changed.
- Keep public documentation in English.
- Explain the purpose, scope, verification and limitations of each pull request.

## 3. Testing and evidence

- Run relevant tests and report actual results, including failures and untested cases.
- CPU tests, successful builds and simulations do not prove GPU execution.
- GPU claims require actual execution, confirmed completion and verified output.
- Identify the tested hardware, driver and software versions.
- Do not generalize results across GPU models or vendors.

Run CPU tests with `python3 -I -B tests/run_cpu.py`.

See [Build and CPU validation](docs/validation.md) and [Tests](tests/README.md) for additional instructions.

## 4. AI assistance and attribution

- AI-assisted development is welcome. Disclose its use in the pull request description.
- Contributors remain responsible for understanding and validating their submissions.
- Agents must obtain explicit human authorization for each operation and target before staging, committing, pushing, creating or merging pull requests, creating releases or changing branches.
- Do not run unauthorized hardware tests, install system packages or incur costs.
- Do not add AI attribution trailers such as `Assisted-by:`, `Co-authored-by:` or `Co-developed-by:` to commits.
- Preserve legitimate human attribution, copyright notices and third-party licenses.
- Do not publish credentials, private logs, personal data or private development records.

## 5. Review and acceptance

- Changes must be reviewed in their final version before acceptance.
- GPL-3.0-or-later applies to approved project-owned material. Third-party licenses remain intact.
- Throughout this document, "maintainer" refers to the project maintainer (GoblinFlash).
- Only the maintainer can authorize upstream acceptance, merging and release.
- Passing tests, review approval or AI recommendations do not grant that authority.
