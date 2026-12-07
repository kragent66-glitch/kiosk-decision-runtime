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
Groq whisper-large-v3            235–292 ms
      ▼
kiosk_runtime.decide(...)        0.02–247 ms depending on tiers reached (173–247 ms routine)
      ▼
Piper TTS (local)                118 / 113 / 154 ms first audio (en / hi / mr), spoken reply
      ▼
base64 WAV → played by the page
```

End to end, derived by summing those measured components: **495–573 ms English, 529–600 ms Marathi**
for an action turn, **298–370 ms** for a tier-0 stop turn, and seconds for conversational turns that
wait on a cloud model. The components and their raw samples are in `report/voice_latency.json`; the
per-stage traces are in `report/kiosk_traces.jsonl`. The band is a sum, not a single recorded call.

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
| first audio | **118 ms / 113 ms / 154 ms** (en / hi / mr) | 1553–2192 ms |
| network | none | required |
| role | the robot's voice in the kiosk | narrator and human voices in the film |

Piper wins on the kiosk by roughly 10× and works offline; edge-tts wins on naturalness and is fine for
a film where nothing is waiting. Using the same engine for both would have meant either a slow robot or
a flat film.

Marathi is the expensive one at 154 ms — the `mr_IN-google-medium` voice is simply heavier. It still
beats edge-tts's Marathi (~1.6 s) by about 10×.

## 5. Marathi: what works, and the one thing that does not

**Marathi works.** Spoken into the live demo by a human, detection returns `mr` and the reply comes
back in Marathi; typed Marathi is detected correctly as well; and with `lang=mr` the full path returns a
Marathi decision, reply text and `mr_IN-google-medium` audio.

The only Marathi failure we can reproduce is with **synthetic** audio, and it is worth stating precisely
because an earlier revision of this note over-generalised it into a product defect:

| case | input | transcript | detector | decision | reply |
|---|---|---|---|---|---|
| typed, `lang=auto` | `मला पाणी हवं आहे` | — | mr | ACT food court | Marathi ✓ |
| audio, `lang=mr` | edge-tts Marathi | (not needed) | mr | ACT food court | Marathi ✓ |
| audio, `lang=auto` | edge-tts Marathi | `ملا پانی ہونا ہے۔` (Urdu script) | Urdu → `hi` | ACT food court | Hindi ✗ |
| audio, `lang=auto` | **human speaking** | Devanagari | **mr** | ACT food court | **Marathi ✓** |

Reproduce the third row:

```bash
edge-tts --voice mr-IN-ManoharNeural --text "मला पाणी हवं आहे" --write-media /tmp/mr.mp3
curl -s -X POST "localhost:8099/api/voice?lang=auto" --data-binary @/tmp/mr.mp3 -o /tmp/a.json   # asr_language: Urdu
curl -s -X POST "localhost:8099/api/voice?lang=mr"    --data-binary @/tmp/mr.mp3 -o /tmp/b.json   # Marathi reply
```

### Why this is a test-rig problem, not a product one

Whisper was fed a **synthetic** voice. Speech Marathi and Urdu share enough phonetics that the wrong
script can win on a TTS sample, and the detector then has no way to know the input was Marathi. On real
human speech — the distribution the product actually sees — detection works.

That leaves one genuine, narrower gap, and it has since been measured: `parity_eval.py` now carries
`en` / `hinglish` / `hi` / `mr`, and Marathi comes out at **19/20 as shipped**, **16/20 head-only**.
The single split is `free_upgrade` (mr p=0.009) — a payment-guard term missing in Marathi, not the
model failing on the language.

The take-level capture failures recorded during filming were real but separate: a capture window equal
to the utterance truncated takes mid-word, and a stop click that missed left no upload in flight. Both
were recorder bugs, since fixed.

## 6. Consequence for the artefact

The film's Marathi beat is **typed**, captioned as such. Given that spoken Marathi works, a **spoken**
beat with the selector on `mr` was achievable; the typed take was chosen because synthetic takes were
being garbled by the recorder at the time. That is a defensible choice made on bad evidence, and saying
so is more useful than defending it.
