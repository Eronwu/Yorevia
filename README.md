<div align="center">

# Yorevia

**A private atlas of your life.**

English · [简体中文](README.zh-CN.md)

</div>

![Yorevia life timeline with fictional example data](docs/screenshots/timeline-demo.png)

## Start with the memories you already have

Choose a folder of photos, videos, or text files and build a life timeline without moving your originals or starting from a blank journal. See who appears together in your photos, name people yourself, and add a story when a memory comes back. Yorevia won’t infer real relationships or decide that someone has left your life.

- **[Time range](docs/screenshots/period-demo.png)** — Pick two years or enter exact dates. The timeline shows the people who appear in matching photos. Search across all companions, including those beyond the first eight.
- **[Imports](docs/screenshots/import-demo.png)** — Scan folders in batches. Reopen a running job, resume after cancellation, or recheck every file. Inspect duplicates, placeholders and failures in the import report.
- **[Photo viewer](docs/screenshots/viewer-demo.png)** — Follow the filtered list with arrow keys, swipe or the filmstrip. Zoom and pan, correct a date or start a story.
- **[People](docs/screenshots/people-demo.png)** — Explore shared photos and recorded relationships. Opt into local face grouping, [review faces](docs/screenshots/review-demo.png) in batches and check the impact of a merge. Up to 20 recent corrections can be undone when the affected records remain unchanged.
- **[Stories](docs/screenshots/editor-demo.png)** — Attach multiple memories and people, preview the story and resume local drafts. Export Markdown, JSON, thumbnails and an offline HTML storybook.
- **[Backup and recovery](docs/screenshots/backup-demo.png)** — Take a local snapshot while the vault is open, optionally with available local originals. Verify the backup and restore to a fresh folder, even on a fresh profile.

The [0.3 Web validation report](docs/WEB-VALIDATION-0.3.0.md) records the test environment, synthetic benchmarks and remaining device checks.

## Run Yorevia in your browser

Yorevia is a **local web app**. Your files stay on the computer running it. A small Python service runs on your computer at `http://127.0.0.1:4173`. Open that address in your browser, choose a local vault once, and Yorevia reopens it when the service restarts. Do not expose or port-forward the listener.

With Python 3.12 and Node.js 22 installed:

```sh
python -m venv .venv
# macOS / Linux: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm ci
npm run build
python scripts/launch_local_web.py
```

On Linux, the [local Web guide](docs/LOCAL-WEB.md) explains how to add a clickable application shortcut and optional login startup. macOS and Windows use the local browser workflow from source; the project is no longer producing standalone Mac or Windows installers. Historical desktop code and [test records](docs/NATIVE-VALIDATION-2026-11-15.md) are retained for reference, not as current release instructions.

Optional **Baidu Netdisk** indexes supported cloud photos recursively under a selected folder and fetches previews only as needed, without bulk-downloading originals. This preview does not persist your Baidu sign-in. Real provider acceptance is separate from simulated test results.

## Updating to 0.3.0-alpha.1

Save your work, stop the previous local service and back up the closed vault before updating. Closing a tab leaves the service running. Load the matching frontend and engine together, then restart the service. Opening a v1 vault adds the missing tables for import reports, disconnected sources, drafts and correction history, plus query indexes. Keep the old copy until you have checked the upgrade. The [Web guide](docs/LOCAL-WEB.md) covers first use, recovery and what happens if two tabs edit the same story.

## Develop

```sh
python -m pip install -r requirements-dev.txt
npm ci
npm run check
npm run build
npm test
python -m pytest -q
```

The [architecture notes](docs/ARCHITECTURE.md) describe the TypeScript browser UI and local Python/SQLite data model. To prepare optional face-analysis models explicitly, run `python scripts/fetch_models.py`. It verifies fixed upstream digests and keeps model licences. Face analysis is opt-in and runs locally.

## Ownership and limitations

The active vault and backups are **unencrypted**. Protect the storage device and keep active vaults on a local disk. Use the in-app backup tool to capture a running vault, including saved drafts and face data. Local originals are opt-in. Offline files and cloud originals need their own backups. Restoring a vault-only backup requires reconnecting the source folders before accessing originals. The storybook ZIP is for reading and sharing. It omits drafts, originals and face vectors.

The supplied single-file visual demo uses fictional data and original illustrations. It cannot import files or use the local service.

Source is licensed under Apache-2.0. For model, runtime and codec licences, see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
