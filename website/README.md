# My Chat — Website

A responsive static landing page for the My Chat Windows desktop application.

## Preview locally

Open `index.html` in a browser. The download buttons link directly to the
repository's latest GitHub Release.

For a local web server, from this folder run:

```bash
python -m http.server 8000
```

Then open http://localhost:8000.

## Publish the Windows installer

The Windows build workflow publishes `MyChatSetup.exe` to the repository's
latest GitHub Release. Both download buttons link to that release, so the
installer is downloaded directly without copying it into the website folder.
Run **Build My Chat Windows Installer** from the repository's Actions tab to
build and publish the latest installer.

## Publish the website

This is a static site and can be deployed to Netlify, GitHub Pages, Cloudflare Pages,
or any standard static web host. No build command is required.

- When deploying this complete GitHub project to Netlify, leave the Base directory blank. The root `netlify.toml` sets the publish directory to `website`.
- When using Netlify manual drag-and-drop, deploy the contents of this `website` folder. Its `index.html` must be at the top level of the folder being deployed.
- See `NETLIFY_DEPLOY.md` for exact steps.

## Website contents

- `index.html` — page structure, product sections, FAQ and metadata
- `styles.css` — responsive visual design
- `script.js` — mobile navigation
- `assets/my-chat-icon.png` — the My Chat app icon used by the Windows project
- `downloads/` — reserved for any static download assets

## Product accuracy and security note

The page describes only features visible in the current desktop source: local
contact/message persistence, file attachments (5 MiB maximum in the current
build), voice notes, and a Windows desktop installer. It does not claim cloud
backup, cross-device history synchronisation, or end-to-end encryption. The
current app source uses MQTT for message delivery; do not present this build as
suitable for sensitive or confidential communication without a proper security
review and deployment changes.
