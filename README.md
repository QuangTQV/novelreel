# NovelReel

**English** | [Tiếng Việt](README.vi.md)

**Turn light novels, web novels and manga into narrated videos, and films or anime into review videos.**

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

## Manga, webtoons and comics

Choose a CBZ, ZIP, PDF or EPUB (or a folder, from the command line) and NovelReel makes the video from **the comic's own panels**. Nothing is drawn, so no image service is needed.

1. Pages are cut into panels in reading order: right to left, left to right, or top to bottom for webtoons. A small detection model finds the panels and the people in them (132 MB, downloaded once, runs on the CPU); gutters are the fallback, and `PANEL_MODEL=0` uses gutters only. Two-page spreads are read one page at a time, and webtoon panels broken across files are joined again.
2. The AI looks at every page, records who does and says what in each panel, translates the dialogue if needed, and skips ads and credit pages. Panels it misses are asked for again, and any that stay unread are listed for you. It then looks over each chapter once more to merge a character recorded under two names.
3. It writes the narration and picks the panels to show. You can change both for every scene, and set the most panels to use per chapter.
4. Each panel appears when the voice reaches the words that go with it. Tall panels scroll, wide panels pan and the rest zoom slowly towards the main character. Tense scenes cut, others dissolve, and a new chapter fades in slowly.

**Full** retells the story panel by panel, **in-depth review** adds commentary and **quick review** keeps the main thread. Each folder inside a CBZ or ZIP becomes a chapter. The reading AI must accept pictures. CBR files need converting to CBZ first.

```bash
python -m novelreel make manga.cbz --mode deep
python -m novelreel make webtoon.pdf --manga --direction down --vertical
```

Forms of address are kept for each pair of characters and can change from a given chapter. Edit them under **Nhân vật** (characters), one line per direction: `12: Nam -> Lan: anh / em`. This works for novels too.

NovelReel does not download comics from websites. Showing many panels can lead to copyright claims even in a review, so use comics you have the right to use.

## Films and anime

Choose an MP4, MKV, MOV, WEBM or AVI file and NovelReel makes an in-depth or quick review from **short clips of the film itself**. There is no full mode: it does not play the film back.

1. The film is split into shots. Dialogue comes from the subtitle file you add (SRT, ASS, VTT), then from text subtitles inside the video, and only then from speech recognition on your computer (about 2 GB, installed the first time it is needed).
2. The AI looks at one frame per shot next to the dialogue, records who does and says what, and skips logos and credits.
3. It writes the commentary, picks the shots to show and chooses a few original lines worth hearing. You can edit all three in every scene.
4. Each shot appears when the voice reaches it. No clip runs longer than 7 seconds without a cut. The film's own sound stays low under the narration (`FILM_SOUND`, 15% by default, 0 turns it off) and returns to full level for the chosen lines, with translated subtitles.

By default a review takes at most 40% of the film's length in depth, 20% for a quick one. For a series, choose the previous episode under **Tiếp theo của** (continues) to keep characters, forms of address and the story so far.

```bash
python -m novelreel make film.mkv --mode deep
python -m novelreel make episode2.mp4 --mode quick --subs episode2.srt --after PROJECT_KEY
```

**Copyright.** Platforms match picture and sound automatically, so a review can still be blocked or lose its revenue. Your own commentary helps in a dispute but guarantees nothing. NovelReel does not download films and has no tricks to avoid detection.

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
| `fal` | FLUX.2 klein 9B | $0.011 per megapixel, reference images included: about $0.03 to $0.05 per picture. Set `FAL_MODEL` to `blackforestlabs/flux-3/klein` for about $0.011 |
| `gemini` | gemini-nano-banana-3 | See Google's price list |
| `cloudflare` | FLUX.2 klein 4B on Workers AI | About 45-65 free pictures a day (10,000 neurons). See below |
| `kaggle` | FLUX.2 klein 4B on Kaggle's GPUs | Free, personal and non-commercial use only. See below |
| `local` | Your own server with an OpenAI-style image API | Free, needs a capable machine |
| `openai` | gpt-image-2 | See OpenAI's price list. Any service with an OpenAI-style image API works by changing `OPENAI_IMAGE_URL` |

One video uses one image service only, because each draws in a different style.

### Free pictures from Cloudflare, the easiest choice for a weak computer

1. Create an account at [dash.cloudflare.com](https://dash.cloudflare.com), open **Workers AI** and choose **REST API**.
2. Create a Workers AI token, copy your **Account ID**, and paste both into **Cài đặt** (Settings).
3. Choose `cloudflare` as the image source and draw as usual.

The upper figure comes from the [price list](https://developers.cloudflare.com/workers-ai/platform/pricing/), for 1536x864 pictures with three references. When the allowance runs out, draw again the next day to continue. Character sheets and redrawn pictures count too. Cloudflare only accepts references smaller than 512x512, so small character details may suffer. Its filter sometimes blocks a harmless scene; NovelReel then rewords the scene and tries once more.

### Drawing on Google Colab by hand

On the project page, open **Vẽ bằng Google Colab**, download the notebook, upload it to [Colab](https://colab.research.google.com), choose a T4 GPU and press **Run all**. Then add the resulting `novelreel-colab.zip` on the project page. NovelReel does not control Colab for you because the [free tier forbids it](https://research.google.com/colaboratory/faq.html).

### Drawing on Kaggle's GPUs, even from a weak computer

1. Create a [Kaggle](https://www.kaggle.com) account and verify your phone number.
2. Create a token at [kaggle.com/settings/api](https://www.kaggle.com/settings/api) and paste it into **Kaggle: token** in **Cài đặt** (Settings).
3. Choose `kaggle` as the image source, save, then draw as usual.

NovelReel sends the whole batch to a **private** notebook, waits, downloads the pictures, then deletes the notebook and the uploaded data. If you close it halfway, drawing again picks up the same batch.

- **Personal, non-commercial use only** under [Kaggle's terms](https://www.kaggle.com/terms). Use another source for videos you monetize.
- Every batch waits for a machine to start and a model to download, so draw the whole video at once. Redrawing single pictures is slow.
- Kaggle limits GPU hours per week; your account page shows what is left.

**Without an image service** you can still use the original art for every scene, upload your own pictures, or copy a scene's prompt into any image app and upload the result.

### Voices

| Source | Vietnamese voices | Notes |
| --- | --- | --- |
| `edge` (default) | 2 | Free, but not an official API |
| `google` | 30 Chirp 3 HD voices | Needs a Google Cloud key. 1 million characters a month free, then $30 per million |
| `vieneu` | 25, from three regions | [VieNeu-TTS](https://github.com/pnnbao97/VieNeu-TTS) on your computer, see below |
| `openai`, `elevenlabs` | Multilingual | Paid |

**VieNeu:** press **Cài giọng VieNeu** (install the VieNeu voices) in Settings, then set the voice source to `vieneu`. NovelReel installs it in its own environment under `data/vieneu`, starts it when a voice is needed and closes it before rendering to free memory. The first start also downloads the voice model. To use a VieNeu server on another machine, set `VIENEU_URL`.

If a name is mispronounced, write `Kirito = Ki ri tô` under **Cách đọc tên riêng** (how to say names). The voice follows it and the subtitles keep the original name.

**Music and ambience.** NovelReel generates soft music that follows the mood of each scene, plus rain, wind and fire sounds, so there is nothing to license. To use your own music, put `.mp3` files you may use into `assets/music`. `MUSIC=0` and `NATURE_SOUNDS=0` turn them off.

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
- Before the scenes, each main character gets a full-body sheet based on the original art. Press **3a** on the project page to draw only the sheets, then approve or redraw them. `CHARACTER_SHEETS=0` skips this step.
- After drawing, the AI inspects every picture for extra people, mixed-up characters or stray text, compares them with each character's reference or, without one, the written description, and redraws the bad ones up to twice. What still looks wrong is flagged for you. On Kaggle it only flags. `PICTURE_CHECK=0` turns this off.
- Before rendering, the AI also marks where the faces are, so close views keep heads in frame, and picks the picture for the thumbnail.
- When a character changes clothes, gets hurt or grows up, the sheet records it by chapter, for example `12: school uniform`. The AI fills this in while reading and you can edit it.
- When someone new appears later in the story, the AI goes back to the original art to look for them.
- Group art is cut into one reference per person, so the model does not mix up faces.

**For reviews that are accurate and your own**
- Every review scene records the passage it is based on. The AI then checks it again: errors proven by a quote are corrected, and doubtful ones are highlighted for you.
- In-depth reviews also list turning points that may have been left out.
- Write your thoughts under **Nhận xét của bạn** (your commentary) and the AI works them into the video. You also choose whether the ending is revealed.

**To control cost**
- The project page shows how many pictures are left to draw, with a price estimate for the default `fal` model.
- Raise `SECONDS_PER_PICTURE` for fewer pictures, or lower `REFERENCES` for cheaper ones on `fal`.
- Full mode starts with one chapter and reviews stop at about one volume, unless you choose more.

**Several videos about one story**
- When a video's script is done, press **Làm video tiếp theo** (make the next video) to continue with the following chapters. It starts from the previous video's characters, forms of address, places, character art, drawing style and voice, plus a short record of the story so far, which you can read and edit.
- If the next volume is a separate file, choose the earlier video under **Tiếp theo của** (continues) when you create the project.
- Corrections to names, looks, forms of address, places, drawing style and pronunciations reach every video of the series. Whatever you changed separately in one video stays. Scripts already written only get the new names, so a video that is already rendered must be rendered again.

```bash
python -m novelreel next PROJECT_KEY --to 20
python -m novelreel make volume2.epub --after PROJECT_KEY
```

**When the image service runs out for the day**, NovelReel moves to the next source in `IMAGE_FALLBACK` that has a key. By default only free ones are listed, so it never spends money on its own. If none is left, **Làm hết các bước** (do every step) borrows original art, finishes the video and marks the scenes to redraw later.

**When the image service refuses a scene**, NovelReel describes it more gently and tries once more, then borrows a suitable piece of original art and says so on that scene.

**Short clips from a long video**
- Press **Cắt video ngắn** (cut short videos) once the script is done. The AI picks one to three gripping stretches, writes an opening line that says who is in trouble, checks that line against the story so it does not mislead, and renders each as a vertical video under a minute.

```bash
python -m novelreel shorts PROJECT_KEY
```

Each project produces `video.mp4`, `video.srt`, `thumbnail.jpg` and `description.txt` with chapter timestamps.

**Before you post**
- The AI writes three titles, an introduction, hashtags and a question to pin. Each title must point to the scene that backs it up. Copy them from **Để đăng** (to post), or press **Viết lại** (rewrite).
- The finished video is checked for silent or broken narration, lines read far too fast or slow, black or frozen pictures and wrong length. Each finding links to its moment in the video. Nothing is blocked: you decide.
- Short videos light up each word as it is read. Set `SUBTITLE_WORDS` to `all` for every video or `0` to turn it off.

## Tested so far

| Part | Status |
| --- | --- |
| Reading, characters, matching art, all three scripts | Run with Claude on one short story of three chapters |
| Scripts based on the original text, and the check against it | Run with Claude on the same short story, and as a quick review of a whole novel, *The Wonderful Wizard of Oz* (24 chapters, 80 pictures) |
| Depth, close views, rain, snow, petals, embers | Rendered on real art and checked frame by frame |
| Drawing on Kaggle | Run on the real Kaggle: 5 landscape scenes in 15.6 minutes including start-up, about 2 minutes per picture on each of the two T4 GPUs. A faster number format was then added: 6 character sheets took about 5 minutes once a machine was free |
| Cloudflare | Run with a real account: 6 character sheets in 9 seconds and 22 scenes in 31 seconds |
| AI picture check | Run on those 22 pictures: it flagged 11, and 5 were still flagged after one redraw. Four of those scenes needed a simpler description written by hand |
| Colab notebook | Automated tests only |
| Generated music and ambience | Levels measured, not judged by ear |
| VieNeu voices | Run on the same i5-1135G7 without a GPU: about 0.6 seconds of work per second of speech. Not judged by ear |
| Google voices | Tested with a fake server only |
| Manga | Run with Claude on two episodes of the open webcomic Pepper&Carrot (16 pages, 64 panels, left to right): panels, speakers and credit pages were read correctly, and an in-depth review of just under 4 minutes took 11 minutes, more than half of it waiting for the free voice and rendering. Then on 26 black-and-white, right-to-left pages of *Give My Regards to Black Jack* by SHUHO SATO: 131 panels read with none missed, and a review of just under 4 minutes took under 10 minutes |
| Finding panels | On 40 pages of that manga, the panels and their order were right on all 40, checked by eye; the earlier version managed 10. Slanted gutters, small inset panels and staggered columns can still go wrong |
| Continuing a story in a second video | Script written with Claude for the next 14 pages of that manga: names, forms of address and earlier events carried over. Without the first video, the hero had no name and addressed people differently. Then three videos in a row from *The Wonderful Wizard of Oz*, chapters 1 to 9, about a minute each: characters, forms of address and earlier events carried over. New names and pronunciations entered in the second video reached the other two |
| Films and anime | Run with Claude on two open films. *Tears of Steel* (12 minutes, official subtitles): 158 shots, an in-depth review of 4:48 and three vertical shorts were rendered, plus a quick script. *Morevna* episode 3 (10 minutes, no subtitles): speech recognition took 90 seconds and got most lines right, and a quick review was rendered. Frames and scripts were checked by eye against the films; nobody has judged the sound by ear. Full-length films, 24-minute episodes, series and films in other languages have not been tried |
| Titles and introduction, video check, word-by-word subtitles | Text written with Claude for a film review and an Oz video. Picture check run on three finished videos with no findings, and on made-up broken files, which it caught. One short was rendered again with lit words and four frames were looked at |
| Vertical video, short clips | The second Oz video was vertical, and short clips of about 30 seconds were cut from all three. Layout checked frame by frame. Whether they hold viewers is unknown |
| Webtoons, two-page spreads, PDF comics | One long strip put together from manga panels ran all the way to a 68-second vertical video: 36 panels, none missed or cut through. No openly licensed webtoon was found to test with. Spreads and PDF comics: automated tests only |
| Voice, subtitles, video | Run on Windows with Edge voices: a 254-second video with depth and effects rendered in 209 seconds on a 4-core i5-1135G7, while other checks were running |
| Web interface | Clicked through in Edge |
| Agnes, fal, Gemini, OpenAI, local image servers | **Only tested against a fake server.** Requests follow each service's documentation |
| In-depth review and full mode on long novels, DOCX and PDF from real books, vertical video, translation | Automated tests only |

AI makes mistakes. Check the script against the novel before you publish.

## Privacy and copyright

- Projects stay in the `data` folder on your computer. The novel's text and small copies of the art go to the AI you choose (for films, the dialogue and one frame per shot), scene descriptions and reference art go to the image service, and narration goes to the voice service. With `kaggle`, these are uploaded privately to your own Kaggle account and deleted once the pictures are back.
- YouTube does not monetize videos that [only read other people's work](https://support.google.com/youtube/answer/1311392), even with permission. The project page reminds you before you publish.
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
| [comic.py](novelreel/comic.py), [detect.py](novelreel/detect.py) | Manga pages, panels and what happens in them |
| [film.py](novelreel/film.py), [hearing.py](novelreel/hearing.py) | Film shots, dialogue and clips |
| [images.py](novelreel/images.py) | Reference pictures, prompts and image services |
| [publish.py](novelreel/publish.py), [faults.py](novelreel/faults.py) | Titles and introduction, checking the finished video |
| [tts.py](novelreel/tts.py), [render.py](novelreel/render.py) | Voice, subtitles and video |
| [sound.py](novelreel/sound.py) | Generated music and ambience |
| [remote.py](novelreel/remote.py), [colab.py](novelreel/colab.py), [worker.py](novelreel/worker.py) | Drawing on Kaggle and Colab GPUs |
| [depth.py](novelreel/depth.py), [effects.py](novelreel/effects.py) | Depth, rain and snow |
| [web.py](novelreel/web.py), [static](novelreel/static) | Interface |

## License

[MIT](LICENSE). Models used to find panels are credited in [NOTICE](NOTICE). Libraries, AI models and voice services have their own terms. The way reference images are sent to Agnes follows [agnes-video-generator](https://github.com/lcy362/agnes-video-generator) (MIT).

The artwork in the screenshots is by [David Revoy](https://www.davidrevoy.com), from [Pepper&Carrot](https://www.peppercarrot.com), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The story shown was written for testing and is not part of the official series.
