# The films' music

`summer-guitar-hip-hop-beat.mp3` is the first 46.5 seconds of "Summer [Guitar Hip-Hop Beat]"
by Seth_Makes_Sounds, from Freesound:
<https://freesound.org/people/Seth_Makes_Sounds/sounds/820076/>.

Its page gives the licence as Creative Commons 0
(<https://creativecommons.org/publicdomain/zero/1.0/>): the work may be copied, changed and
shared, for any purpose, without asking. Read 2026-12-19.

The file was cut from the page's high-quality preview, without re-encoding:

```
ffmpeg -i 820076_13228046-hq.mp3 -t 46.5 -c copy -map_metadata -1 summer-guitar-hip-hop-beat.mp3
```

| File | SHA-256 |
|---|---|
| `820076_13228046-hq.mp3`, the preview as served by `cdn.freesound.org` | `be19f5f0bedc5d7b1fb74b567e8d6c88aae17621d3a1243937d8dfabd3e9974e` |
| `summer-guitar-hip-hop-beat.mp3`, the cut | `fff6cd0d30b53c511853e6d7ac51914cce0f4e2345122f7ca5dd039b1a8cccdc` |

The sound effects in `../sfx/` are not recordings: `sfx.mjs` makes them from seeded noise.
