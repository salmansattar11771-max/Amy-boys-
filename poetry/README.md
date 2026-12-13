# Poetry auto-mastering (GitHub Actions)
Push files, the workflow runs by itself and publishes the final mix under Releases (`poetry-N`).

| File | Purpose |
|------|---------|
| `poetry/input/vocal.m4a` (or .wav/.mp3) | raw mobile recording (required) |
| `poetry/input/music.mp3` (or song.*) | background song (optional): enables sidechain ducking |
| `poetry/reactions/*.wav` | ready 'wah wah' / 'SubhanAllah' audience clips (used first) |
| `poetry/reference/*.m4a/.mp4` | clip containing a real audience; the workflow cuts reaction clips from it |
| `poetry/config.json` | optional overrides: pause_odd, pause_even, wah_db, music_db, expected_lines ... |

Pipeline: denoise (DeepFilterNet, RNNoise fallback) -> Whisper line detection -> smart pauses (odd line 1.5 s, even line 3.5 s)
-> studio vocal chain (EQ, 4:1 compression, de-esser, plate reverb 13%, delay) -> reactions at -14 dB in the long pauses
-> music with sidechain ducking -> loudness -14 LUFS -> WAV + MP3.
