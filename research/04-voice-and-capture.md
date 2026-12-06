# Voice and capture notes

## The path

Browser `MediaRecorder` (webm/opus, 48 kHz) → `POST /api/voice` (raw body, not multipart) → ffmpeg
(silence trim, 85 Hz high-pass, dynaudnorm) → **Groq `whisper-large-v3`** (185–250 ms) → the tiered
runtime → **Piper** TTS (111–124 ms warm) → base64 WAV played by the page.

Measured end to end: **~250–580 ms** for action turns; 1.1–2.8 s when a conversational turn waits on a
generative model. Per-stage numbers for a real turn are in
`report/kiosk-runtime-measurement-trace.md`.

## What the ASR configuration testing found

`src/test_asr_configs.py` posts the same synthesised utterance through the endpoint under different
audio preparations. The conclusion that mattered: **the endpoint is not the fragile part, the browser
capture is.** The same WAV posted directly to `/api/voice` is transcribed correctly, while the same
WAV routed through Chromium's fake microphone degrades.

## The capture defect, stated precisely

Through the capture path, the Marathi sentence `मला पाणी हवं आहे` is repeatedly heard as
`मला पाणी होना है` — Hindi-leaning spelling — so the language detector answers in Hindi. Fixes that
helped but did not eliminate it: 48 kHz capture, a longer capture window than the utterance, lead-in
silence, a silent tail long enough that Chromium's fake capture file cannot loop inside the window.
Two failure modes were identified along the way, both timing bugs rather than model bugs:

* A capture window exactly equal to the utterance length ended takes mid-word ("Where is" instead of
  "Where is the nearest washroom?") and sometimes produced nothing at all (HTTP 422, "recording too
  short").
* An early stop that missed the button left the recorder running and no upload in flight, which looks
  exactly like a hung server. The recorder now reads state back from the page and retries instead of
  waiting.

## Consequence for the artefact

The film's Marathi beat is **typed, not spoken**, and its caption says so. The alternative — putting a
Hindi reply under a Marathi question, or dubbing a Marathi line over what the machine actually heard —
would have made the film prettier and false. README §8 carries this as a known limitation.
