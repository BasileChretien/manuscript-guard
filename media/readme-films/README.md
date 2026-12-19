# The README's films

Three films, made with [HyperFrames](https://github.com/heygen-com/hyperframes) (Apache-2.0).
`index.html` mounts one scene per film from `compositions/`, one after the other:

- `idea`, from 0 to 120.6 seconds: a question taken to a checked paper in ten chapters, each
  with what the person decides, what the agent does and what manuscript-guard brings, and the
  person's edits along the way: an answer, the plan, a sentence, a co-author's Word text, a
  setting.
- `audit`, from 120.6 to 223.6 seconds, in three parts: the audit page on the invented paper of
  `docs/showcase/`; a paper a journal sent you, which the agent does not open; the reviews of
  your own paper.
- `coauthor`, from 223.6 to 238.1 seconds: Ada Example's page of the worked example.

What a film says of the tool is held by `tests/test_videos.py`: the worked example's title,
sentence and numbers, the forest plot on its axis, the works proposed, one check for each gate,
the counts and findings of the report kept beside the invented paper, its two versions, the
audit page's words, the co-author page's question, facts and answers, and the entries of
`docs/features.yaml` each line of what manuscript-guard brings names. The rest is illustrated, which each film's end card says.
`SPEC.md` gives the look and the shots, and `STORYLINES.md` the three storylines the author
chose among.

## Making them again

It needs Node 22 or later, FFmpeg on `PATH` and a Chrome that HyperFrames can find.

```bash
cd media/readme-films
npm ci
npm run check    # lint, layout, contrast and reading time
npm run films    # renders/<film>.mp4, docs/img/video/<film>.webp and rendered.json
```

`films.mjs` renders each film from its own stretch of the timeline with the three commands of
`filmSteps` in `package.json`, and writes `rendered.json` only when every step succeeded, every
film is under GitHub's 10 MB and nothing it read changed meanwhile. The record keeps the digest
of each file the films are made from, so a change to `index.html`, `films.css` or anything under
`compositions/` or `assets/` fails `tests/test_videos.py` until the films are rendered again.
The films themselves go to `renders/`, which is not committed; the posters, a frame of each, go
to `docs/img/video/`.

## Putting them in the README

GitHub plays a video only from an address it gave the file. Drop each `renders/<film>.mp4` into
a comment box on github.com, in an issue or a pull request of this repository; the address it
writes there, `https://github.com/user-attachments/assets/<id>`, serves the file whether or not
the comment is posted. In the README, each film is that address, alone on its line, under a
comment that names the film and the SHA-256 of the file uploaded:

```markdown
<!-- film: idea, sha256 <the digest rendered.json gives idea's mp4> -->
https://github.com/user-attachments/assets/<id>
```

`tests/test_videos.py` compares the digest with `rendered.json`, so a film rendered again has to
be uploaded again. PyPI shows the film's poster instead, with a link to it: `pyproject.toml`
writes that from the same two lines.

## The captures

The audit and co-author films show the real pages, which `capture.mjs` films in their light
theme into `assets/captures/`. From the repository's root:

```bash
pip wheel . --no-deps -w dist
cd web && npm ci && cd ..
python web/build.py --wheel dist/manuscript_guard-<version>-py3-none-any.whl --out <site>
cp -r example <copy> && cd <copy>
python analysis/00_simulate.py && python analysis/01_disproportionality.py && python figures/forest.py
manuscript-guard checker build . --all
cd -
node media/readme-films/capture.mjs <site> <copy>/checks/check-ada-example.html
```

## What is in the folder

- `assets/fonts/`: Atkinson Hyperlegible, Caveat and Source Serif 4, Latin, as WOFF2 files from
  their `@fontsource` packages, each under the SIL Open Font License 1.1, whose text is beside
  them (`ATTRIBUTION.md` names the versions).
- `assets/music/`: the opening of a CC0 track; `CREDITS.md` names its page and how it was cut.
- `assets/sfx/`: two clicks and two whooshes, made from seeded noise by `sfx.mjs`
  (`npm run sfx`).
- `assets/emblem.svg`: a copy of `docs/img/brand/emblem-light.svg`, under CC BY 4.0
  (`brand/LICENSE`).
- `package.json` pins `hyperframes` at 0.10.50, `gsap` at 3.14.2 (GSAP's own no-charge
  licence) and `puppeteer-core` at 25.16.0, which `capture.mjs` drives Chrome with.
  `node_modules/`, `renders/`, `snapshots/` and `.hyperframes/` are not committed.

The HyperFrames CLI sends usage telemetry unless `HYPERFRAMES_NO_TELEMETRY=1` or
`DO_NOT_TRACK=1` is set. The code here is under the MIT licence of the repository.
