# 07 · Roadmap

A phased build plan from MVP to spatial narratives. The client, auth, and offline-sync
tiers already exist in `flowcraft/`, so early phases concentrate on the **collect** and
**process** planes; VR is deliberately last, added as one render adapter over a shared
content model.

---

## Phase 0 · Foundations (extend what exists)
Turn the existing Flutter + Supabase + PowerSync app into a capture-and-collect client.

- [ ] Define the core schema in Supabase Postgres: `Fragment`, `Blob`, `Claim`,
      `Entity`, `Presentation` (see [`02-architecture.md`](./02-architecture.md)).
- [ ] Configure **PowerSync buckets** for scoped per-user sync of records.
- [ ] Stand up the **content-addressed Blob store** (S3/R2 + CID hashing); records sync,
      blobs lazy-fetch.
- [ ] Quick-capture buffer in the Flutter app (empty field on launch; deep-linkable).
- **Exit criteria:** a text/photo fragment captured offline on any platform appears,
  post-reconnect, in the inbox on another device.

## Phase 1 · Capture everywhere + unified inbox
Meet the user on every device via existing transports.

- [ ] System share-sheet capture (`app_links`); camera/screenshot; voice memo.
- [ ] **Ingress transports as APIs:** email-to-inbox address; Telegram/WhatsApp bot;
      API/webhook. Google Drive/Photos import (`googleapis`) for cached-file backfill.
- [ ] Unified inbox with **triage states** (captured → triaged → processing → ready) and
      exact dedup via content hash.
- [ ] Typed-object promotion (Meeting / Person / Project / Trip).
- **Exit criteria:** capture from at least four surfaces lands, deduped and with
  provenance, in one inbox.

## Phase 2 · Processing pipeline (bronze → silver → gold)
The medallion pipeline, starting with the simplest durable orchestration.

- [ ] **Event-driven queue** (one queue per stage, stateless workers) — Immich model.
- [ ] Silver: ExifTool normalization (orientation/timezone/date-priority); ffmpeg two-pass
      loudnorm; chunked transcode; thumbnails/waveforms; two-tier dedup (pHash +
      embeddings).
- [ ] Gold: Whisper/WhisperX + diarization; OCR; CLIP embeddings; **pgvector** index
      co-located with metadata.
- [ ] **Claim log**: all enrichment written as append-only claims with producer/version.
- **Exit criteria:** an uploaded audio fragment is transcribed, diarized, embedded, and
  semantically searchable — and re-running a model appends superseding claims without
  data loss.

## Phase 3 · Sensemaking (entities + knowledge graph)
Turn fragments into a queryable web of meaning.

- [ ] Hybrid **NER + LLM** entity extraction → `mentions_entity` claims.
- [ ] Entities as **accumulating graph nodes** (person/org/project/place/topic), merged
      from weak signals.
- [ ] **GraphRAG**: entity merge, community detection, community summaries.
- [ ] LLM structuring into **decisions / action items / follow-ups**.
- **Exit criteria:** "everything about client X" returns a coherent, evidence-linked set
  spanning meetings, notes, and media.

## Phase 4 · Presentation engine (2D)
`presentation = f(selection × narrative × template × render target)` for screens.

- [ ] **Selection** as a live query (entity/time/significance/prompt/on-this-day).
- [ ] **Narrative** layer: chronological-plot and argument-against-a-rubric generators,
      each beat linked to evidence.
- [ ] **Templates**: scrollytelling, deck (Reveal.js-style), gallery, timeline, map,
      graph — a finite reusable vocabulary; **themes** as design tokens.
- [ ] **Render targets**: mobile feed (Flutter), desktop scrollytelling/deck (web),
      **print** (PDF/book export).
- **Exit criteria:** one curated subset renders as both a mobile gallery and a desktop
  deck from the same narrative graph; a professional impact packet exports to PDF.

## Phase 5 · Spatial / VR (one more render adapter)
Add immersion without forking the content model.

- [ ] **WebXR** render adapter (three.js / react-three-fiber) over the shared narrative
      graph; progressive enhancement (`requestImmersive` when a headset is present).
- [ ] `<model-viewer>` spatial artifacts inside 2D narratives (mobile AR / desktop orbit /
      headset).
- [ ] Immersive album grammar: panorama-as-environment; spatial photo/video (glTF/USDZ,
      MV-HEVC) with voice-over + ambient audio.
- **Exit criteria:** the same family album viewed as a mobile feed, a desktop story, and a
  walkable spatial scene — one selection, one narrative, three adapters.

## Phase 6 · Ownership, privacy, longevity
Make the archive durable and ownable (the Rewind/Limitless lesson).

- [ ] On-device enrichment for cheap/frequent models (OCR, embeddings, small Whisper);
      cloud reserved for heavy/occasional VLM + big-context synthesis.
- [ ] Self-hostable Blob store + Postgres; E2E-encryption path compatible with sync
      (Anytype/Reflect prove it).
- [ ] **Temporal** for durable per-file recovery and/or **Dagster** for medallion lineage,
      adopted when queue-only orchestration hurts.
- **Exit criteria:** a user can hold their entire archive (Bronze originals + claim log)
  on infrastructure they control.

---

## Sequencing rationale

- **Collect before process, process before present** — a presentation is only as good as
  the enriched, connected data beneath it.
- **Queue-first orchestration** — start with the least machinery that runs a real
  pipeline (Immich), graduate to Temporal/Dagster only when failure-recovery or lineage
  becomes the recurring question.
- **VR last, as an adapter** — the highest-risk, highest-novelty surface is added over a
  proven shared content model, so it never blocks the core value and never forks the data.
- **Ownership throughout, hardened last** — immutable Bronze + append-only claims make the
  archive self-hostable by construction; Phase 6 formalizes it.

## The riskiest assumptions to validate early
1. **Capture friction** — if capture isn't near-zero-effort on the device in hand, nothing
   downstream matters. Validate in Phase 1.
2. **Enrichment quality** — narratives are only trustworthy if entities/transcripts/
   structure are accurate and traceable. Validate in Phases 2–3.
3. **Narrative usefulness** — does a generated narrative actually save time and read as
   true? Validate in Phase 4 with the professional impact packet (the clearest ROI).
4. **Cross-platform parity** — does one narrative graph really render well across mobile,
   desktop, and headset without per-target authoring? Validate in Phase 5.
