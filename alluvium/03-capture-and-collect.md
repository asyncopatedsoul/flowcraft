# 03 · Capture & Collect (Layers 1–2)

How fragments get in from any device, in real time or as cached files, and how they
land in one offline-first pool.

---

## 1. Design principles

1. **Decouple capture from destination.** Never make the user decide *where* something
   goes at capture time (Drafts). Launch into an empty buffer with near-zero latency;
   route later.
2. **A single default sink.** Everything lands in one **daily-note / inbox** with zero
   filing decisions (Logseq/Roam/Tana/Reflect). Organizing is a later, optional step.
3. **Transports are ingestion APIs.** Every device already has a share sheet, a mail
   client, and a chat box. Use them; build the fewest new clients possible (Capacities,
   Telegram Saved Messages).
4. **Capture the raw stream *and* the human's notes.** For voice/meetings, augment —
   don't replace — the user's rough notes with the transcript (Granola).
5. **Local is the primary surface; sync is background.** Reads and writes hit on-device
   SQLite first, so capture feels instant and works fully offline (PowerSync).
6. **Media out of the merge path.** Sync lightweight records in real time; reference
   blobs by content hash and lazy-fetch them.

---

## 2. Capture surfaces (Layer 1)

| Surface | Mechanism | Fragment kind | Notes |
|---------|-----------|---------------|-------|
| Quick-capture buffer | Flutter app, empty field on launch | text | Zero-decision; deep-linkable via `app_links` |
| System share sheet | OS share intent → app | any | Photos, links, files, selected text from any app |
| Camera / screenshot | In-app or OS capture | image | OCR'd at ingest (Silver) |
| Voice memo | In-app recorder | audio | Transcribed + diarized at ingest |
| Meeting / call | **Bot-free local system-audio + mic capture** | audio→transcript | Works with any platform *and* in-person (Granola model); calendar auto-detects the meeting |
| Web clip | `flutter_inappwebview` / browser extension | web_clip | Readable text + source URL + screenshot |
| Cloud import | Google Drive / Photos via `googleapis` | image/video/file | Backfill of cached files |
| **Ingress transports** | email-to-inbox address · Telegram/WhatsApp bot · API/webhook | any | No client to build; universal device reach |

**Real time vs. cached files** — both paths converge on the same inbox:
- *Real time*: captured on a connected device → written to local SQLite → synced up.
- *Cached*: captured offline, or a batch of existing files (Drive/Photos, an SD card, an
  export) → queued locally → reconciled on reconnect. Because fragments are append-mostly
  and immutable-after-write, reconciliation avoids the hard CRDT conflict cases.

---

## 3. The unified inbox & triage (Layer 2)

A single inbox spanning **all** transports, with dedup and provenance — the thing no
incumbent offers. Triage is a lightweight pipeline, not folders (Readwise Reader):

```
   captured ──▶ triaged ──▶ processing ──▶ ready
   (just in)   (kept/       (pipeline      (enriched,
               promoted     running)       queryable)
               to a type)
```

- **captured** — landed in the inbox; nothing decided.
- **triaged** — optionally promoted to a typed object (Tana Supertag / Capacities
  object): a Meeting, a Person, a Project, a Trip. Promotion attaches a schema without
  re-entry.
- **processing** — the medallion pipeline is running (see
  [`04-processing-pipeline.md`](./04-processing-pipeline.md)).
- **ready** — enriched, indexed, available to selections and presentations.

**Dedup at ingest** — exact dedup is free via content hashing (identical file captured
twice → one Blob). Near-duplicate detection (pHash + embedding similarity) runs in
Silver and links duplicates rather than discarding, preserving provenance of each
capture event.

---

## 4. Sync architecture

### Record store ↔ device
```
   Supabase Postgres  ──logical replication (WAL)──▶  PowerSync service
        (source of truth,          bucket = the slice          │
         auth, RLS)                a device needs               ▼
                                                    on-device SQLite replica
                                                    (app reads/writes here first)
                                                          │  local-first
                                                          ▼
                                                    background upload on reconnect
```

- **Supabase** is the source of truth: Postgres + auth + row-level security. (Already
  wired in `flowcraft/`.)
- **PowerSync** streams Postgres → on-device SQLite via logical replication, with a
  **bucket system** for scoped/partial sync — a media-heavy archive is never fully
  replicated to every device; each device syncs only its slice. (Already in
  `pubspec.yaml`.)
- **Supabase Realtime** handles live notification/presence where needed; PowerSync
  handles the offline-merge replica. This is the standard, proven pairing.

### Blob store
- Object storage (S3 / Cloudflare R2) addressed by **content id (CID)** — a
  self-describing hash (hash fn + type + digest), so identical content dedupes globally
  and ids are future-proof.
- **Records sync; blobs do not.** A Fragment carries a `blob_ref` (CID); the client
  lazy-fetches the blob (or a lightweight rendition — thumbnail, waveform, web
  transcode) on demand. This keeps the real-time sync path small and fast.
- Optional self-hosting of the object store + Postgres keeps the archive **ownable** —
  the durable part, per the Rewind/Limitless lesson.

### Merge model
- **Capture fragments** are append-only / immutable-after-write → server-authoritative
  PowerSync sync is sufficient; no CRDT needed for the capture stream.
- **Long-lived, concurrently-edited documents** (e.g. a narrative the user co-edits
  across devices) → reserve **Automerge** (history + branching) for just those objects.
- **Media blobs** never merge — they are immutable and content-addressed.

---

## 5. What lands where — a worked example

> User is in a client meeting on their laptop, jots three rough bullets in the
> quick-capture buffer, and lets Alluvium capture system audio locally.

1. Three text Fragments + one audio Fragment written to **local SQLite** instantly
   (works even with no network).
2. Audio bytes hashed → **Blob** (CID); stored locally, queued for upload.
3. On reconnect, records sync up via PowerSync; the audio Blob uploads to object storage.
4. Pipeline runs: WhisperX transcript + diarization → **Claims**; NER extracts the
   client's name and the product discussed → `mentions_entity` Claims linking to
   **Entities**; the LLM structures decisions / action items / follow-ups → Claims.
5. The user's three rough bullets are **augmented** (not replaced) by the transcript;
   provenance records that the bullets were human-authored and the structure was
   `produced_by: llm@vN`.
6. Fragment `inbox_state` → **ready**; it now appears in any selection over "this client"
   and can feed a relationship narrative (see [`06-use-cases.md`](./06-use-cases.md)).
