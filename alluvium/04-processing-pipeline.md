# 04 · Processing Pipeline (Layer 3)

Clean, master, organize. A medallion pipeline of stateless workers, driven by a durable
queue, writing everything as append-only claims against immutable originals.

---

## 1. The invariant

> **Immutable originals + derived, regenerable renditions + append-only enrichment
> claims.**

Nothing in this layer ever mutates a captured original. Every output is either a
*rendition* (a derived, disposable file regenerable from the original) or a *claim* (an
append-only assertion). This is what makes the whole pipeline replayable: improve a
model, re-run the stage over retained Bronze, append better claims.

---

## 2. The three tiers (medallion)

```
  BRONZE                     SILVER                        GOLD
  ──────                     ──────                        ────
  raw, immutable,      →     cleaned · mastered ·     →    enriched · indexed ·
  original format            conformed · deduped           query-optimized

  • store exactly as         • ExifTool normalize          • CLIP image embeddings
    ingested                   (orientation/TZ/date)       • Whisper/WhisperX transcripts
  • content-addressed        • ffmpeg loudnorm 2-pass        + diarization
    blob (CID)                 (−14 LUFS / −1 dBTP)        • OCR on images/screenshots
  • archival source          • chunked transcode           • hybrid NER + LLM entities
    of truth                   (proxies/web formats)       • GraphRAG graph + community
  • never mutated            • thumbnails/waveforms          summaries
                             • two-tier dedup              • pgvector index (co-located
                               (content hash + pHash         with relational metadata)
                               + embedding similarity)     • "memories/digests" as
                                                             periodic queries over Gold
```

ELT discipline: **load raw first, transform between layers**, so transformation logic is
versionable and replayable against retained raw data.

---

## 3. Per-file pipeline stages

Each stage is a **stateless worker** consuming from a queue and emitting the next stage's
work (Immich model). Inspection/validation is a first-class stage that flags bad inputs
before downstream work (Netflix Cosmos lesson).

```
 ingest ─▶ inspect ─▶ normalize ─▶ master ─▶ dedup ─▶ enrich ─▶ index ─▶ ready
   │         │           │           │         │         │         │
 Bronze   validate,   ExifTool /   loudnorm  content    ASR/OCR/  pgvector +
 blob     probe,      canonical    /transcode hash +    CLIP/NER/ graph
 (CID)    reject bad  metadata     /proxies   pHash     LLM       upsert
                                                        → Claims
```

| Stage | Work | Tools | Output |
|-------|------|-------|--------|
| **ingest** | hash bytes, store original, create Fragment+Blob | content hashing | Bronze blob (CID) |
| **inspect** | probe format, validate, reject/flag corrupt | ffprobe / libvips / ExifTool | validity claim |
| **normalize** | EXIF orientation baked/canonical; timezone from GPS (geo-tz); date priority (sidecar > EXIF > filesystem) | ExifTool (`exiftool-vendored`) | normalized-metadata claims |
| **master** | audio → 2-pass loudnorm (−14 LUFS, −1 dBTP); video → chunked parallel transcode; images → web proxies + thumbnails | ffmpeg `loudnorm`/`ffmpeg-normalize`, libvips | Silver renditions |
| **dedup** | exact (content hash) + near-dup (pHash/dHash + embedding similarity); link, don't delete | pHash, embeddings | duplicate-of claims |
| **enrich** | transcribe+diarize (Whisper/WhisperX/pyannote), OCR, CLIP embeddings, hybrid NER+LLM entities, LLM structure (decisions/actions/follow-ups) | Whisper stack, spaCy, LLM | enrichment Claims + Entities |
| **index** | upsert vectors + relational metadata; build/merge knowledge graph, community summaries | Postgres + pgvector, GraphRAG | Gold index |

---

## 4. Enrichment as claims (the permanode pattern)

Every enrichment output is a `Claim` against the Fragment's stable id, carrying its
producer and version:

```
Claim { subject_id: <fragment>, predicate: 'transcript',
        object: {segments:[...]}, produced_by: 'whisperx@v3', produced_at: ... }
Claim { subject_id: <fragment>, predicate: 'mentions_entity',
        object: {entity_id: <acme-corp>, confidence: 0.92}, produced_by: 'ner@v2' }
Claim { subject_id: <fragment>, predicate: 'decision',
        object: {text: 'Ship beta by Q3'}, produced_by: 'llm@v5' }
```

- **Replayable** — upgrade WhisperX and re-run: a new `transcript` claim
  `supersedes` the old one; the old is retained for audit.
- **User corrections are claims too** — `produced_by: 'user'`, so human edits and machine
  output live in the same log and the same supersede chain.
- **Current state = replay the claims.** The Gold index is a materialized projection of
  the claim log, rebuildable at any time.

---

## 5. The knowledge graph (sensemaking)

- **Entities are accumulating nodes**, built from many weak signals across fragments
  (Apple ANSA person-graph pattern), not per-fragment labels. A person is recognized
  across many partial mentions and merged.
- **GraphRAG pipeline** — extract entities/relationships/claims per fragment → merge
  duplicate entities → detect communities (clusters) → generate community summaries →
  query by combining semantic proximity *and* graph connectivity. This is what surfaces
  "conceptually related but non-adjacent" material — the core of sensemaking and the raw
  input to narrative generation.
- **One shared analysis backbone** feeds many downstream tasks (embeddings, entities,
  scenes), rather than a separate model per feature.

---

## 6. Orchestration

Start simple, graduate when a specific pain appears:

| Stage of maturity | Engine | Why |
|-------------------|--------|-----|
| **MVP** | Event-driven queues (Redis/SQS), one queue per stage, stateless workers, next-stage-on-completion | Immich runs the whole real pipeline this way; least to build |
| **Durable recovery** | **Temporal** | Per-file pipeline is long, branchy, failure-prone; if a worker dies mid-transcode-of-file-9417 the workflow resumes from the last completed activity |
| **Lineage / replay** | **Dagster** | Model bronze/silver/gold as assets with lineage; answers "why is this stale / what fed it"; natural fit for the medallion layers |
| **Periodic sweeps** | Airflow / cron | Nightly "reprocess new files," "regenerate memories digest" |

Recommended path: **event-driven queue now**, adopt **Temporal** when per-file failure
recovery hurts, and/or **Dagster** when medallion-layer lineage becomes the question you
keep asking.

---

## 7. On-device vs. cloud

Decide per model, not globally:

- **On-device** (private, cheap, frequent): OCR, embeddings, small Whisper, thumbnailing.
  Personal-scale enrichment is entirely viable locally (Rewind ran Whisper-small +
  EasyOCR + CLIP-class embeddings on-device).
- **Cloud** (heavy, occasional): large VLM captioning, big-context LLM narrative
  synthesis, batch reprocessing.
- **Ownership stays local.** Because Bronze originals + the claim log are the durable
  archive, they should be self-hostable regardless of where individual models run.
