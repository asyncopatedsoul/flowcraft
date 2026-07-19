# Alluvium

> **Codename for the Flowcraft capture → narrative subsystem.**
> *Alluvium* is the material a flowing river carries, deposits, and builds into
> fertile, layered ground. Fragments are carried in on the flow (capture),
> deposited into one pool (cloud collection), and over time settle into readable
> strata (processing → narrative). It is what the flow lays down.

Alluvium takes in **notes, fragments, and media from any device** — in real time
or as cached files — collects them into a **common cloud location**, runs
**processing pipelines** that clean, master, and organize them, then lets the
owner apply **presentation formats** to any subset of the data and view those
presentations on **any platform: mobile, desktop, and VR**.

---

## The one idea

Every strong precedent in this space is an instance of one principle, and Alluvium
treats it as a load-bearing invariant:

> **Immutable originals + derived, regenerable renditions + an append-only log of
> enrichment claims.**

And the presentation layer is a pure function:

> **presentation = f( curated data × narrative structure × view template × render target )**

Separate those factors and everything else — offline capture, replayable
pipelines, mobile/desktop/VR parity — falls out cleanly.

---

## The four layers

```
  ┌─────────────┐   ┌─────────────┐   ┌─────────────┐   ┌─────────────┐
  │ 1. CAPTURE  │──▶│ 2. COLLECT  │──▶│ 3. PROCESS  │──▶│ 4. PRESENT  │
  │  any device │   │  one cloud  │   │  pipelines  │   │  any screen │
  │  live/cached│   │  pool       │   │  clean/     │   │  mobile/    │
  │             │   │             │   │  master/org │   │  desktop/VR │
  └─────────────┘   └─────────────┘   └─────────────┘   └─────────────┘
     Drafts/          PowerSync +       Medallion         one dataset,
     Capacities/      Supabase +        (bronze/silver/   many views;
     Granola          content-addr.     gold) + Immich-   WebXR as the
     patterns         blob store        style workers     universal 3D layer
```

1. **Capture** — meet the user on whatever device is already in hand. A capture
   buffer decoupled from its destination; existing transports (share sheet, email,
   Telegram/WhatsApp bot, voice memo, screen/system-audio) used as ingestion APIs.
2. **Collect** — a unified, offline-first inbox. Lightweight records sync in real
   time (PowerSync ↔ Supabase); large media lives out-of-band in a
   content-addressed blob store, referenced by hash.
3. **Process** — a medallion pipeline: immutable **bronze** originals → cleaned,
   mastered, deduped **silver** → enriched, indexed, query-ready **gold**.
   Enrichment is written as append-only *claims*, never as mutations.
4. **Present** — the owner selects a subset, chooses a narrative structure and a
   view template, and Alluvium renders it to the target device — a scrollytelling
   story on the phone, a deck on the desktop, a walkable spatial scene in a headset,
   or a printed book.

---

## Documents in this folder

| Doc | What's in it |
|-----|--------------|
| [`00-naming.md`](./00-naming.md) | Codename research, the shortlist, and why **Alluvium** |
| [`01-precedents.md`](./01-precedents.md) | Surveyed precedents across capture, sync, media pipelines, and narrative — the patterns worth borrowing |
| [`02-architecture.md`](./02-architecture.md) | The system architecture: the four layers, the core data model, the tech stack, and how it maps onto the existing Flowcraft app |
| [`03-capture-and-collect.md`](./03-capture-and-collect.md) | Layers 1–2 in detail: capture surfaces, the unified inbox, offline-first sync, the record/blob split |
| [`04-processing-pipeline.md`](./04-processing-pipeline.md) | Layer 3 in detail: the medallion pipeline, per-stage workers, enrichment, dedup, orchestration |
| [`05-presentation-and-narrative.md`](./05-presentation-and-narrative.md) | Layer 4 in detail: presentation-as-a-function, the narrative/plot layer, view templates, cross-platform + VR rendering |
| [`06-use-cases.md`](./06-use-cases.md) | The professional and personal use cases as concrete end-to-end journeys |
| [`07-roadmap.md`](./07-roadmap.md) | A phased build plan from MVP to spatial narratives |

---

## Foundation it builds on

Alluvium is designed to extend the existing `flowcraft/` Flutter application, which
already ships the hard parts of the client and sync tiers:

- **Flutter** targeting iOS, Android, web, macOS, Linux, Windows — the "any platform" client.
- **Supabase + PowerSync** — Postgres source-of-truth mirrored to an on-device SQLite
  replica, giving offline-first "real time *or* cached" capture for free.
- **Google Sign-In + googleapis** — Drive/Photos ingestion paths.
- **app_links / url_launcher / WebView** — share-sheet and deep-link capture surfaces.

See [`02-architecture.md`](./02-architecture.md) for how each existing dependency maps
onto a layer of the design.
