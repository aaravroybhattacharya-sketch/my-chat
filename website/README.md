# My Chat — Website

A responsive static landing page for the My Chat Windows desktop application.

## Preview locally

Open `index.html` in a browser. Some browsers restrict `fetch()` from `file://`,
so the download CTA may continue to say that the installer is coming soon during
local file preview. This is expected; the availability check works when hosted.

For a local web server, from this folder run:

```bash
python -m http.server 8000
```

Then open http://localhost:8000.

## Publish the Windows installer

The website is ready for hosting, but the compiled Windows installer is not
included because the app project currently contains a Windows build script,
not a precompiled `MyChatSetup.exe`.

1. Build the installer on Windows using the app project's `build_installer_windows.bat`.
2. Copy `dist\MyChatSetup.exe` into this website's `downloads/` folder.
3. Deploy the website. The download button automatically changes to **Download for Windows** when `/downloads/MyChatSetup.exe` is available.

## Publish the website

This is a static site and can be deployed to Netlify, GitHub Pages, Cloudflare Pages,
or any standard static web host. No build command is required.

- When deploying this complete GitHub project to Netlify, leave the Base directory blank. The root `netlify.toml` sets the publish directory to `website`.
- When using Netlify manual drag-and-drop, deploy the contents of this `website` folder. Its `index.html` must be at the top level of the folder being deployed.
- See `NETLIFY_DEPLOY.md` for exact steps.

## Website contents

- `index.html` — page structure, product sections, FAQ and metadata
- `styles.css` — responsive visual design
- `script.js` — mobile navigation and installer availability check
- `assets/my-chat-icon.png` — the My Chat app icon used by the Windows project
- `downloads/` — destination for the compiled installer

## Product accuracy and security note

The page describes only features visible in the current desktop source: local
contact/message persistence, file attachments (5 MiB maximum in the current
build), voice notes, and a Windows desktop installer. It does not claim cloud
backup, cross-device history synchronisation, or end-to-end encryption. The
current app source uses MQTT for message delivery; do not present this build as
suitable for sensitive or confidential communication without a proper security
review and deployment changes.
