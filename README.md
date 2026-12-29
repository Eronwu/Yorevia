<div align="center">

# Yorevia

**A private atlas of your life.**

English · [简体中文](README.zh-CN.md)

</div>

![Yorevia life timeline with fictional example data](docs/screenshots/timeline-demo.png)

## Start with the memories you already have

Choose a folder of photos, videos, or text files and build a life timeline without moving your originals or starting from a blank journal. See who appears together in your photos, name people yourself, and add a story when a memory comes back. Yorevia won’t infer real relationships or decide that someone has left your life.

- **Timeline** — Filter the entire vault by year, month, media type, story status or text. Choose newest or oldest first. Undated items stay together at the end.
- **[Photo viewer](docs/screenshots/viewer-demo.png)** — Follow the filtered list with arrow keys, swipe or the filmstrip. Zoom and pan, correct a date or start a story from the current item.
- **[People](docs/screenshots/people-demo.png)** — Choose a person, switch between shared photos and recorded relationships, and open the exact photos two people share. Local face grouping requires opt-in.
- **[Story editor](docs/screenshots/editor-demo.png)** — Attach multiple memories and people, preview the story and resume local drafts. Search saved stories by title, text or person.
- **Portable copies** — Export Markdown, JSON, thumbnails and an offline HTML storybook. Drafts stay in the active vault.

The [0.2 Web validation report](docs/WEB-VALIDATION-0.2.0.md) records the test environment, synthetic benchmarks and remaining device checks.

## Run Yorevia in your browser

Yorevia is a **local web app**, not a website hosting your data. A small Python service runs on your computer at `http://127.0.0.1:4173`. Open that address in your browser, choose a local vault once, and Yorevia reopens it when the service restarts. Do not expose or port-forward the listener.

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

## Updating to 0.2.0-alpha.1

Save your work, stop the previous local service and back up the closed vault before updating. Closing a tab leaves the service running. Load the matching frontend and engine together, then restart the service. Opening a v1 vault adds query indexes and any missing draft tables. The [Web guide](docs/LOCAL-WEB.md) covers first use, recovery and what happens if two tabs edit the same story.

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

The local SQLite database is authoritative; portable exports are readable snapshots, not restorable full backups. Keep active vaults on a local disk and back up only after closing the application. The vault is **not encrypted**. All source media, names, face vectors and written stories remain sensitive. A missing person in later photos is not evidence that a relationship ended.

The supplied single-file visual demo uses fictional data and original illustrations. It cannot import files or use the local service.

Source licence: Apache-2.0. Third-party model/runtime/codec licences are separate; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
