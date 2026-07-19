# 02 · Architecture

The system in one view, then the data model, the layers, the tech stack, and how it
maps onto the existing Flowcraft app.

---

## 1. System overview

```
                    ┌──────────────────────────────────────────────────────────┐
   CAPTURE          │  Flutter client (iOS · Android · web · macOS · Win · Linux)│
   SURFACES         │  share sheet · voice memo · camera · screen/system audio   │
   (any device)     │  quick-capture buffer  ──────────────┐                     │
                    └──────────────────────────────────────┼─────────────────────┘
   INGRESS          share-sheet · email-to-inbox · Telegram/WhatsApp bot ·        │
   TRANSPORTS       Drive/Photos import · API/webhook  ─────┤   (transports = APIs)│
                                                            ▼
                    ╔═══════════════════════════════════════════════════════════╗
   COLLECT          ║  UNIFIED INBOX  (offline-first)                            ║
   (one cloud pool) ║  ┌─────────────────────────┐   ┌───────────────────────┐  ║
                    ║  │ RECORD store             │   │ BLOB store            │  ║
                    ║  │ Supabase Postgres ↔      │   │ content-addressed     │  ║
                    ║  │ on-device SQLite         │──▶│ (hash) object storage │  ║
                    ║  │ (PowerSync buckets)      │   │ S3/R2 + IPFS-style CID│  ║
                    ║  └─────────────────────────┘   └───────────────────────┘  ║
                    ╚════════════════════════╤══════════════════════════════════╝
                                             │ change stream (WAL / queue)
                                             ▼
   PROCESS          ┌───────── MEDALLION PIPELINE (orchestrated workers) ────────┐
   (pipelines)      │  BRONZE          SILVER              GOLD                   │
                    │  raw immutable → clean/master/dedup → enrich/index/graph    │
                    │  originals       ExifTool·loudnorm    CLIP·Whisper·NER·     │
                    │  (never mutated) ·transcode·pHash     GraphRAG·pgvector     │
                    │                                                            │
                    │  enrichment written as APPEND-ONLY CLAIMS (permanode log)  │
                    └────────────────────────────┬───────────────────────────────┘
                                                 │ query
                                                 ▼
   PRESENT          ┌──────────── PRESENTATION ENGINE ───────────────────────────┐
   (any screen)     │  selection(query) → narrative(plot) → template(view) →      │
                    │  render adapter:                                           │
                    │    DOM  (mobile feed · desktop scrollytelling/deck)        │
                    │    WebXR (headset spatial scene — r3f/three.js)            │
                    │    Print (PDF · bound book)                                │
                    └────────────────────────────────────────────────────────────┘
```

Five conceptual stages, four owned layers. **Ingress transports** sit between capture
and collect: every device already has a share sheet, a mail client, and a chat box —
Alluvium uses them as ingestion APIs so there is nothing new to install to start
capturing.

---

## 2. The core data model

Three object families. The design keeps **structured records** (small, synced in real
time) strictly separate from **media blobs** (large, content-addressed, lazily fetched)
and from **enrichment** (append-only claims, never mutations).

### 2.1 `Fragment` — the atomic captured unit
A note, a voice memo, a photo, a screenshot, a clipped web page, a meeting transcript —
all are Fragments. A Fragment is a *record*; its heavy payload (if any) is a reference
to a Blob by content hash.

```
Fragment {
  id            uuid            -- stable permanode-style identity
  kind          enum            -- text | audio | image | video | web_clip | transcript | file
  captured_at   timestamptz     -- when it entered the system
  occurred_at   timestamptz?    -- when the thing it depicts happened (may differ)
  source        jsonb           -- provenance: device, app, transport, geo, actor
  body          text?           -- inline text for text fragments
  blob_ref      cid?            -- content hash → Blob store (for media)
  inbox_state   enum            -- captured | triaged | processing | ready
  owner_id      uuid
}
```

Provenance (`source`) is first-class — *who / where / when / on-what-device* — because
it is weak across every incumbent and is what makes later narrative trustworthy.

### 2.2 `Blob` — immutable content-addressed payload
```
Blob {
  cid           text  PRIMARY KEY   -- self-describing content id (hash fn + type + digest)
  bytes_len     bigint
  mime          text
  storage_url   text                -- physical location (S3/R2); logical id is the cid
  renditions    jsonb               -- derived proxies: thumbnail, web-transcode, waveform
}
```

Identical content is stored once. **Renditions are derived and disposable** — a
thumbnail, a −14 LUFS web transcode, a waveform — regenerable from the original at any
time. The original bytes are never modified.

### 2.3 `Claim` — append-only enrichment (the permanode pattern)
Every product of the pipeline — a tag, a transcript, an extracted entity, a mood label,
a correction — is a **Claim** against a Fragment's stable id. State is the *replay* of
claims; re-running enrichment appends new claims and supersedes old ones without
destroying them.

```
Claim {
  id            uuid
  subject_id    uuid        -- the Fragment (or Entity) this asserts about
  predicate     text        -- 'transcript' | 'tag' | 'mentions_entity' | 'mood' | 'embedding' | ...
  object        jsonb       -- the value / reference
  produced_by   text        -- 'whisperx@v3' | 'user' | 'ner@v2' — enrichment provenance
  produced_at   timestamptz
  supersedes    uuid?       -- prior claim this revises (kept, not deleted)
}
```

This makes enrichment **replayable, auditable, and non-destructive**, and makes user
corrections and machine output first-class citizens of the same log.

### 2.4 `Entity` and the knowledge graph
People, organizations, projects, places, topics — accumulating graph nodes built from
many weak signals (Apple ANSA pattern), not per-fragment labels. Fragments link to
Entities via `mentions_entity` claims; GraphRAG builds communities and summaries over
this graph in the Gold layer.

### 2.5 `Presentation` — a saved view, not a copy
```
Presentation {
  id            uuid
  selection     jsonb       -- the query/filter defining the curated subset (a live view)
  narrative     jsonb       -- plot structure: chapters, arc, rubric mapping
  template      text        -- 'scrollytelling' | 'deck' | 'gallery' | 'timeline' | 'map' | 'spatial'
  theme         text        -- 'professional' | 'reflective' | 'family' (design tokens)
  targets       text[]      -- 'mobile' | 'desktop' | 'vr' | 'print'
}
```

A Presentation stores *the recipe*, not a duplicate of the data. Because `selection` is
a query, presentations stay live as new fragments arrive.

---

## 3. The layers

### Layer 1 · Capture → see [`03-capture-and-collect.md`](./03-capture-and-collect.md)
A capture buffer **decoupled from its destination** (Drafts model). The user dumps a
fragment; routing happens later. Every fragment lands in a single **daily-note / inbox
sink** with zero filing decisions, then can be promoted to a typed object
(Tana/Capacities model). Voice/meeting capture is **bot-free and local** (Granola
model), augmenting the user's own rough notes rather than replacing them.

### Layer 2 · Collect → see [`03-capture-and-collect.md`](./03-capture-and-collect.md)
A **unified, offline-first inbox** with triage states (Reader model: captured → triaged
→ processing → ready). **PowerSync** mirrors Supabase Postgres to on-device SQLite, so
reads/writes are local and instant and reconcile on reconnect — this is what delivers
"real time *or* cached." **Media never enters the sync-merge path**: only lightweight
records sync; blobs are referenced by content hash and lazy-fetched. Capture data is
append-mostly, which sidesteps the hardest merge cases.

### Layer 3 · Process → see [`04-processing-pipeline.md`](./04-processing-pipeline.md)
A **medallion pipeline**. Bronze = the immutable original. Silver = cleaned/mastered/
deduped (ExifTool normalization, ffmpeg two-pass loudnorm, chunked transcode, two-tier
dedup). Gold = enriched and indexed (CLIP + Whisper/WhisperX + hybrid NER/LLM +
GraphRAG, vectors co-located in Postgres/pgvector). Driven by **per-stage event-driven
queues** (Immich model) to start, graduating to **Temporal** for durable per-file
recovery and/or **Dagster** for layer lineage. All enrichment is written as Claims.

### Layer 4 · Present → see [`05-presentation-and-narrative.md`](./05-presentation-and-narrative.md)
`presentation = f(selection × narrative × template × render target)`. One curated
subset feeds many interchangeable views (Notion model); a narrative/plot layer
organizes facts into actors/actions/goals or maps them to a rubric; render adapters
target DOM (mobile/desktop), **WebXR** (headset, progressively enhanced), and print —
all consuming the same narrative graph, feature-detected at runtime.

---

## 4. Tech stack, and how it maps onto the existing Flowcraft app

The existing `flowcraft/` Flutter project already ships the client and sync tiers. The
architecture is deliberately chosen to extend it, not replace it.

| Layer | Component | Technology | Already present in `flowcraft/`? |
|-------|-----------|------------|----------------------------------|
| Client | Cross-platform app | **Flutter** (iOS/Android/web/macOS/Win/Linux) | ✅ `flutter/flowcraft` |
| Capture | Share-sheet / deep links | `app_links`, `url_launcher`, `flutter_inappwebview` | ✅ in `pubspec.yaml` |
| Capture | Cloud import | Google Sign-In + `googleapis` (Drive/Photos) | ✅ in `pubspec.yaml` |
| Collect | Record store | **Supabase** Postgres (source of truth + auth) | ✅ `supabase_flutter` |
| Collect | Offline-first sync | **PowerSync** (Postgres → on-device SQLite, buckets) | ✅ `powersync` |
| Collect | Blob store | Object storage (S3/R2) + content-addressed CIDs | ➕ to add |
| Process | Orchestration | Event-driven queues → Temporal / Dagster | ➕ to add (server-side) |
| Process | Media transforms | ffmpeg / libvips / ExifTool workers | ➕ to add (server-side) |
| Process | ML enrichment | Whisper/WhisperX · CLIP · spaCy NER · LLM · GraphRAG | ➕ to add (server-side) |
| Process | Vector + graph index | Postgres + **pgvector** (co-located with metadata) | ➕ extension on existing Supabase |
| Present | 2D views | Flutter (mobile/desktop) + web (scrollytelling/deck) | ✅ Flutter; ➕ web view templates |
| Present | Spatial / VR | **WebXR** via three.js / react-three-fiber; `<model-viewer>` | ➕ to add (web render target) |
| Present | Print | PDF / book export | ➕ to add |

The green ➕ rows are net-new and almost entirely **server-side** (the processing plane)
plus a **web render target** for scrollytelling and WebXR. The client, capture surfaces,
auth, and offline sync are already in place — Alluvium's build effort concentrates on
the pipeline and the presentation engine.

### Why this split scales (Immich's lesson)
Keep three planes independent so they scale and fail independently:
1. **API / sync plane** — Supabase + PowerSync (records in/out, auth, real-time).
2. **Media-transform plane** — stateless ffmpeg/libvips/ExifTool workers (chunked,
   regenerable output).
3. **ML-enrichment plane** — Whisper/CLIP/NER/LLM workers writing Claims.

A crash in a transcode worker never touches the sync plane; enrichment can be re-run
against retained Bronze originals at any time.

---

## 5. Cross-cutting concerns

- **Privacy & ownership.** The durable value is a personal archive; the storage layer
  must be ownable (self-hostable object store + Postgres), echoing the Rewind/Limitless
  cautionary tale. Prefer on-device enrichment for cheap/frequent models (OCR,
  embeddings), reserve cloud for heavy/occasional VLM captioning, and keep E2E
  encryption compatible with sync (Anytype/Reflect prove it is).
- **Provenance everywhere.** Every Fragment carries its capture provenance and every
  Claim carries its producer/version, so a narrative can always be traced back to its
  evidence.
- **Replayability.** Because Bronze is immutable and enrichment is append-only claims,
  any improvement to the pipeline can be re-run over the entire history without data
  loss — new claims supersede old.
- **Scoped sync.** PowerSync buckets sync only the slice a device needs; media-heavy
  captures are never fully replicated to every device.
