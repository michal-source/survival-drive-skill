# summary.json (schema 1)

`~/.local/state/survival-drive/summary.json` on the build machine, rewritten atomically every 60 s by
`sd-summary.timer` (user unit). Read-only consumer contract: fields may be added,
existing fields keep their meaning; a breaking change bumps `schema`.

| Field | Type | Meaning |
|---|---|---|
| `updated` | ISO time | when this file was written (stale if > 5 min old) |
| `state` | string | `downloading` (aria2 active), `working` (job running, e.g. indexing), `paused`, `queued`, `idle` |
| `current_job` | string/null | job id, e.g. `0016-install-zimgit-post-disaster_en-2024-05` |
| `download.percent` / `bytes_done` / `bytes_total` / `speed_bps` / `eta_s` / `file` | | current aria2 download, zeros/null when none |
| `speed_limit_bps` | int | aria2 cap in bytes/s (2,499,584 = 20 Mbit/s); 0 = unlimited |
| `queue.running/queued/paused/failed/done` | int | job counts |
| `paused_reason` | string/null | plain-language reason, e.g. "drive not mounted at …", "not enough free space …" |
| `last_failed` | object/null | `{id, reason, finished}` of the newest failed job |
| `drive.attached` | bool | survival drive mounted |
| `drive.label`, `profile`, `items`, `content_gb`, `free_gb`, `reserve_gb` | | from the drive's marker and manifest |
| `library.have_gb` / `total_gb` / `left_gb` / `percent` | float | whole library: here (installed, downloaded or partly downloaded) / when everything queued is done. `drive.content_gb` is smaller: installed items only |
| `library.installed_items` / `to_come_items` | int | items installed / downloads still queued |
| `library.finish_at` | ISO time/null | estimate at the speed limit, rounded to the hour |
| `library.free_after_gb` | int | free space once everything queued is on the drive |
| `library.now`, `library.next` | string/null, list | current download; next five as `{name, gb, state}` (`downloaded` = only needs its check) |
| `library.index_ready` / `index_total` / `index_now` | | search indexes of installed items; the one being built |
| `attention.count` / `names` | | failed jobs that still matter (no later success; tests not counted) |
| `drive.newest_content` / `oldest_content` | `YYYY-MM` | content versions on the drive |
| `updates.pending` | int | newer versions found by the last `--check` |
| `updates.ready` / `ready_gb` | int / float | of those, past their minimum age: **waiting for the user's approval** |
| `updates.checked` | ISO time | last check |
| `health.verdict` | `PASS`/`FAIL`/null | disk surface test verdict |
| `health.stage` | string | `badblocks running`, `formatting`, `done`, … |
| `health.pending_sectors` / `reallocated` | int | SMART at the last test (−1 = not reported) |
| `verify` | object/null | last `verify.sh`: `{when, mode (quick/full), items, problems}` |

Approving updates stays a deliberate step on the build machine (`update.sh --approve`), not from dashboards.
