# 01 · Precedents — what to borrow, where the gap is

A survey of the systems that have already solved parts of this problem, organized by
layer. Each section ends with the **patterns to borrow** and the **gap Alluvium
fills**. The through-line: no single incumbent combines frictionless multi-channel
capture, true offline-merge sync, automatic media enrichment at ingest, portable
ownable storage, *and* a one-dataset-many-views presentation layer that reaches VR.
Each exists in isolation; none are combined.

---

## Layer 1–2 · Capture & collect

### Personal Knowledge Management
The dividing line is **storage substrate** (plain files vs. block DB vs. object/graph
DB) and **who owns sync**. That choice determines the capture and merge model.

- **Obsidian** — plain Markdown files; data outlives the app; but sync is
  *file-granular*, so concurrent edits produce `.conflict` copies rather than merging.
- **Logseq / Roam / Tana / Reflect** — the **daily-note / journal as default capture
  sink**: zero-decision append, organize later. The single most-reused capture UX.
- **Notion** — the reference block-store architecture: Postgres + a transaction queue +
  a local record cache + WebSocket fan-out. Offline is weak; export is lossy.
- **Tana (Supertags) / Capacities (typed objects)** — **capture-then-structure**: dump a
  fragment, tag it, and it inherits a schema without re-entry. Capacities also nails a
  **multi-channel inbound inbox** (email / Telegram / WhatsApp → one typed inbox).
- **Anytype** — the most architecturally relevant PKM: **CRDT + E2E + P2P +
  self-hostable**, with media offloaded to a content-addressed (IPFS) file store. The
  closest existing thing to "own your data, sync anywhere, merge cleanly."

### Quick-capture & inbox tools
- **Drafts** — the purest precedent: *one dumb capture buffer + a programmable routing
  layer*. Launch into an empty field with near-zero latency; **decide destination
  later** via user-defined Actions.
- **Readwise Reader** — a **triage-state inbox** (Inbox → Later → Archive) that is a
  lightweight pipeline, not folders, plus downstream export fan-out. Local-first,
  offline search.
- **Email-to-self / Telegram Saved Messages** — the lesson: **a chat/mail text-box is
  the highest-adoption capture UI that exists.** Use existing transports as ingestion
  APIs — zero client to build, universal device reach.

### Offline-first / local-first sync
Ink & Switch's *Local-First Software* essay defines the seven ideals (fast, multi-device,
offline, collaborative, longevity, privacy/E2E, user ownership). Two families:

- **CRDT libraries** — **Automerge** (nested JSON docs, full history, Git-like
  branching) vs. **Yjs** (fast, specialized for collaborative text, no meaningful
  history). Merge without conflict, but merges can be *semantically* surprising and
  metadata grows.
- **Sync engines** — **PowerSync** streams Postgres → local SQLite with a **bucket
  system** for partial/dynamic sync; it is the one mainstream engine with first-class
  offline support. **ElectricSQL** (Shapes) omits offline persistence. **Supabase
  Realtime** is a notification layer, not a merge engine — hence the common
  **Supabase + PowerSync** pairing.

**Key insight for Alluvium:** capture fragments are mostly **append-only and immutable
after write**, which sidesteps the hardest CRDT cases. A server-authoritative
offline-first engine (PowerSync) serves better than full CRDTs for the capture stream;
reserve CRDTs (Automerge) for the few long-lived, concurrently-edited documents.

### Meeting / voice intelligence
Every serious tool converges on the same output ontology — **decisions / action items /
follow-ups / discussion** — via one pipeline: `audio → streaming ASR + diarization →
transcript → LLM structuring → route to destination + retain searchable transcript`.

- **Granola** — **bot-free local capture** (system audio + mic on-device, works
  in-person too) and an **augment-not-replace** model: capture the human's rough notes
  *and* the raw stream, then let AI merge them, preserving intent and provenance.
- **Otter / Fireflies / Fathom / Grain / Gong** — searchable transcript corpus, CRM
  routing, fast structured summaries, **fragment extraction** (Grain clips a moment),
  and fleet-scale analytics respectively.

> **Patterns borrowed:** daily-note capture sink · capture buffer decoupled from
> destination · triage-state inbox · transports-as-ingestion-APIs · typed-object overlay
> on raw fragments · offline-first SQLite-primary reads/writes · scoped/partial sync ·
> keep media out of the merge path (reference blobs by hash) · augment-not-replace voice
> capture · the decisions/actions/follow-ups enrichment schema.
>
> **Gap filled:** none of these combine frictionless multi-channel capture *and* true
> offline-merge sync *and* automatic media enrichment at ingest *and* portable,
> self-hostable storage. Alluvium is the structured collection layer these front-ends
> feed into, treating a meeting transcript as *just another enriched fragment* beside
> notes, clips, and photos.

---

## Layer 3 · Processing pipeline

### The closest whole-system precedent: Immich
The self-hosted Google-Photos alternative is the nearest existing implementation of
this exact pipeline, and its skeleton is worth taking wholesale:

- **Three-plane split** — a Node/TS API server (upload/auth/DB), a separate Python ML
  service (CLIP embeddings, face detection, object detection), so the media plane and
  ML plane scale and fail independently.
- **Redis-backed job queue** — every uploaded asset fans out into discrete queued jobs
  (metadata extraction, thumbnail/proxy generation, embedding, face detection, face
  clustering via DBSCAN). The per-file pipeline in its simplest durable form.
- **Postgres + pgvector** — one store holds relational metadata *and* the vector index,
  for both semantic search and face matching. Co-locate vectors next to metadata rather
  than standing up a separate vector DB on day one.

### The medallion architecture (bronze / silver / gold)
- **Bronze** = raw, immutable, original format — the archival source of truth; lets you
  re-derive everything if enrichment logic changes.
- **Silver** = cleaned, conformed, deduped — normalized EXIF, mastered audio, canonical
  schema.
- **Gold** = consumption-ready — denormalized, enriched, indexed for the real query
  patterns (semantic search, timeline, knowledge-graph lookups).
- **ELT discipline** — load raw first, transform *between* layers, so transformation
  logic is versionable and replayable against retained raw data.

### Content-addressable storage & the permanode pattern
- **Git / IPFS** — content addressed by hash; identical content stored once; **immutable
  content blobs + mutable named pointers**. IPFS **content-defined chunking** (Rabin/
  Buzhash) maximizes dedup; **CIDs** are self-describing (encode hash + type) — worth
  emulating so IDs are future-proof.
- **Perkeep (née Camlistore)** — the key *personal* precedent. The **permanode** is a
  signed empty blob that exists purely as a **stable identity**; all mutable state is an
  append-only log of GPG-signed **claims** ("set tag X on permanode P"). Current state =
  replay the claims. **Borrow directly:** give every logical asset a stable
  permanode-style ID and represent all enrichment as append-only claims — re-running AI
  enrichment simply appends new claims; nothing is ever mutated or lost.

### Media processing tech
- **ExifTool** normalization with three explicit traps handled: **orientation** (bake or
  store canonically), **timezone** (infer from GPS via geo-tz, fall back to system TZ),
  **date priority** (sidecar > EXIF > filesystem when they conflict).
- **ffmpeg `loudnorm` two-pass** for archival audio (EBU R128 / LUFS): measure the whole
  file, then apply *linear* gain so dynamics survive. Target −14 LUFS / −1 dBTP for
  "plays everywhere." `ffmpeg-normalize` wraps this with sane defaults.
- **Whisper + WhisperX + pyannote** for transcription with word-level timestamps and
  speaker diarization; chunk transcripts (~3 sentences) and embed for RAG-over-audio.
- **Chunked parallel transcode** (Netflix Cosmos pattern): split → encode segments in
  parallel → reassemble; separate "decide what to do" (recipe/ladder) from "do it"
  (stateless workers), and make inspection/validation a first-class step.

### AI enrichment & sensemaking
- **Hybrid NER + LLM** entity extraction — cheap NER for the bulk, LLM to refine complex
  relationships (per-document LLM extraction is expensive at scale).
- **GraphRAG** — extract entities/relationships/claims → merge duplicates → detect
  communities → generate community summaries → query by semantic proximity *and* graph
  connectivity. Surfaces conceptually related but non-adjacent items — the core of
  sensemaking over personal data.
- **Two-tier dedup** — content hash for identical; **pHash/dHash** (perceptual) +
  embedding similarity for "same thing, different encoding."
- **Apple ANSA / Photos** — **one shared analysis backbone feeding many downstream
  tasks**, and **model a person/entity as an accumulating graph node** aggregated from
  many weak signals, not a per-photo label. "Memories" are a **periodic query over the
  enriched layer**, not computed at ingest.
- **Rewind.ai / Limitless** — the cautionary precedent: a local capture → OCR/STT →
  embed → local-vector-DB loop, later acquired and the local app shut down. If the value
  is a personal archive, **ownership of the storage layer is the durable part.**

### Orchestration
- Start with an **Immich-style event-driven queue** (one queue per stage, stateless
  workers, next-stage-on-completion) — the pragmatic minimum that runs a real pipeline.
- Graduate to **Temporal** for durable per-file recovery (resume mid-pipeline after a
  worker dies) and/or **Dagster** for medallion-layer **asset lineage** ("why is this
  stale / what fed it"). **Airflow** suits periodic batch sweeps (nightly reprocess,
  regenerate digests).

> **The load-bearing invariant these four express as one:** immutable originals +
> derived, regenerable renditions + append-only enrichment claims. DAM's non-destructive
> sidecars, the medallion immutable-bronze rule, Git/IPFS content addressing, and
> Perkeep's permanode/claim log are four expressions of that single idea.

---

## Layer 4 · Presentation & narrative

### Presentation-as-data (the load-bearing pattern)
- **Notion database views** — one database rendered as Table / Board / Timeline /
  Calendar / Gallery / List. **"One dataset, many views" is the thesis.** A curated
  subset is a query result; each view is an interchangeable renderer over it.
- **Tableau / BI** — encoding is a *mapping*, not content. Separate the "what"
  (facts/decisions/actions) from "how it's drawn."
- **Reveal.js** — deck-as-data: structured markup rendered responsively, with a scroll
  mode *and* a slide mode from one source, and Auto-Animate for free motion between
  states. `notional-revelation` (Notion → Reveal.js) is a working proof of the
  structured-store → template → presentation pipeline.
- **Design tokens** — theming as a swap layer: "professional / reflective / family" are
  themes over the same narrative; keep presentation config as data.

### Narrative / plot layer (facts → decisions → actions → story)
- **Brag documents / promo packets** — *continuous capture, deferred narrative*: keep
  the running record, assemble the story on demand. Professional narratives aren't
  chronological — they're **claims against a rubric** (scope, impact, leadership) backed
  by evidence.
- **Parabol / EasyRetro** — structured input → synthesized retro artifact + action
  items; a three-column board already imposes a story arc.
- **Gong / Grain** — stitch discrete interactions into a running **relationship
  narrative**; highlight-clipping = auto-selection of the presentable subset.
- **Narrative-scaffolding research** — model narrative explicitly as **actors + actions +
  goals + causal links** so generation is *plotting*, not just summarization.

### Immersive / multimedia storytelling
- **NYT "Snow Fall" / The Pudding / Shorthand** — **scrollytelling**: pinned visual +
  scrolling narration, a thin authored layer over a structured dataset, productized as a
  finite vocabulary of scene types (reveal, pin, background-swap, ambient).
- **Apple Memories / Google Photos Memories** — **auto-narrative from a query, steered by
  high-level knobs** (mood, length, text prompt → "chapters based on themes"); curation
  heuristics (trips, people, celebrations) + gentle motion (Ken Burns) make static images
  filmic.
- **Day One / Timehop / Storyworth / StoryFile** — entry-as-record with rich metadata and
  multiple downstream renders (feed, map, book); **temporal resurfacing** ("on this day")
  as a cheap, potent auto-selection trigger; **prompt library as a capture scaffold**;
  **print as a first-class render target** (bound book).

### Cross-platform & VR rendering
- **WebXR as the universal 3D layer** — visionOS Safari `requestImmersive`, plus
  A-Frame / three.js / **react-three-fiber** running across Quest, Vision Pro, and
  desktop/mobile browsers. **One web page, progressively enhanced**: flat responsive on
  mobile/desktop, requests immersive when a headset is present. Avoids per-platform
  native apps and platform lock-in (contrast: **8th Wall is shutting down** — cite as a
  pattern, not a platform).
- **`<model-viewer>`** — a declarative 3D primitive that "just works": mobile AR, desktop
  orbit, headset — the lowest-effort spatial artifact inside an otherwise 2D narrative.
- **Spatial.io** — proves one immersive scene can target web / mobile / VR from a single
  build.
- **Format interoperability** — standardize on glTF/USDZ (3D), MV-HEVC (spatial video,
  Apple ↔ Quest compatible), EXIF/pano metadata, so one asset feeds every render target
  without re-authoring.

> **The single most important borrowed idea:** treat the presentation as a pure function
> of **(curated data × narrative structure × view template × render target)**. Every
> strong precedent here is an instance of separating those factors — and the VR layer is
> best added as *one more render adapter* over a shared WebXR content model, not as a
> separate product.
