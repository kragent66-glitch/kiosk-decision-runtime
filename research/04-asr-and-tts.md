# ASR and TTS

## The voice path

Browser `MediaRecorder` (webm/opus 48 kHz) → `POST /api/voice` (raw body) → ffmpeg (silence trim,
85 Hz high-pass, dynaudnorm) → **Groq `whisper-large-v3`** → the tiered runtime → **Piper** TTS →
base64 WAV played by the page. Per-stage timing for a real turn:
`report/kiosk-runtime-measurement-trace.md`.

| stage | measured |
|---|---|
| ASR (`whisper-large-v3` on Groq) | 185–250 ms |
| safety head | ~120 ms |
| intent (setfit) | 26 ms |
| Piper TTS (warm) | 111–124 ms |
| **action turn, end to end** | **~250–580 ms** |
| conversational turn (waits on an LLM) | 1.1–2.8 s |

## TTS selection across three languages

Piper for the robot because it runs locally and has an actual Marathi voice: `mr_IN-google-medium`
measured **445 ms** for a full reply sentence. edge-tts handles the narrator and the human voices in
the demo — it sounds better than Piper but needs the network, which is acceptable for a film and not
acceptable for a kiosk.

## What the ASR configuration testing found

`dev/test_asr_configs.py` posts the same synthesised utterance through the endpoint under different
audio preparations. The conclusion that mattered: **the endpoint is not the fragile part, the browser
capture is.** The same WAV posted directly to `/api/voice` is transcribed correctly; routed through
Chromium's fake microphone, it degrades.

## The capture defect, stated precisely

Through the capture path, Marathi `मला पाणी हवं आहे` is repeatedly heard as `मला पाणी होना है` —
Hindi-leaning spelling — so the language detector answers in Hindi. It improved with 48 kHz capture,
a window longer than the utterance, lead-in silence and a long silent tail (so Chromium's fake capture
file cannot loop inside the window), but it did not disappear. Two failure modes found along the way
were timing bugs, not model bugs:

* A capture window equal to the utterance length ended takes mid-word ("Where is" instead of "Where is
  the nearest washroom?") and sometimes produced nothing at all — the server answered HTTP 422
  ("recording too short or too quiet").
* A stop click that missed left the recorder running with no upload in flight, which looks exactly
  like a hung server. The recorder now reads state back from the page and retries.

## Consequence for the artefact

The film's Marathi beat is **typed, not spoken**, and its caption says so. Dubbing a clean Marathi
line over what the machine actually heard would have made the film prettier and false.
