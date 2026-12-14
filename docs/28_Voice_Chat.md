# Voice chat: talk to HIS AI like a call

Added 10 Dec 2026 at the owner's request: talk to the assistant hands-free and hear the answer, with follow-up
questions, like Gemini Live, Claude voice or Siri.

## How a user uses it

1. Open **HIS AI** and click the **microphone** next to Send. The browser asks once for microphone permission.
2. Just speak. When you pause (about 0.9 s), the assistant takes the turn, shows "You said: ...", answers on screen
   and reads the answer aloud.
3. It then listens again, so follow-ups work like a call ("show vendor 12", "change its contact to ...").
4. Click the **hand** icon to interrupt a reply. With a headset, turn on **headset mode** (headphones icon, remembered
   in this browser) to interrupt simply by talking. The speaker icon mutes spoken replies (the answer still appears
   on screen). The red phone icon or **Esc** ends voice.
5. Speak Hinglish ("vendor ka naam batao") and the reply comes back in Hinglish, read with an Indian voice when one is
   installed (see "Indian voices" below). Choosing Hinglish in the language box makes every reply Hinglish.

### Why it does not answer itself (fix of 10 Dec 2026)

The owner's first microphone test went into a loop: laptop speakers reach the microphone, the browser's echo
cancellation does not cover speechSynthesis, so the assistant heard its own reply, treated it as the user talking
over it, transcribed it and answered it. Three guards now stop this:

- While a reply is read, the microphone is ignored (unless headset mode is on).
- For 0.8 s after a reply ends (speaker output still playing), the microphone is ignored.
- A transcript whose word pairs mostly repeat the last reply (`isEchoOfReply`) is dropped silently.

A watchdog also ends "Speaking" when the browser never reports the end of speech (seen in the in-app browser), and
spoken replies are capped at 350 characters (about 25 s) ending with "The rest is on screen."

Live check (fake microphone playing a recording of the reply): the echo during the reply did not interrupt it, and
the echo after it was transcribed and dropped, with no new question sent.

### Indian voices

Hinglish turns are detected from the transcript (`looksHinglish`: two Hindi words such as "batao", "kitne", "naam",
or one with "ka/ke/ki/se"). The reply is requested in Hinglish and read with the first offline voice in this order:
English (India), Hindi (India), then any English voice. This laptop had only US voices (David, Mark, Zira), so the
chat shows a one-time tip. To add Indian voices: **Windows Settings > Time & language > Language & region > Add a
language > English (India) and/or Hindi**, tick **Text-to-speech**, then restart the browser. Or in an administrator
PowerShell:

```powershell
Add-WindowsCapability -Online -Name "Language.TextToSpeech~~~en-IN~0.0.1.0"
Add-WindowsCapability -Online -Name "Language.TextToSpeech~~~hi-IN~0.0.1.0"
```

Voice uses the same chat agent as typing: same RBAC, same vendor shortcuts, same confirmation cards. **Nothing is
confirmed by voice.** When a change needs approval, the assistant says "Please check the details on screen and
confirm there." The user confirms with the button.

## How it works

```text
microphone -> browser (speech detector, 16 kHz WAV)
           -> POST /GWSNHIS/_his-ai/workspace/transcribe  (Vite proxy -> AI service /internal/workspace/transcribe)
           -> AI service checks the HIS session -> whisper.cpp on 127.0.0.1:18082 -> text
           -> the normal chat request (same as typing)
           -> reply read aloud with an offline Windows voice (speechSynthesis, localService voices only)
```

| Part | File |
| --- | --- |
| Speech server start script (SHA-256 checked) | `scripts/Start-SpeechModel.ps1` |
| Launcher detection (`-SpeechPort 18082`, sets `AI_SPEECH_URL`) | `scripts/Start-HisEnterpriseAi.ps1`, `scripts/native_workspace.py` (`LANGUAGE_SETTINGS`) |
| Speech client, WAV checks, transcript clean-up | `his_ai/speech.py` |
| Endpoints `GET /internal/workspace/speech`, `POST /internal/workspace/transcribe` | `his_ai/native_workspace.py` |
| Speech detector, WAV encoder | `HIS_Frontend/src/screens/header/components/voiceAudio.ts` |
| Spoken text from markdown, offline voice choice, echo check, Hinglish detection | `.../voiceSpeech.ts` |
| Call loop (listen, transcribe, ask, speak, barge-in) | `.../useVoiceConversation.ts` |
| Voice bar UI | `.../HisAiVoiceBar.tsx`; mic button in `HisAiAssistant.tsx` |

### API

`GET /internal/workspace/speech` (Bearer HIS token): `{"available": bool, "hindi": bool, "translation": bool}`. The mic
button shows only when `available` is true; `hindi` = the Hindi speech model runs; `translation` = Hindi chat works.

`POST /internal/workspace/transcribe?branchId=&roleId=&language=en|hi` (Bearer HIS token, `Content-Type: audio/wav`,
body = 16 kHz mono 16-bit PCM WAV, 0.3-15 s). `language=hi` uses the Hindi model (Devanagari text); default `en`:

| Result | Status / body |
| --- | --- |
| Text | 200 `{"text": "List vendor names."}` (empty text = nothing understood) |
| Bad or missing token, other origin, expired HIS session | 401 / 403 (checked before the speech model runs) |
| Not WAV / wrong format / too short | 415 `AUDIO_WAV_REQUIRED` / 400 `INVALID_AUDIO` |
| Over 15 s (body limit, before any handler) | 413 `REQUEST_TOO_LARGE` |
| Speech server not set up or down | 503 `SPEECH_UNAVAILABLE` |
| Another clip still running after 10 s | 503 `SPEECH_BUSY` |

## Privacy and security

- **Speech-to-text is local.** The owner chose local Whisper over the browser's speech recognition, because Chrome
  sends audio to Google and Edge to Microsoft, and staff may say patient names. `AI_SPEECH_URL` must be loopback
  (enforced in code), and the server listens on 127.0.0.1 only.
- **Spoken replies are local.** Only voices installed on the computer (`localService`) are used; browser "online"
  voices would send the reply text to a cloud service. If no offline voice exists, replies are shown only.
- Audio is not stored and transcripts are not logged by the speech path. The transcript becomes a normal chat
  question, so it is kept in chat history like typed text.
- The HIS session is verified before the model runs, so an invalid token cannot use it.
- Replies are read aloud through the speakers. In shared areas (wards, front desk), use **Mute replies** or a headset
  when answers may contain patient details.

## Speed (this laptop, 10 Dec 2026)

| Step | Time |
| --- | --- |
| End of speech detected | 0.9 s after you stop talking |
| Transcription (Whisper small q8_0, 8 CPU threads, 15 s window) | ~2 s warm; ~4 s for the first clip after an idle spell |
| Answer | same as typing: vendor shortcut ~0.5 s; AI agent path 20-45 s (the assistant says "One moment, checking." after 3 s) |

Measured live on Vendor Master as Admin: a recorded clip "list vendor names", fed in as the microphone, went
Listening -> Hearing -> transcribed "List vendor names." -> vendor shortcut answer (13 vendors) -> Speaking -> Listening.
The first run after a restart took 23 s for the answer (service warm-up); warm, the same question takes 0.5 s.

The 15 s window (`--audio-ctx 768`) halves transcription time against Whisper's full 30 s window, so one spoken turn
is capped at 15 s; the browser ends a turn at 14.5 s and starts the next one if the user keeps talking.

## Downloads (approved by the owner 10 Dec 2026)

| File | Source | Size | SHA-256 |
| --- | --- | --- | --- |
| `whisper-bin-x64.zip` -> `%LOCALAPPDATA%\HIS_AI\runtime\whisper-cpu\` | github.com/ggml-org/whisper.cpp releases, tag b5907 | 9,168,428 | `ecca07b2...582b` (matches the release digest) |
| `ggml-small-q8_0.bin` -> `%LOCALAPPDATA%\HIS_AI\models\` | huggingface.co/ggerganov/whisper.cpp | 264,464,607 | `49c8fb02...779f` (matches the published LFS hash) |

## Tests

- `tests/test_speech.py`: WAV checks, transcript clean-up, loopback rule, vocabulary hint, endpoint auth / format /
  size / unavailable cases, chat body limit unchanged.
- `tests/test_launcher.py`: `AI_SPEECH_URL` reaches the AI service.
- `HIS_Frontend/src/screens/header/components/voiceChat.test.ts`: WAV encoding, downsampling, speech detector
  (start, pause, end, length cap, stricter while speaking), spoken text, chunking, offline-only voice choice,
  echo check, Hinglish detection, Indian voice check.

## Known limits

- The owner confirmed voice works with a real microphone (10 Dec 2026). The loop fix was verified with a fake
  microphone in the in-app browser; confirm it once more on the real PC with speakers.
- Without headset mode you cannot interrupt by talking (use the hand icon): a deliberate trade-off, because on
  speakers the assistant's own voice would interrupt it.
- In English and Hinglish chats, speech is transcribed in Latin script ("vendor ka naam batao"). For pure Hindi, set the
  chat to **हिन्दी (Hindi)** (see "Hindi" below). Other Indian languages (Marathi, Tamil, ...) are not supported yet;
  the Hindi design (translation at the API edge) is how they would be added.

## Hindi (हिन्दी), added 10 Dec 2026

Owner decisions (10 Dec 2026): Hindi first; replies in Devanagari with HIS names, IDs and numbers unchanged; for voice
and typed chat. Choose **हिन्दी (Hindi)** in the chat's language box.

### How it works

The agent stays English, so its shortcuts, tools, RBAC, confirmation cards and false-save guard are unchanged. The chat
API (`answer()` in `his_ai/native_workspace.py`) translates at its edge with a local IndicTrans2 server:

1. Hindi question -> English (`Translator.to_english`). Devanagari digits become ASCII; HIS terms in Hindi script
   (विक्रेता, वेंडर, जीएसटीआईएन, ओपीडी ...) become the English HIS word first (the model said "seller" for विक्रेता);
   Latin-script words (names, GSTIN), numbers and e-mails are swapped for `[n]` placeholders and put back.
2. The agent answers in English.
3. English answer -> Hindi (`Translator.to_hindi`), line by line:
   - record lines (list items with IDs, phones, GSTINs), tables and code are **not translated**, only
     Active/Inactive -> सक्रिय/निष्क्रिय;
   - vendor names and other values from this turn's tool results, screen titles, numbers, acronyms, short bold text
     and capitalised labels inside a sentence (Save, Vendor Master, Contact Number) stay English, matching the screen;
   - the agent's safety sentences have fixed Hindi ("Nothing has been saved." -> "अभी कुछ भी सेव नहीं हुआ है।");
   - if a placeholder does not come back intact, that sentence stays English: a value is never changed.
4. History keeps the **English** text (the agent's memory and follow-ups) plus `metadata.display` with the Hindi the
   user saw; reopening a conversation shows the Hindi.

Also: approval cards and tool results are never translated. While a guided form waits for a field value, the reply is
**not translated** (a name or phone must not change); only Devanagari digits are normalised and a few control words
are mapped (छोड़ो -> skip, रद्द करो -> cancel). A streamed Hindi answer sends no English draft text. If the translation
server is down, the reply is English with the note "हिन्दी अनुवाद अभी उपलब्ध नहीं है ...". Proactive tips, follow-up
buttons and the panel's own labels stay English in this phase.

Voice in a Hindi chat: the browser sends `language=hi`, the Hindi speech model writes Devanagari, and the reply is read
by a Windows **Hindi** voice (Hemant/Kalpana) only; an English voice cannot read Devanagari, so without a Hindi voice
the reply is shown on screen with a one-time install tip. A Devanagari transcript in an English chat is answered in
Hindi for that turn.

| Piece | File |
| --- | --- |
| Translation client (segmenting, protection, fallbacks) | `his_ai/translation.py` |
| Translation server (IndicTrans2, loopback, no logging) | `scripts/translation_server.py`, `scripts/Start-TranslationModel.ps1` |
| Hindi speech server | `scripts/Start-SpeechModel.ps1 -Language hi` (port 18083, `AI_SPEECH_URL_HI`) |
| Chat API edge | `his_ai/native_workspace.py` (`hindi_question`, `hindi_answer`) |
| Hindi evaluation | `fixtures/native/hindi-golden.json`, `python -m his_ai.knowledge.hindi_golden` |
| Frontend | `voiceSpeech.ts`, `useVoiceConversation.ts`, `assistantIntegrations.ts`, `workspaceKnowledge.ts`, `chatHistoryStore.ts`, `HisAiAssistant.tsx` |

### Start it

```powershell
.\scripts\Start-TranslationModel.ps1          # port 18084: Hindi chat
.\scripts\Start-SpeechModel.ps1 -Language hi  # port 18083: Hindi voice input (NPU when set up, else whisper.cpp)
```

**Speech on the NPU (owner decision 10 Dec 2026).** `-Engine auto` (default) runs English and Hindi speech with
OpenVINO when `%LOCALAPPDATA%\HIS_AI\openvino\.venv` and the language's `models\ov\...` folder exist, and on
whisper.cpp otherwise; `-Engine cpu` forces whisper.cpp. The server (`scripts/speech_server_ov.py`) runs Whisper's
audio encoder on the Intel NPU (AI Boost) and its text decoder on the CPU: the NPU cannot decode with a starting prompt
(OpenVINO 2026.5 fails with "KV slice ... out of range" for both `initial_prompt` and `hotwords`), and without the
vocabulary prompt the English model misheard "GSTIN" as an offensive word. Features are computed in numpy (checked
against Hugging Face's extractor: max difference 0.00002), with greedy decoding as whisper.cpp at temperature 0. It
keeps the same `POST /inference` contract, binds to loopback, logs nothing, and moves to the CPU for the rest of its
run if the NPU fails. `/health` reports the device in use. OpenVINO's usage telemetry is opted out.

Then start (or restart) `Start-HisEnterpriseAi.ps1`; it prints "Translation model detected ... (Hindi chat on)" and
"Hindi speech model detected ... (Hindi voice on)". Options `-TranslationPort` / `-HindiSpeechPort` (0 = off).

For spoken Hindi replies, add the Windows Hindi voice once: Settings > Time & language > Language & region > Add a
language > Hindi, tick Text-to-speech (or, in PowerShell **as administrator**:
`Add-WindowsCapability -Online -Name "Language.TextToSpeech~~~hi-IN~0.0.1.0"`), then restart the browser.

### Models (downloads approved by the owner 10 Dec 2026)

| Model | Source | Notes |
| --- | --- | --- |
| IndicTrans2 en-indic and indic-en distilled 200M (MIT) -> `%LOCALAPPDATA%\HIS_AI\models\indictrans2\` | AI4Bharat's official repos are gated; with the owner's approval every file was taken from public copies whose bytes match the official repos (SHA-256 for weights, git blob id for the small files), checked file by file. | weights `52671a26...` (en-indic), `3a1ffde8...` (indic-en); verified on every start |
| Translation venv `%LOCALAPPDATA%\HIS_AI\translate\.venv` | PyPI: torch (CPU), transformers **4.46.3**, sentencepiece, sacremoses, indic-nlp-library | transformers 4.47+ breaks IndicTrans2's model code; IndicTransToolkit has no Windows wheel, so the server does the same pre/post-processing with its pure-Python parts |
| `ggml-hindi-small-q8_0.bin` (Hindi speech) | vasista22/whisper-hindi-small (IIT Madras, Apache-2.0, ~9% WER on FLEURS Hindi), converted locally with whisper.cpp's `convert-h5-to-ggml.py` and `whisper-quantize q8_0` | source weights `a1912758...`, result `0b2ff620...` |
| `models\ov\whisper-hindi-small-int8\` (Hindi speech, NPU) | the same weights, converted locally: `optimum-cli export openvino --task automatic-speech-recognition-with-past --weight-format int8`, then `lang_to_id` / `task_to_id` added to `generation_config.json` from the model's own tokenizer (the fine-tuned model ships without them) | encoder/decoder graph and weight hashes checked on every start |
| `models\ov\whisper-small-int8\` (English speech, NPU) | openai/whisper-small (MIT, revision 973afd24, `model.safetensors` 1d773488...596b), downloaded with the owner's approval 10 Dec 2026, converted the same way | hashes checked on every start |
| OpenVINO venv `%LOCALAPPDATA%\HIS_AI\openvino\.venv` (approved 10 Dec 2026) | PyPI: openvino 2026.5.1, openvino-genai, openvino-tokenizers; for conversion only: optimum-intel, nncf, torch (CPU) | |

Whisper large-v3-turbo was tried first and dropped: 12-22 s per sentence on this laptop's CPU.

### Speed (this laptop, 10 Dec 2026)

| Step | Time |
| --- | --- |
| English speech-to-text, NPU encoder + CPU decoder, with the vocabulary prompt, 4.8 s clip (11 Dec) | 0.85-0.9 s live through the app's client, "GSTIN" correct (whisper.cpp CPU: 1.4-2 s) |
| Hindi speech-to-text, NPU encoder + CPU decoder, with the Hindi prompt, same clip (11 Dec) | 1.5-1.6 s live (OpenVINO all-CPU: 2.9 s) |
| Hindi speech-to-text, whisper.cpp CPU (q8_0), same clip | 1.4-2.1 s warm (~3.5 s in the first CLI test, including model load) |
| Translation, one sentence | ~0.5 s (int8, beam 2, 4 threads) |
| Translation, a 4-sentence answer | ~2 s; record lines are not translated, so long lists cost little |
| Live: "सभी वेंडर के नाम दिखाओ" on Vendor Master | correct Hindi answer, all 13 names / IDs / phones unchanged |

### Hindi evaluation (10 Dec 2026)

42 synthetic Hindi questions, each paired with an English golden case, through the live translation server and the
golden harness (`python -m his_ai.knowledge.hindi_golden`). All thresholds pass:

| Check | Result |
| --- | --- |
| Intent | 24/25 (96%) |
| Screen at 1 / at 3 | 18/20 (90%) / 18/20 (90%) |
| Tool | 17/18 (94%) |
| RBAC refusal | 2/2 |
| Patient data masked | 3/3 |
| Numbers, e-mails, Latin terms reach the agent unchanged | 42/42 |
| Translation time | mean 0.7 s, max 1.5 s |

Misses: a long mixed GRN question and "IPD बिल ... फ़ाइनल" (awkward word order after translation), "१५०० पर १२% जीएसटी
निकालो" ("निकालो" became "remove", so no calculator), and "वेंडर मास्टर स्क्रीन सिखाओ" (read as a question, not a
training request). The plan's 95% target is met for intent but not quite for tools (94%).

### Hindi limits

- Translation is machine translation: wording can be stiff, and an unusual sentence may stay English (by design,
  rather than risk a changed value).
- Hindi speech quality is untested on real voices: no Hindi voice was available on this laptop to make test clips.
  Test with a real microphone once the Hindi voice pack is installed.
- Form field values typed in Devanagari are filled as typed (HIS names are usually Latin script).
- Proactive tips, follow-up buttons and panel labels are English.

## Female voice and voice commands (11 Dec 2026)

The owner asked for a female voice and for controlling the assistant by voice.

**Voice.** `pickVoice` (`voiceSpeech.ts`) takes a female offline voice first: Microsoft **Heera** (English, India) for
English and Hinglish, **Kalpana** for Hindi, **Zira** (English, US) when Heera is missing. Browsers do not report a
voice's gender, so it is matched by name (Heera, Kalpana, Zira, Swara, Neerja, Aria, Jenny, ...). A computer with only
male voices still speaks. Before this, English used Ravi (male), because it is listed before Heera. Spoken and status
phrases use the female form ("check kar rahi hoon", "देख रही हूँ", "Sun rahi hoon..."), and the model is asked to
answer Hinglish as a woman ("main check karti hoon").

**Voice commands.** While voice chat is on, these short phrases control the panel instead of going to the assistant
(`voiceCommand`), in English, Hinglish and Hindi:

| Say | Does |
| --- | --- |
| "stop", "stop listening", "band karo", "bas", "बंद करो" | ends voice chat |
| "mute", "chup ho jao", "awaaz band karo", "चुप" | stops reading replies aloud (still listening) |
| "unmute", "awaaz chalu karo", "आवाज़ चालू करो" | reads replies again |
| "repeat", "say that again", "phir se bolo", "दोबारा बोलो" | reads the last reply again |
| "new chat", "naya chat shuru karo", "नई चैट" | starts a new chat |

Only the whole utterance counts ("please" and "HIS AI" are ignored), so "stop vendor 12" or "how do I stop a purchase
order?" still go to the assistant. Everything else (opening screens, vendor questions, starting an edit) already works
by voice through the normal chat. There is deliberately no voice command to confirm or save: changes are confirmed
on screen (security rule, unchanged).

## Reading answers sentence by sentence (11 Dec 2026)

Model answers used to be read only once complete: about 21 s before Heera spoke. Now `SentenceStream`
(`voiceSpeech.ts`) turns the streamed answer into finished sentences and each is read as soon as it is complete
(`useVoiceConversation.ts`, `speakQueued`). List numbers ("1.") do not end a sentence; markdown and tables are dropped;
about 350 characters, then "The rest is on screen."

* Live test (recorded clip "How do I make a GRN against a purchase order?"): first sentence at 17.7 s from the start of
  the 3.6 s clip, the next at 19.0 s while the model was still writing; the full answer then played in order. Most of
  the wait is the model reading the prompt (see 15_Optimization.md).
* Hindi answers are translated only once complete, so they are read at the end as before.
* The hand button stops the rest of a streamed answer. While an answer is still arriving, talking does not start a new
  turn (use the button).
* Safety: the service replaces false "saved / created" claims only once the answer is complete. If a streamed sentence
  makes such a claim, voice stops there and reads the service's corrected answer ("Nothing has been saved...").
  The pattern mirrors `_CHANGE_CLAIM_RE` in `his_ai/enterprise_agent.py`; keep both in step.
* Speech-to-text often writes "kholo" as "kolo": the open-screen shortcut accepts "kolo" and "kholdo" too.

## Spoken screen steps (11 Dec 2026)

While the assistant works the screen, voice chat says one short line per main step (`voiceSpeech.spokenStep`):
"Opened Medical Vendor Master.", "Opened rrb for editing.", "Contact Number filled." (Hinglish: "... khol diya.",
"... bhar diya."), then the reply. Small clicks and searches stay quiet; Hindi replies stay as before. Nothing is
confirmed by voice: the user presses Update / Save on the screen.

Purchase Order rows are spoken too: "Dolo 650 Tab added." (Hinglish "... add kar diya.").

## Noisy rooms and headset mode (12 Dec 2026)

Owner report: in headset mode the assistant picked up room noise and acted on things nobody said. Four causes, four
fixes, each with tests, then checked live with a test microphone that mixed hiss, bursts and thumps with speech.

| Cause | Fix | Where |
|---|---|---|
| The noise level was learnt only from quiet frames, so a noise that never went quiet (fan, AC, crowd) stayed "speech" | Noise floor = quietest frame of the last 3 s, learnt from every frame | `voiceAudio.ts` `SpeechDetector.noiseFloor` |
| Loud hiss, clatter, keyboard counted as speech | A frame counts as speech only if it is voice-like: at most 8,000 sign changes a second (speech measured 330-1,700, an "s" up to ~5,900; hiss ~24,000) | `isVoiceLike` |
| A cough, door or clap became a turn | A turn with under 300 ms of speech ends as `too_short` and is never transcribed | `SpeechDetector` `minVoicedMs`, `useVoiceConversation.ts` |
| Headset mode cut the reply on 180 ms of any sound | Talking over the reply needs ~450 ms of louder speech (a short dip between words is allowed); 1.2 s of audio before the start is kept so the first words are not lost | `interruptSpeechMs`, `INTERRUPT_PRE_ROLL_MS` |
| Whisper writes text from noise: "Thank you", "P.S.", one word repeated, or its own prompt, which holds real commands ("vendor master", "form continue karo") | Such text is dropped (stock phrases in English and Hindi, a word repeated 3+ times, 5+ words copied from the prompt). "vendor ka naam batao" alone is kept | `his_ai/speech.py` `is_made_up` |

Live result (in-app browser, local model, headset mode on):
- Steady hiss at RMS 0.05 (3x the old fixed threshold) for 16 s, 5 hiss bursts, 3 low thumps: no transcription
  (before: a burst became "P.S." and the assistant answered it). A noise that starts suddenly can still make one
  turn while it is learnt; it came back empty and nothing happened.
- "Open vendor master" over noise at RMS 0.02: heard exactly, screen opened.
- While the reply was read: bursts and thumps did not cut it off; real speech did, and the command ran.

Limits: other people talking near a headset are speech, so a loud nearby voice can still start a turn; the close
headset microphone is what keeps them quieter than the user. Tests used synthetic voices and generated noise, not a
real room. If noise still gets through, the next step is a Whisper confidence check in `scripts/speech_server_ov.py`
(average token log-probability returned with the text), which needs calibrating on real recordings.
