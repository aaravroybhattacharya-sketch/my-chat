# My Chat — Windows release project

This bundle contains the desktop application source, Windows installer configuration, a GitHub Actions Windows build, focused persistence tests, and the marketing website.

## What the Windows installer does

The compiled installer is named `MyChatSetup.exe`. It installs **My Chat** for the current Windows user, creates a Desktop shortcut and a Start Menu shortcut, registers an uninstaller in Windows Installed Apps, and preserves the user's chat data when the application is uninstalled.

## Build the actual Windows installer with GitHub Actions

This route uses a Windows build runner, so you do not need to install Python or Inno Setup on your own PC.

1. Create a new GitHub repository, for example `my-chat`.
2. Upload the **contents of this project folder** to the repository root. The `.github/workflows/build-windows-installer.yml` file must remain in the `.github/workflows/` folder.
3. Open the repository's **Actions** tab and select **Build My Chat Windows Installer**.
4. Click **Run workflow** and run it on the `main` branch.
5. When the run completes successfully, download the **MyChatSetup.exe** installer from the repository's latest GitHub Release. The workflow also stores a temporary build artifact named **MyChatSetup-Windows-x64**.

The website's **Download for Windows** buttons link directly to the latest GitHub Release. A manual workflow run publishes or updates that release; pushing a version tag such as `v1.1.0` also creates a versioned release with the installer attached.

## Build locally on Windows instead

Requirements: Windows 10/11 64-bit, Python 3.12 64-bit with the Python Launcher, and Inno Setup 6.

1. Open the `app` folder on Windows.
2. Double-click `build_installer_windows.bat`.
3. The finished installer is `app\\dist\\MyChatSetup.exe`.

The installer creates a Desktop shortcut and a Start Menu shortcut automatically.

## Run persistence tests

From the `app` folder:

```bash
python -m pip install -r requirements.txt pytest
python -m pytest tests -q
```

## Website

The static marketing website is in `website/`. The root `netlify.toml` sets Netlify's publish directory to `website`, which prevents a root-level Page not Found error when deploying this complete repository. Leave Netlify's Base directory and Build command blank. For manual drag-and-drop deployment, use the separate website-only ZIP and deploy the extracted folder with `index.html` at its top level. See `website/NETLIFY_DEPLOY.md`.

The website's download buttons use the latest GitHub Release URL, so no installer copy in `website/downloads/` or website redeployment is needed when publishing a new build.

## Data location

The desktop app stores profile data, contacts, message history and attachments under `%APPDATA%\\MyChat`. Uninstalling My Chat does not delete this folder. Existing data from `%APPDATA%\\RobloxChatHub` is migrated when possible.

## Important release status

This source bundle and its build workflow are prepared here, but the Windows installer itself is **not yet compiled**. The actual `MyChatSetup.exe` is produced by running the Windows build workflow or the local Windows build script. The Linux environment used to prepare this bundle cannot compile or execute a native Windows installer.

## Messaging and security note

The application currently uses the public HiveMQ MQTT broker and an existing topic naming scheme. Do not use this build for confidential information. A production release should use a controlled broker, authenticated accounts, TLS, access control, and a security review.
