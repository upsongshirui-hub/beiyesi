---
name: jinke-engineering
description: Analyze, change, review and verify the Jinke teaching platform using its feature maps, isolated fixtures and evidence-producing CLI. Applies to Jinke code work, not to ordinary teaching content requests.
---

# Jinke engineering

Locate the checkout containing `tools/jinke_verify.py`. The current local installation is `D:/智能教学平台-原版-20261021/智能教学平台`; do not assume the chat's working directory is the application checkout. Use its existing `.venv/Scripts/python.exe` on Windows, `.venv/bin/python` on Unix.

## Select the work

Read `docs/jinke-engineering/features/README.md` and only the maps related to the task. Use `doctor`, then `plan --files <repository-relative paths>` or `plan --feature <id>`. The five IDs are `textbook-confirmation`, `word-authoring`, `course-preview`, `narration-publication`, `student-analytics`.

For investigation, answer from code and observed behavior without changing it. For a bug, reproduce the reported trigger and test the causal explanation before fixing. For a feature, define user actions, visible outcomes and the boundaries that must stay unchanged before implementation. For performance work, record the original timings/tool counts and compare the same workload after the change; fake providers cannot establish real DSH speed or output quality.

## Modify and verify

Use the smallest patch satisfying the user's task. Delegate independent inspection or review when useful; do not make multiple workers edit the same files. Avoid side effects in `backend/data`, `.env`, media, real lesson snapshots or the existing server during development checks. Respect explicit task authorization if the user requests those operations.

Run `tools/jinke_verify.py run --feature <id> --layer unit|api|browser --output <fresh-directory>` with the checkout's Python. Use repeatable `--feature` for cross-feature work. `--layer all` requests all three layers; unavailable layers fail and must not be described as passes. Run affected checks once, then repeat only those impacted by further changes or an unresolved failure. UI work also needs the mapped browser path and screenshot inspection. Browser screenshots in these fixtures prove only their documented coverage, not every production journey or font/visual parity with a supplied screenshot.

Use `scope --base <task-start-commit> --allow <authorized-glob>` (repeat `--allow`) to find unrelated source edits. Keep runtime data outside Git; a source revert does not restore or migrate business data. Before declaring completion, inspect the diff, source integrity report, actual user-visible outcome and any independent review findings. Correct proven issues, then rerun the relevant checks.

If the checkout is already dirty, record its initial paths/diff: `scope` also includes those earlier edits and cannot assign them to a task. Preserve them and compare with the initial state; do not reset or commit unrelated work to satisfy a check. On Windows, set `PYTHONUTF8=1` and PowerShell console output to UTF-8 when piping Chinese reports to files.

## Evidence and maintenance

Each run writes `report.json`, command logs, source hashes and a diff; browser runs keep screenshots and their own reports. Evidence survives temporary instance cleanup. Report what changed, what actually passed, and any unverified provider or live-system behavior. Do not equate synthetic playback/Worker checks with real TTS, MP4 generation or Pyodide execution.

When a behavior or route changes, update the corresponding map and `tools/verification/manifest.json` in the same task. Add a journey only after running it. See `docs/jinke-engineering/README.md` for operational commands and `docs/jinke-engineering/UPSTREAM.md` for the pstack adaptation boundary. No blanket all-model review, automatic publishing or autonomous merge is required by this skill.
