# Creative Practice with AI · Justin Fu

[View the public portfolio](https://justin-fu-creative-practice.crookit.chatgpt.site/)

DDA500, Fall 2026. An independent implementation of the six-entry semester structure in [the course template](https://github.com/languel/portfolio-cpai). The coursework and media come from Justin’s submissions. No template example work is included.

## Preview
Open dist/index.html, or run `python3 -m http.server 8000 --directory dist` and visit http://localhost:8000. Python 3.9+ is required to run the build and checks. The deployed site has no package dependencies.

## Update a submission
1. Put only shareable files in the matching folder in dist/assignments. Keep private drafts outside dist and out of version control.
2. Edit the matching row in projects.json. The fields in order are folder, category, title, summary, process, section heading, visitor instructions, and link pairs (label, URL or filename). Update the special gallery/video rendering in build.py when changing those media. Edit dist/style.css for design changes.
3. Run `python3 build.py` and `python3 check.py`. Open the result on desktop and mobile. Check video, external project links and downloads. ZIPs include every file in their respective assignment directory except the generated index.html.
4. Commit source, media, generated pages, and archives. The site's source and prebuilt pages are included together.

## Finish THOMAS
Put approved stills, statement PDF, walkthrough MP4 and distributable project archive in dist/assignments/06-final. Update the final row in projects.json with verified Qwen version, tested tasks, instructions, process and links to the new files. Replace the in-progress label once ready. The builder currently suppresses the automatic materials ZIP for entry 6. Use an explicit link to the project archive. Add image or video elements to build.py if inline previews are wanted. Rebuild, check, and publish.

## Optional GitHub Pages deployment
Push this repository to main, enable GitHub Actions under Settings → Pages, and run Publish semester portfolio from Actions. The workflow builds and deploys dist. The current public website is hosted on ChatGPT Sites. Changes committed here do not automatically update that deployment.
