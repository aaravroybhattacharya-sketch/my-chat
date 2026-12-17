# Deploy My Chat website to Netlify

This website is plain HTML, CSS and JavaScript. It has no build step.

## Option A — Connect the complete GitHub repository

The release project contains the site under `website/`. The root-level
`netlify.toml` configures Netlify to publish that folder automatically.

In Netlify Site configuration > Build & deploy > Build settings, use:

- Base directory: leave blank
- Build command: leave blank
- Publish directory: `website`

If Netlify has a stale or manually overridden publish directory, update it to
`website`, then trigger **Clear cache and deploy site**.

## Option B — Drag and drop the website only

1. Extract `MyChat_Website_Netlify_Ready.zip` on your computer.
2. Open the extracted folder. You should see `index.html`, `styles.css`, and
   `script.js` immediately inside it.
3. Drag that extracted folder (not the outer Windows release-project folder)
   into Netlify's manual deploy area.

## Verify the deployed site

After deployment, open the Netlify URL. The home page should load at `/`.
The following assets should also load:

- `/styles.css`
- `/script.js`
- `/assets/my-chat-icon.png`

The Windows download button remains marked as coming soon until the actual
`MyChatSetup.exe` file is placed at `website/downloads/MyChatSetup.exe` before
redeployment. A missing installer should not prevent the website itself from
loading.
