# 05 · Presentation & Narrative (Layer 4)

Apply presentation formats to any subset of the data, and view them on any platform —
mobile, desktop, and VR.

---

## 1. The load-bearing formula

> **presentation = f( selection × narrative × template × render target )**

Every strong precedent — Notion views, Tableau, Reveal.js, Apple Memories — is an
instance of separating these four factors. Alluvium makes the separation explicit:

```
  SELECTION            NARRATIVE            TEMPLATE             RENDER TARGET
  ─────────            ─────────            ────────             ─────────────
  a query over Gold →  a plot structure  →  a view type      →  a device adapter
  "curated subset"     over the subset      over the narrative   over the template

  filter by entity,    actors · actions ·   scrollytelling ·     DOM (mobile feed /
  time, topic, mood,   goals · causal       deck · gallery ·     desktop story) ·
  significance,        links; OR mapped     timeline · map ·     WebXR (headset) ·
  "on this day"        to a rubric          graph · spatial      Print (PDF / book)
```

The **narrative graph is shared across every render target**; only the view adapter
differs. Add VR as *one more render adapter*, never as a separate product.

---

## 2. Selection — the curated subset

A `selection` is a **live query**, not a copy (Notion "one dataset, many views"):

- by **entity/relationship** — "everything about this client / this person / this project"
- by **time** — a trip, a quarter, a life chapter; **temporal resurfacing** ("on this
  day," "3 years ago") as a cheap, potent auto-selection trigger (Timehop)
- by **significance** — trips, people, celebrations, milestones (Google/Apple Memories
  curation heuristics)
- by **semantic prompt** — "the moments that shaped this decision" resolved via vector +
  graph search (Apple Intelligence prompt-to-movie)
- by **mood / theme** — clusters from the knowledge graph's community summaries

Because it's a query, a presentation stays **live** as new fragments arrive.

---

## 3. Narrative — turning facts into a story

Two narrative shapes, chosen by use case:

### Chronological / plot (personal, family, retrospective)
Model narrative explicitly as **actors + actions + goals + causal links** (narrative-
scaffolding research) so generation is *plotting*, not summarization. Organize the subset
into **chapters based on themes** (Apple Intelligence), steered by high-level knobs the
user controls — mood, length, pacing (Apple Memories sliders) — rather than a timeline
editor.

### Argument-against-a-rubric (professional impact, promo, leadership)
Professional narratives are **not chronological** — they are **claims backed by evidence**
(brag doc → promo packet). The narrative layer maps facts/decisions/actions to rubric
dimensions (scope · impact · leadership), each supported by linked Fragments as evidence.
Retrospectives use a structured scaffold (Parabol / EasyRetro columns → synthesized
artifact + action items). Relationship narratives stitch discrete interactions into a
running story about an account (Gong/Grain).

Both shapes draw evidence from the **claim log and knowledge graph**, so every narrative
beat traces back to its source Fragment — the provenance chain makes the story trustworthy.

---

## 4. Template — the view vocabulary

One narrative, many interchangeable views. A finite, reusable scene/view vocabulary
(Shorthand's productized scrollytelling lesson), not bespoke code per story:

| Template | Best for | Motion / interaction |
|----------|----------|----------------------|
| **Scrollytelling** | guided personal/impact narratives | pinned visual + scrolling narration; reveal/pin/background-swap/ambient scenes |
| **Deck** | professional readouts, leadership updates | Reveal.js-style slides from structured data; Auto-Animate between states; scroll *or* slide from one source |
| **Gallery** | photo-forward family albums | curation + gentle Ken Burns motion |
| **Timeline** | life chapters, project history | temporal axis; on-this-day resurfacing |
| **Map** | trips, geo-tagged memories | spatial-by-geography |
| **Graph** | sensemaking, relationship webs | the knowledge graph made visible |
| **Spatial scene** | immersive album, walkable retrospective | WebXR 3D scene (see §6) |

**Theme is a swap layer** (design tokens): "professional / reflective / family" change the
look and pacing without touching content (Apple Memories mood re-edit).

---

## 5. Render targets — mobile, desktop, print

Render-target *tiers* over one content model:

- **Mobile** — vertical scroll / feed; the phone is the always-present viewer.
- **Desktop** — scrollytelling or deck; more screen for guided narration (Snow Fall).
- **Print** — a first-class target, not an afterthought: a family narrative's most-valued
  render may be a **bound book** (Storyworth, Day One book export); a professional one a
  **PDF packet** (promo packet). Keep the template layer output-format-agnostic.

The web render target (scrollytelling/deck/print) complements the Flutter app (mobile/
desktop feed) — the same selection + narrative graph feeds both.

---

## 6. VR / spatial — one more render adapter

The cross-platform strategy that avoids per-platform native apps and platform lock-in:

- **WebXR as the universal 3D layer.** One web page, **progressively enhanced**: flat and
  responsive on mobile/desktop, and it **requests immersive** when a headset is present
  (visionOS Safari `requestImmersive`; A-Frame / three.js / react-three-fiber run across
  Quest, Vision Pro, and browsers). The same URL degrades gracefully and expands in-headset.
- **Component-based scene graph** (react-three-fiber) mirrors the data-driven model: the
  curated content maps to declarative scene components exactly as it maps to DOM in the 2D
  render. **One content model, two renderers** (DOM + scene graph).
- **`<model-viewer>`** as the lowest-effort spatial artifact: a single declarative tag
  gives mobile AR, desktop orbit, and headset viewing — a spatial object dropped inside an
  otherwise 2D narrative.
- **Immersive album grammar** — panorama-as-environment (wrap the viewer inside a 360/VR180
  memory), spatial photos/video with voice-over and ambient audio (Quest/Vision Pro), and
  authored spatial graphics for narration beats (immersive-documentary grammar).
- **Format interoperability** — standardize on **glTF/USDZ** (3D), **MV-HEVC** (spatial
  video, Apple ↔ Quest compatible), EXIF/pano metadata, so one asset feeds every target
  without re-authoring.

> Cautionary note: **8th Wall (WebAR) is shutting down** — borrow its build-once-deploy-
> everywhere *model* but favor open **WebXR** over any single proprietary platform.

---

## 7. Generation flow (how a presentation is made)

```
  user intent ("prep a narrative for my Acme client review")
        │
        ▼
  SELECTION  ── vector + graph query over Gold ──▶ curated subset of Fragments/Claims
        │
        ▼
  NARRATIVE  ── LLM plots the subset:
               chronological (chapters) OR rubric (scope/impact/leadership),
               each beat linked to evidence Fragments
        │
        ▼
  TEMPLATE   ── user picks a view (deck / scrollytelling / spatial) + theme
        │
        ▼
  RENDER     ── adapter emits for the target device(s):
               DOM (mobile/desktop) · WebXR (headset) · PDF/book (print)
        │
        ▼
  saved as a Presentation (the recipe) — stays live as new fragments arrive
```

The user steers with **high-level knobs** (which subset, which narrative shape, which
template, which mood) — never a timeline editor. Generation does the plotting; the human
does the curation and the framing.
