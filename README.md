# NovelReel

**English** | [Tiếng Việt](README.vi.md)

**Turn light novels and web novels into narrated, illustrated videos.**

[![Test](https://github.com/QuangTQV/novelreel/actions/workflows/test.yml/badge.svg)](https://github.com/QuangTQV/novelreel/actions/workflows/test.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

NovelReel reads your novel, builds a character sheet, splits the story into scenes and illustrates each one, using the novel's original art as a reference so characters keep their look. It then adds narration, subtitles, slow camera movement and crossfades.

![A project in NovelReel](docs/images/project.jpg)

> The interface is currently in Vietnamese. Narration works in any language your AI and voice support.

## Three modes

| Mode | Narration | Typical length |
| --- | --- | --- |
| **Full** (`full`) | The original text, word for word, or a full translation | About 1 minute per 900 characters |
| **In-depth review** (`deep`) | Retells the story in order, with motives, foreshadowing and commentary | 8 to 25 minutes |
| **Quick review** (`quick`) | The main thread and the best twists | About 2.5 minutes |

In full mode the AI only decides where scenes begin and end. The narration is cut from your file by code, so no sentence is dropped or rewritten.

## How it works

```mermaid
flowchart LR
  A[Novel + art] --> B[Read and summarize]
  B --> C[Character sheet<br>and reference art]
  C --> D[Script and scenes]
  D --> E[Illustrate]
  E --> F[Voice, subtitles, video]
```

You can run everything at once, or stop after any step to check and edit. Finished work is saved, so an interrupted job continues where it stopped.

| Check the characters | Edit every scene |
| --- | --- |
| ![Characters](docs/images/characters.jpg) | ![Scenes](docs/images/scenes.jpg) |

## Install

**Windows:** download the code, extract it and double-click `NovelReel.cmd`. The first start installs everything into that folder, including Python.

**Linux, macOS** (with [uv](https://docs.astral.sh/uv/)):

```bash
git clone https://github.com/QuangTQV/novelreel.git && cd novelreel
uv sync
uv run python -m novelreel web --open
```

**Docker:**

```bash
docker compose up -d   # then open http://127.0.0.1:8777
```

To use Claude Code inside Docker, build with `AI_TOOLS="@anthropic-ai/claude-code" docker compose up -d --build`, then sign in once with `docker compose exec novelreel claude`.

## Set up

You need two things. Both are configured on the **Cài đặt** (Settings) page.

**1. An AI that reads and writes.** The default is [Claude Code](https://claude.com/claude-code) if it is signed in on your computer, with no API key. Other choices for `LLM_CHAIN` include `codex`, `gemini_cli`, `anthropic`, `openai`, `gemini`, `openrouter`, `local` (Ollama, LM Studio) and `chat`, which lets you copy prompts to any chat website by hand.

**2. An image service,** one key only:

| Source | Default model | Cost |
| --- | --- | --- |
| `agnes` | agnes-image-2.5-flash | Advertised as free; check their terms and limits |
| `fal` | FLUX.2 klein 9B | $0.011 per megapixel, reference images included: about $0.03 to $0.05 per picture |
| `gemini` | gemini-nano-banana-3 | See Google's price list |
| `openai` | gpt-image-2 | See OpenAI's price list. Any service with an OpenAI-style image API works by changing `OPENAI_IMAGE_URL` |

One video uses one image service only, because each draws in a different style.

**Without an image service** you can still use the original art for every scene, upload your own pictures, or copy a scene's prompt into any image app and upload the result.

Voices come from Microsoft Edge by default. They are free, but not an official API. OpenAI-style and ElevenLabs voices are also supported. Put `.mp3` files you may use into `assets/music` for background music.

## Use

In the web interface, choose a novel (EPUB, TXT, MD, HTML, DOCX or PDF), add original art and pick a mode. Illustrations inside an EPUB or DOCX are extracted automatically.

From the command line:

```bash
python -m novelreel make novel.epub --mode quick
python -m novelreel make novel.epub --mode full --from 3 --to 3 --art ./art
python -m novelreel make novel.txt --mode deep --minutes 12 --no-draw --art ./art   # original art only
python -m novelreel resume <project>                                              # continue
```

**For consistent characters**
- Name art files after the characters, for example `Alice.jpg`. Otherwise the AI looks at the pictures and matches them itself.
- Check the character sheet before drawing. The reference picture and the description matter most.
- Characters that appear more than once but have no art get a portrait first, which is then used as their reference.

**To control cost**
- The project page shows how many pictures are left to draw, with a price estimate for the default `fal` model.
- Raise `SECONDS_PER_PICTURE` for fewer pictures, or lower `REFERENCES` for cheaper ones on `fal`.
- Full mode starts with one chapter and reviews stop at about one volume, unless you choose more.

Each project produces `video.mp4`, `video.srt`, `thumbnail.jpg` and `description.txt` with chapter timestamps.

## Tested so far

| Part | Status |
| --- | --- |
| Reading, characters, matching art, all three scripts | Run with Claude on one short story of three chapters |
| Voice, subtitles, video | Run on Windows: a 115-second video rendered in 70 seconds on a 4-core i5-1135G7 |
| Web interface | Clicked through in Edge |
| **Image services** | **Only tested against a fake server.** Requests follow each service's documentation, but no real picture has been generated yet |
| Long novels, DOCX and PDF from real books, vertical video, translation | Automated tests only |

AI makes mistakes. Check the script against the novel before you publish.

## Privacy and copyright

- Projects stay in the `data` folder on your computer. The novel's text and small copies of the art go to the AI you choose, scene descriptions and reference art go to the image service, and narration goes to the voice service.
- Use novels and art you have the right to use. Full mode reproduces the entire text, so publishing it needs the author's permission. NovelReel does not download novels from websites.
- Say so when a video uses AI images and voices; platforms may require it. The generated description already mentions it.

## Development

```bash
uv sync --all-groups
uv run python -m pytest
```

| File | Purpose |
| --- | --- |
| [book.py](novelreel/book.py) | Reads novel files, chapters and embedded art |
| [story.py](novelreel/story.py) | Character sheet, scripts and scenes |
| [images.py](novelreel/images.py) | Reference pictures, prompts and image services |
| [tts.py](novelreel/tts.py), [render.py](novelreel/render.py) | Voice, subtitles and video |
| [web.py](novelreel/web.py), [static](novelreel/static) | Interface |

## License

[MIT](LICENSE). Libraries, AI models and voice services have their own terms. The way reference images are sent to Agnes follows [agnes-video-generator](https://github.com/lcy362/agnes-video-generator) (MIT).

The artwork in the screenshots is by [David Revoy](https://www.davidrevoy.com), from [Pepper&Carrot](https://www.peppercarrot.com), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The story shown was written for testing and is not part of the official series.
