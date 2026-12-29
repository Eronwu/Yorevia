# Yorevia Web (local engineering preview)

This is a browser interface for the on-device Yorevia engine, **not a hosted site**. The active service only listens on `127.0.0.1:4173`. It does not expose a LAN or Internet URL. Choose a folder through the operating system dialog the first time. A later service launch reopens the same vault if its existing files are available. If the drive is missing or the desktop app holds the vault, it does not silently create a replacement. After reconnecting the drive, choose “Reopen last vault”. If the vault moved, select the directory containing vault.json. Avoid opening one vault in both desktop and Web at once.

The user's sources and SQLite data stay on the computer that runs the local service. A VM demo should only use synthetic files. The private Web profile remembers the vault directory, not passwords or cloud tokens. The vault itself is **not encrypted**.

## Linux desktop setup (once)

From a checkout or extracted source bundle in a permanent directory, install Python 3.12, a desktop GUI with Tk, and Node as described in the project README. Prepare the dedicated runtime and build the browser assets once:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci
npm run build
.venv/bin/python scripts/launch_local_web.py --install-linux-shortcut
```

If a bundle already contains `dist/`, the Node steps are optional for running that bundle. Preserve the checkout/installation location and virtual environment so the shortcut remains valid. The shortcut contains no private data or tokens. To opt into starting the service when signing in to the desktop (without opening a browser), add `--autostart` when installing the shortcut. This step is optional and does not need administrator access.

On Linux, if the current Python Tk renders Chinese directory names at zero width, the picker tries the distribution Tk via an isolated `/usr/bin/python3` process. Only the dialog title is passed to it. Folder grants and vault access stay in the local service. Install the distribution's Tk and CJK fonts if names are still missing.

**Daily use:** click **Yorevia Web** in the application menu. It starts the local service if needed and opens `http://127.0.0.1:4173` in your normal browser. With login startup, opening the bookmarked address works directly. No daily terminal command is needed. Closing the tab does not stop the background service. To stop starting it on login, remove the `yorevia-web.desktop` entry under your XDG config directory's `autostart/` folder. Stop the existing process from the system monitor if you need to release the vault before opening it in desktop Yorevia.

To test the service directly on a separate profile, use `python scripts/preview.py --local-web --profile /absolute/path/to/private-profile --port 0 --no-open` and browse the address printed. Never port-forward this profile or reuse a real vault for a development test. The default developer-preview workflow has not been changed.

## First use and story recovery

1. Choose where to store the vault. A new vault uses a YoreviaVault subfolder. To reopen an existing one, choose the folder containing vault.json.
2. Choose a different folder containing original photos, videos or notes. Yorevia indexes subfolders read-only. You can also write without a source. Face grouping requires a separate choice.
3. Type a story and wait for “Draft saved in this vault”. Esc, the close button and clicking outside offer choices to keep, discard or continue. A draft may have a blank title. A finished story needs a title.
4. Reopen the latest draft on the timeline or see all drafts in Stories. Saving the story and removing that draft are a single transaction. Discarding a draft leaves the saved version unchanged.
5. If a different window changed the story, use “Save as a new story” to keep both. If another tab switched vaults, copy any unsaved text before reopening the original vault. Each tab uses the same local service.

Allow time for autosave to finish before stopping the service. A power loss, a full disk or a forced exit during a pending write may lose the most recent edits. Copy unsaved text somewhere safe if a write fails. Drafts live in the unencrypted database, separate from the export snapshot. The offline visual demo and historical desktop build do not provide this Web recovery workflow.

## Choose a period

In Timeline, select **Choose dates**. Pick a single year or pick the two endpoints of an interval. A mouse drag across years also works. For exact dates, use the start and end fields. Both days are included. Apply with **Show memories** or press Escape to leave the selection unchanged.

The preview counts matching items and people. Choosing a period clears the current person pair while keeping text, type and story filters. Companions come from the entire result, with one count per distinct matching photo. **View all** opens a paged, searchable list when more than eight people match. An unknown date is included in all time and in its own filter. The graph carries the selected period and shows dated manual relationships independently of sightings.

## Resume imports and check results

Folder scans commit in batches. Reloading the page reattaches to the running task. After a cancellation or interruption, choose **Resume scan** on the timeline or the source row under **Data & Privacy**. This walks the directory again and skips unchanged size and modification time pairs. Use **Verify all** to hash each file even if those attributes are unchanged. Interrupted full checks restart from the beginning.

The latest **Import report** for each source distinguishes new items, unchanged paths, duplicate content, cloud placeholders and errors. Download placeholders or reconnect the drive before retrying. A cancelled or incomplete walk preserves previous locations. One large decode may delay cancellation.

## Review faces

In People, choose the profile to keep and open **Review faces**. This view covers the entire library for that person. Use the photo icon to check context. Selection is per page of 24. Confirm a group, move selected faces to another person, create a new person, or ignore a false positive. Restoring an ignored face marks it as confirmed. Moving faces alone leaves stories and relationships with the original profile.

**Merge people** previews affected stories, drafts and relationships and warns when both people appear in the same photo. A merge removes any direct relationship between them. **Correction history** keeps up to 20 recent operations across restarts. Undo stops if it could overwrite subsequent edits. Removing biometric records also clears this history.

## Back up and restore a library

1. Let drafts finish saving. Choose **Data & Privacy → Create backup**. The snapshot includes saved stories, drafts, people, relationships, face data, correction history and indexed previews. Select **Include local originals** to copy available local files. Multiple locations are copied separately. Protect cloud originals and offline locations independently.
2. Pick a protected destination outside your vault and sources. Keep the whole `Yorevia-Backup-*` directory. It contains private paths and biometric data and **is not encrypted**. A storybook ZIP cannot restore your library.
3. On the welcome screen or in **Data & Privacy**, choose **Verify and restore a backup**. Select the directory containing `manifest.json`. Review the timestamp and counts, then choose a location to create an independent `Yorevia-Restored-*` directory. Only restore trusted backups. File checksums detect damage but cannot authenticate the sender.
4. Open the new copy when ready. The old vault stays in place. Copied originals are under `Originals/` next to `YoreviaVault/`. For disconnected sources, use **Reconnect originals** and choose the correct folder for a full scan. Check stories, unfinished drafts and photos before retiring any old copy.

## Browse and write in 0.3

- Press `/` outside a form field to focus the current search. Combine year, month, type, story status and text in the timeline. These filters apply to the whole vault. A scan summary can take you to undated items. Correcting a date updates the vault only.
- Open an item and press ← or → to follow the filtered results across pages. Use the filmstrip or swipe at normal size. On a photo, double-click or press `+` to zoom, drag to pan, use `-` to zoom out and `0` to fit. When possible, zoom creates a temporary preview from a verified local original. The thumbnail still works if the drive is offline. Videos show a still when available.
- Choose a person and year in People. The diagram shows up to eight neighbours. The list below or beside it includes the rest for this person and filter. Choose a shared photo count to see the evidence. A recorded relationship is a separate, editable label with optional dates. Dated relationships can appear in a selected year even when there are no matching photos. Removing a label leaves photos, people and stories intact.
- Add multiple items and people to one story. The picker searches beyond the current timeline filters. Check the live preview, then save with Ctrl+Enter or ⌘+Enter. A selection alone can be kept as a draft. The saved-story search covers title, body and linked people.

## Upgrade an existing installation

Save your work, stop the **service** and back up the entire closed vault and the original files separately. Install the new Web assets and Python service together. Rebuild from source if needed, then restart. Opening a v1 vault adds missing tables for drafts, import reports, disconnected sources and corrections, plus query indexes. The first opening may take longer for a large vault. Keep a backup from before the upgrade and avoid older writers on an upgraded vault.

## Platform limits

The Linux shortcut and browser workflow are the target of this preview. The Web server and macOS chooser path are portable source, not an installed or signed macOS application. A macOS click-to-start or sign-in launcher, macOS Keychain carryover, Safari acceptance, Windows shortcuts and existing personal vault/real Baidu account acceptance require separate validation. The preview neither migrates credentials nor uses the cloud computer as a data host.

## Baidu in this preview

An authenticated Baidu session can recursively index supported cloud photos under the selected directory. Scanning requests the listing only; it does not request original files or use a local downloads folder. The timeline requests smaller previews when needed and the detail view requests a larger rendition when available. Both are cached temporarily in memory. Missing or unavailable renditions show a retry/reconnect path; originals are not silently substituted. Dates without evidence remain unknown. This preview does not persist Baidu sign-in, and cannot carry over the desktop app's Keychain session. A simulated provider was used in Cloud QA; production Baidu rendition coverage was not measured.
