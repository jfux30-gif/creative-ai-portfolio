# Justin Fu · Creative Practice with AI
[Open the public portfolio](https://justin-fu-creative-practice.crookit.chatgpt.site/).

This is a customized adaptation of the [DDA500 portfolio template](https://github.com/languel/portfolio-cpai). It uses the template’s numbered assignment folders, briefs, Markdown rendering and copy controls, per-project and semester downloads, and original ZIP/link validation script. The design, gallery, media rendering and hosting stage are customized for Justin’s submissions. This repository has its own Git history.

## Edit and build
1. Add approved work to the matching numbered folder under `assignments/`. Keep private material outside those folders. Each file there is included in the ZIP.
2. Keep course requirements in `BRIEF.md`. Record the actual process, AI contributions, and credits in `PROCESS.md`. Update `projects.json` for titles, summaries, and primary links. Update the gallery list in `portfolio/build.py` when replacing media, and the design in `portfolio/styles.css`.
3. Run `python3 portfolio/build.py`, then `python3 scripts/check_portfolio.py` and `python3 check.py`. Python 3.9+ is required. The last command also verifies staged output in dist.
4. Open `index.html` or `portfolio/index.html`, or serve `dist/` with `python3 -m http.server 8000 --directory dist`. Commit the original submissions and generated portfolio pages and ZIPs.
5. GitHub Pages is optional. If enabled with GitHub Actions, the included workflow stages and deploys dist. The public link above is hosted on ChatGPT Sites, which has a separate deployment.

## Project status
Text includes the original essay PDF and process PDF. Separate class discussion notes were not supplied. Code links to Abstract Radio and its source. Image includes ten artworks and the prompt log. Video includes the original 30-second silent trailer and process sheet. World links to the Roblox experience and includes the submitted process sheet. A standalone Roblox export has not been provided. THOMAS is in progress and its ZIP contains documentation only. When ready, add its walkthrough, artist statement, approved archive, stills and instructions, then update the final page and its status.
