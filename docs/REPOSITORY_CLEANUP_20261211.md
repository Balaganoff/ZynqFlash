# Repository cleanup — 2026-12-11

## Scope / Объём

The owner requested removal of obsolete repository clutter. Keep `main`, the active `stage16-audio-a2` receiver branch, the tested installer 1.0.1 assets and checksum, source tags, all functional code/tests, NAND recovery/ECC/BBT reports and upstream credits. This task does not rebuild an installer or change target-board software.

Владелец запросил уборку старых и ненужных материалов. Рабочие исходники, восстановление, отчёты о NAND/ECC/BBT и результаты A2/C2 сохранены.

## Superseded branch refs / Завершённые ветки

The original heads are retained as ancestors of the cleanup commit: existing ancestors stay reachable, and divergent obsolete histories are attached as additional parents without importing their old file trees. The active A2/C2 branch stays separate.

Перед удалением указателей исходная история сохранена в Git. Дополнительные родители коммита сохраняют расходившиеся старые ветки без подмены текущих файлов main.

| Former branch / Прежняя ветка | Preserved head / Сохранённый коммит |
| --- | --- |
| `docs/c2-checkpoint-20261207` | [`f2af69d`](https://github.com/Balaganoff/ZynqFlash/commit/f2af69d7c906d89eb1bf700da003281b833aab3b) |
| `feature/stage14-zynqflash-0.3` | [`40d4907`](https://github.com/Balaganoff/ZynqFlash/commit/40d4907260b6a0e4b6d2d5fc68b4ad0d7a7a194a) |
| `feature/stage15-factory-installer` | [`0d6a567`](https://github.com/Balaganoff/ZynqFlash/commit/0d6a5671dcdc6df8affe32fdb4f3031d11262a55) |
| `feature/xc7010-v1.3-hardware` | [`faa6bbf`](https://github.com/Balaganoff/ZynqFlash/commit/faa6bbf320c6aace741474cb46758a9b4a66936b) |
| `fix/rx-startup-external-clock` | [`940e450`](https://github.com/Balaganoff/ZynqFlash/commit/940e450c93b895016c53a4e9f7de1b66f931aacd) |
| `installer-1.0` | [`0e72b64`](https://github.com/Balaganoff/ZynqFlash/commit/0e72b64ffefdfc3b44982736aa5634070142b3d3) |
| `stage16-universal-platform` | [`077dedf`](https://github.com/Balaganoff/ZynqFlash/commit/077dedf396e1b11ca59b7e7ed8044ad3e6c2fdbb) |
| `stage17-hardware-sdr` | [`975a018`](https://github.com/Balaganoff/ZynqFlash/commit/975a018f06e70c714a6201212689207db68f237e) |

## Files and automation / Файлы и автоматизация

- Remove outdated duplicate top-level summaries `DEVICE.md` and `REPORT.md`, the old forum draft and obsolete release-note copies for 0.1.0, 0.3.0 and 1.0.0. Their versions remain in Git history and source tags.
- Replace the misleading 0.1.0 project-status page with current installer, A2/C2 and MAC status. Add a documentation index and repair the hardware-documentation reference.
- Remove the completed one-off publishing workflow. Retain the packaging helper for reproducing the tested release archive.
- Retain offline CI plus manual SD/SDR build workflows. Ignore documentation-only pushes in CI, cancel superseded CI runs on the same ref and retain new temporary artifacts for seven days.

Удалены устаревшие сводки и одноразовая публикация. Инженерные отчёты и исходники сборки/восстановления сохранены. Новая сборка прошивки не запускается.

## Releases and Actions / Релизы и Actions

Removed superseded release listings `v1.0.0` and `v0.3.0`, retaining their Git tags, and keeps corrected `v1.0.1` as the current download. Its existing image and SHA256SUMS asset IDs and sizes were verified unchanged.

From the snapshot of 105 completed workflow runs, retained the latest pre-cleanup successful main CI, tested-image publication, latest SD build, latest build containing Minimal Linux, and latest SDR source build. New verification runs are outside the deletion snapshot. Recorded run IDs, commit SHAs and completed status were checked before deletion.

Verified removal / Подтверждённое удаление: 8 branch refs; 2 old release listings; 100 old runs; 120 old artifacts (896,065,826 bytes), including artifacts removed with their runs. The replaced 1.0.0 image and checksum accounted for another 810,324,977 bytes. Eight recent build artifacts were retained. All source tags and former branch histories remain reachable. Closed the obsolete draft PR #2. Removed the temporary maintenance workflow, script and plan after use.

## Validation / Проверка

The offline CI suite passed: 99 tests, one skipped. GitHub CI passed on the cleaned source tree. No installer image or target-board software was rebuilt or changed. The first maintenance attempt stopped on artifacts whose deleted run was returned as `null`; the continuation checked frozen artifact IDs, names, sizes and absent parent runs before removing them.

## Pending work / Дальнейшие задачи

Automatic persistent unique MAC provisioning, inclusion of A2/C2 in a newly built installer, C2 cold-boot checks and investigation of the first WebSocket closure remain separate tasks. See [current status](PROJECT_STATUS.md) and [receiver handoff](https://github.com/Balaganoff/ZynqFlash/blob/stage16-audio-a2/reports/RECEIVER_C_HANDOFF.md).
