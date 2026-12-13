# Creative Practice with AI · Justin Fu

[Public portfolio](https://justin-fu-creative-practice.crookit.chatgpt.site/)

A collection of projects from Justin Fu’s DDA500 semester at Pratt Institute. The portfolio pairs the work with original files and notes about how it was made. Its structure is adapted from the [course portfolio template](https://github.com/languel/portfolio-cpai).

## Project files

| Project | Work | Process |
| --- | --- | --- |
| [01 · Essay](assignments/01-essay/) | [Essay PDF](assignments/01-essay/JustinF_VingeEssay.pdf) · [Original process PDF](assignments/01-essay/JustinF_VingeEssayProcess.pdf) | [Writing notes](assignments/01-essay/PROCESS.md) |
| [02 · Code](assignments/02-code/) | [Abstract Radio source and assets](assignments/02-code/site/) · [Listening room](https://jfux30-gif.github.io/homework/) | [Development](assignments/02-code/PROCESS.md) |
| [03 · Image](assignments/03-image/) | [Ten artworks](assignments/03-image/) · [Prompt record](assignments/03-image/process.webp) | [Image making](assignments/03-image/PROCESS.md) |
| [04 · Video](assignments/04-video/) | [Frutiger Aero trailer](assignments/04-video/Map_FrutigerAero_Trailer.mp4) · [Project sheet](assignments/04-video/process.webp) | [Production](assignments/04-video/PROCESS.md) |
| [05 · World](assignments/05-world/) | [Hyper Roadster on Roblox](https://www.roblox.com/games/127367016698819/Hyper-Roadster-Car-Soccer) · [Project sheet](assignments/05-world/process.webp) | [Game design](assignments/05-world/PROCESS.md) |
| [06 · Final](assignments/06-final/) | [THOMAS Windows ZIP](assignments/06-final/THOMAS.zip) · [Source and setup](assignments/06-final/THOMAS/app/) · [Trailer](assignments/06-final/ThomasAssistant_Trailer.mp4) | [Local AI](assignments/06-final/PROCESS.md) |

[Complete repository ZIP](https://github.com/jfux30-gif/creative-ai-portfolio/archive/refs/heads/main.zip) · [Project downloads](portfolio/deliverables/) · [Full file tree](TREE.md)

## About the work

**Surviving the Singularity** — Justin Fu responds to Vernor Vinge’s account of the technological singularity. The essay considers what becomes of memory, cooperation, and empathy when human intelligence changes.

**Abstract Radio** — Abstract Radio is Jenzi’s listening room. It pairs a personal artist page with three featured songs and a player that accepts YouTube and YouTube Music links.

**Can AI Make Art?** — A loom weaves fragments of memory, a robot shapes light, and a gallery visitor casts a shadow that takes on a life of its own. Across ten images, Justin explores how an artist’s choices and a viewer’s experiences shape the meaning of an AI-generated image.

**Frutiger Aero Map Trailer** — This silent Blender trailer presents a Frutiger Aero environment through camera movement, bright materials, and atmospheric lighting. The map is the subject of the film.

**Hyper Roadster: Car Soccer** — Hyper Roadster brings rocket-powered car soccer to Roblox. Its arenas host 1v1 and 2v2 matches with boosting, drifting, aerial flips, and bot opponents.

**THOMAS** — A Windows desktop assistant that responds to voice and typed requests using local Qwen models. [Download the Windows app](https://justin-fu-creative-practice.crookit.chatgpt.site/assignments/06-final/THOMAS.zip) · [Watch the trailer](https://justin-fu-creative-practice.crookit.chatgpt.site/portfolio/final.html#work)


## Portfolio structure

The [project catalog](projects.json) supplies the gallery text and links. The [Python builder](portfolio/build.py) produces the [gallery](portfolio/index.html), individual pages, project ZIPs, combined semester ZIP and a deployable copy in `dist/`. The [checks](scripts/check_portfolio.py) compare local links, packaged materials and the extracted Windows files. The [Pages workflow](.github/workflows/pages.yml) builds and checks the site before deployment.

Abstract Radio includes the [original site snapshot](https://github.com/jfux30-gif/homework/tree/6cbc34182e16e9594f11293d5a0567555df561ba/site) and its [credits](assignments/02-code/site/CREDITS.md). Music streams from YouTube. Hyper Roadster runs on Roblox, with its presentation and process archived here. THOMAS includes the original Windows distribution and its expanded contents. The installer downloads the models and voice resources separately. The portfolio uses a 720p copy of the THOMAS trailer.
