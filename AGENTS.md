# Portfolio instructions for agents

This repository contains a worked example for Creative Practice with AI. Read [README.md](README.md) for the folder map, build command, and manual editing steps.

## Inventory before building

- Use the source folders and review links the student identifies. Restrict shared review boards to the student's own frames.
- Make one inventory entry per assignment and a separate entry for the final. Record its brief, original files, a proposed public artifact, credits, and any missing or inaccessible material.
- Show the inventory to the student for review before adding their material to the site. Keep private paths, review links, raw exports, and the inventory itself outside the published tree.
- Ask the student for missing reflections and files. Leave an explicit question or note when a needed item is unavailable.

## Adapt the template

- Keep one page per assignment and a distinct final project page. Use each numbered folder in `assignments/` for its `BRIEF.md`, `PROCESS.md`, and approved deliverables. Credit public references and third-party assets. Keep classmates’ work, private files and credentials outside the site and the ZIPs.
- Update `PROJECTS` and related rendering logic in `portfolio/build.py`. Edit styles in `portfolio/styles.css`. The HTML pages and `portfolio/deliverables/` come from the builder.
- Keep links relative and demos runnable from the repository copy. Include accessible cover descriptions and clear playback or interaction instructions.

## Check the result

- Run `python3 portfolio/build.py` and `python3 scripts/check_portfolio.py` from the repository root.
- Preview the gallery and project pages on desktop and phone. Follow a direct project URL, try the relevant demos and videos, and test the Markdown copy controls and ZIP downloads. Check under a repository subpath if the site will be hosted that way.
- Inspect the files included in each archive and report missing material and any checks you could not run. Publish or change sharing only at the student's request.

## Deploy or transfer the site

- For an authorized GitHub Pages deployment, set **Settings → Pages → Source** to **GitHub Actions** and use [the checked-in workflow](.github/workflows/pages.yml). A push to `main` on a Pages-enabled copy deploys automatically if validation passes. Check the run and verify the public URL.
- For another static host, use the staging commands in [Move to another static host](README.md#move-to-another-static-host). Upload the staged files to the student's chosen host and confirm the destination URL, deep links, media, and downloads.
