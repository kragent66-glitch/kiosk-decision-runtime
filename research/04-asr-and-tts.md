# 04 · ASR and TTS: the voice path, measured

Voice is where a demo is judged before any of the reasoning is visible. It is also where this project
has its most concrete known defect.

## 1. The path

```
browser MediaRecorder (webm/opus, 48 kHz)
      │  POST /api/voice  (raw body, not multipart)
      ▼
ffmpeg: silence trim → highpass 85 Hz → dynaudnorm
      ▼
Groq whisper-large-v3            185–250 ms
      ▼
kiosk_runtime.decide(...)        0–580 ms depending on tiers reached
      ▼
Piper TTS (local)                189 / 272 / 445 ms first audio (en / hi / mr)
      ▼
base64 WAV → played by the page
```

End to end: **~250–580 ms** for action turns, 1.1–2.8 s for conversational turns that wait on a model.
Per-stage numbers for a real turn: `report/kiosk-runtime-measurement-trace.md`.

## 2. Why whisper-large-v3 on Groq

`whisper-large-v3` at $0.04 per audio-hour, quoted at 114–216× realtime, and 99+ languages including
Marathi. Measured here at **185–250 ms** for a kiosk-length utterance, which fits inside the
conversational budget; a local Whisper on 4 CPU cores does not, at these lengths.

## 3. Audio normalisation is not cosmetic

Three ffmpeg steps, each answering an observed failure:

* **silence trim** — MediaRecorder overshoots by a few hundred ms; without trimming, ASR wastes tokens
  on room tone and, worse, decoding can drift on long silent preambles.
* **highpass 85 Hz** — terminal HVAC and footsteps dominate low frequencies, and Whisper is sensitive to
  them at short durations.
* **dynaudnorm** — browser capture gain varies per machine; normalising made the difference between
  "Where is" and "Where is the nearest washroom?" on repeated takes.

## 4. TTS: two engines, chosen per context

| | Piper (local) | edge-tts (cloud) |
|---|---|---|
| voices used | `en_GB-alan-medium`, `hi_IN-pratham-medium`, `mr_IN-google-medium` | `en-IN-PrabhatNeural`, `hi-IN-MadhurNeural`, `mr-IN-ManoharNeural` |
| first audio | **189 ms / 272 ms / 445 ms** | 1553–2192 ms |
| network | none | required |
| role | the robot's voice in the kiosk | narrator and human voices in the film |

Piper wins on the kiosk by 4–8× and works offline; edge-tts wins on naturalness and is fine for a film
where nothing is waiting. Using the same engine for both would have meant either a slow robot or a flat
film.

Marathi is the expensive one at 445 ms — the `mr_IN-google-medium` voice is simply heavier. It still
beats edge-tts's Marathi by 3.5×.

## 5. The capture defect, with the transcripts

The pipeline handles Marathi correctly. The **browser capture path** does not, reliably:

| attempt | what the system heard (Marathi input: `मला पाणी हवं आहे`) |
|---|---|
| 1 | `Malab.` |
| 2 | `मला पाना.` |
| 3 | `Mala Paan` |
| 4 | `मला पाणी पर पड़ें.` |
| 5+ | `मला पाणी होना है.` — Hindi-leaning spelling, so the detector answers in Hindi |

The same WAV posted directly to `/api/voice` is heard correctly. That isolates the defect to capture,
not to the model, the language detector, or the reply tables.

What improved it (but did not fix it): 48 kHz capture; a capture window longer than the utterance
(a window equal to the utterance length truncated takes mid-word); lead-in silence; and a silent tail
long enough that Chromium's fake-capture file cannot loop **inside** the window.

Two of the failures were timing bugs wearing a model's clothes:

* Capture stopping inside the utterance produced HTTP **422 "recording too short or too quiet"** from the
  server, which reads like a model rejection and is actually a recorder bug.
* A stop click that missed left the recorder running with no upload in flight — indistinguishable from
  a hung server. The recorder now verifies that a request actually left the page before waiting.

## 6. Consequence for the artefact, and the honest option

The film's Marathi beat is **typed, not spoken**, captioned as such. The alternative — a clean Marathi
line dubbed over what the machine really heard — would have looked better and been false.

The fix we would build next is not a model change: stream the audio to the server in chunks and let the
server decide when the utterance ended, instead of trusting a browser timer and a fake device.
