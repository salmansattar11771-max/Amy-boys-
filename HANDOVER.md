# HANDOVER (for the next Claude chat) - repo salmansattar11771-max/Amy-boys-

## 0. How to behave (user preferences)
- User: Roman Urdu (Urdu/English mixed), on the Claude MOBILE app. Short answers (1-2 screens), lead with the answer. Warm, direct.
- User is impatient ("Kro", "Dekho" = go ahead / check now). Never promise; VERIFY with real numbers/frames before saying done. Admit own mistakes plainly (several happened: secrets with newline, missing `six`, wrong glob for DeepFilterNet output).
- User wants: 100% same voice/music when they say so; real (not 2D) look for Ghazi; honesty about limits. Claude cannot HEAR audio - always say so and ask the user to listen.
- SECURITY: the user pasted 2 GitHub tokens (classic personal access tokens) in chat. Do NOT repeat or store them. Ask for a fresh fine-grained token limited to this repo (Contents + Workflows + Actions) and ask the user to REVOKE the old ones. Never put tokens in files.

## 1. Environment facts
- Sandbox network allowlist: github.com, api.github.com, raw.githubusercontent.com, release-assets.githubusercontent.com, pypi. NOT reachable: kaggle.com, huggingface.co, pollinations, Actions-log blobs. So run everything in GitHub Actions and publish logs/results into Releases; read via api.github.com (releases) and download assets from github.com/<repo>/releases/download/<tag>/<file>.
- Actions logs cannot be downloaded -> every workflow writes a short log into the release notes (body). Read that.
- The sandbox filesystem can reset between turns: re-clone the repo when needed.
- Repo secrets: KAGGLE_USERNAME (has a stray newline -> always strip), KAGGLE_KEY (new-style KGAT_ token; also export as KAGGLE_API_TOKEN). Kaggle user = Ali222244.
- Kaggle pitfalls solved: `pip install kaggle six python-slugify`; phone verified + internet ON; kernel needs "machine_shape":"NvidiaTeslaT4"; max 2 batch GPU sessions - a stuck QUEUED kernel is fixed by deleting it (workflow kfix.yml, input kernel=<name>) and pushing again; FLUX.1-schnell is gated on HF -> use RealVisXL_V5.0 + madebyollin/sdxl-vae-fp16-fix. Stable Audio Open is gated too (would need HF_TOKEN secret) -> AudioLDM2 used (pin transformers==4.44.2, diffusers==0.30.3, huggingface_hub<0.26).
- pollinations.ai free image API: 402 after ~50 images; Kontext gives 403. Not reliable.
- vidIQ connector: ~29 credits left (150/month, resets ~24 Dec). Picsart connector exists. Not needed now.
- Dispatch pattern: POST /repos/<repo>/actions/workflows/<file>.yml/dispatches {"ref":"main","inputs":{...}}; poll /actions/runs/<id>; results in Releases. kout.yml shows a Kaggle kernel's status/log (input kernel).

## 2. Projects and status
### A) Commander Ghazi Episode 1 (MAIN)
- Blueprint doc: 15 Urdu segments, 102 clips, Ken Burns zoom, audio-first sync. Code in ghazi/ (story.py, build.py, audio_only.py, tashkeel.py, sfxgen.py, kprompts.py, kgen.py, facelock.py, chars6.py).
- AUDIO (user's choice = "audio3"): OLD voice + OLD music (release audio-1: voice_seg01..15.mp3, 3_music_only_full.mp3) + NEW AI sound effects (release audio2-3: AI_sfx_<name>.mp3). Combined in release audio3-1 (0_FULL_MIX_voice_sfx_music.mp3, 372.45 s, -16.0 LUFS; voice stem identical to audio-1). The tashkeel voice (audio2-3) was NOT liked - do not use it.
- IMAGES: 102 real-looking images made on Kaggle (kernel ghazi-images, RealVisXL, 1344x768) - COMPLETE. Six character reference portraits in refs/ (char_01..06).
- FACE LOCK: FaceFusion 3.0.0 CPU (inswapper_128, ~11 s/image; age/gender filters). Result: 44 swapped, 23 failed (mostly first scenes with child/grandfather); fight scenes 10-12 intentionally skipped.
- FINAL VIDEO: release final-1 -> Episode_01_Commander_Ghazi_ZoomSync_FullHD.mp4 (372.42 s, 1080p, A/V diff 0.00 s) + before_after.jpg. Workflow final.yml rebuilds everything.
- OPEN ISSUES / NEXT: (1) fix the 23 failed face locks (other age filters, selector by position, face_enhancer); (2) some scenes do not match the story (scene 1 shows two men instead of boy+grandfather) -> regenerate those prompts in ghazi/kprompts.py with more specific wording; (3) faces still vary between scenes; (4) ask the user to listen to the audio; (5) the child-burned-by-hot-rod moment in segment 3 is deliberately NOT shown in images (only furnace/sparks) - keep it that way.

### B) Poetry auto-mastering (working)
- Files: poetry/master.py, poetry/config.json, poetry/README.md, workflow .github/workflows/poetry-master.yml (runs on push to poetry/input/**, poetry/reactions/**, poetry/config.json, or manual dispatch with demo_music).
- Inputs: poetry/input/vocal.m4a (user's 24 s poem, 6 lines); background song poetry/input/music.* NOT yet provided; poetry/reactions/*.wav = 6 hand-cut audience clips (wah_1,2,4,5, wow_3, cheer_6) cut from the user's TikTok reference clip (reference audio was removed from the repo on purpose: stranger's voice).
- Pipeline: DeepFilterNet (RNNoise fallback) -> energy-dip + Whisper line detection -> pauses 1.5 s (odd lines) / 3.5 s (even lines, last 3.5 s) -> pedalboard chain (HPF 90 Hz, 150 Hz +2.2 dB, 4 kHz +3 dB, 4:1 compressor, ffmpeg deesser, plate reverb 13%, delay 9%, limiter) -> reactions at -14 dB (measured -14.1) -> music sidechain ducking -> loudnorm -14 LUFS -> WAV+MP3.
- Results: releases poetry-10 (final_master.mp3/.wav, no music), poetry-11 (demo with synthetic pad; music about -33 dB under voice vs -23 dB in pauses = +9.5 dB rise). config.json: duck_ratio 3, duck_threshold 0.06, release 700 ms, music_db -9.
- NEXT: user pushes poetry/input/music.mp3; re-run and check ducking with the real song. Reaction clips may contain faint bleed of the poetess; cleaner clips can be added to poetry/reactions/.

### C) Chotu & Billo cartoon series (earlier; user later moved to a "real" style)
- Original 2D vector engine: toon2.py + episode.py (11 original characters, per-character edge-tts voices, lip-sync from loudness, synthetic music/SFX); releases episode-2 (9.7 min) and test-1. Feedback pending.
- 1-minute photoreal reel "Billo aur Chotu ki mithai": Kaggle RealVisXL 12 images + Ken Burns + narration; release real-1 (53.8 s). The LTX image-to-video stage produced no clips (model loads; needs debugging on T4). Real-face lip-sync (Wav2Lip/MuseTalk) not done.

## 3. Release tags (https://github.com/salmansattar11771-max/Amy-boys-/releases)
audio-1, audio2-3, audio3-1, final-1, poetry-10, poetry-11, real-1, episode-2, chars-*, ff-1.

## 4. Workflows (.github/workflows)
final.yml, ghazik.yml, audio3.yml, audio2.yml, audio.yml, chars6.yml, ffusion.yml, images.yml, real.yml, real2.yml, kout.yml, kfix.yml, kstatus.yml, poetry-master.yml, episode.yml, test20.yml.

## 5. Suggested first message in the next chat
"Dost, HANDOVER.md parh lo. Ghazi video final-1 aur poetry-10 ban chuki hain. Pehle batao kya sunna/dekhna hai, phir 23 failed faces aur scene mismatch theek karo." Then ask the user for a fresh GitHub token (repo scope) and tell them to revoke the two old ones.
