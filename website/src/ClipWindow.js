/**
 * A clip's window arithmetic; `cutRanges` for editing by text; `followClips` for the
 * timeline tools, and `revealed` and `saidOnto` for the material they show.
 * Imports nothing, so its tests run in Node (e2e/cut-ranges.spec.js, e2e/follow-clips.spec.js).
 * The server holds the same arithmetic in Python (alfred/core/utils/cut.py); the fixtures
 * under tests/fixtures/ hold the two equal (e2e/cut-fixtures.spec.js, tests/unit/test_cut.py).
 * Timing.js re-exports it.
 */

// The shortest a clip may be made, in seconds. A trim, a cut or a roll that
// would leave less leaves this much: a sliver nobody can see or select is a
// near-empty layer for the renderer.
export const SHORTEST = 0.1

/** Seconds, to the millisecond: what is stored, so sums do not drift. */
export const toMs = s => Math.round(s * 1000) / 1000

/** Seconds a clip occupies on the timeline. One rule, shared by playback and
 * by everything sent to the server (see Video.js). */
export const clipSeconds = c => (c ? Number(c.duration) || 0 : 0)

/** Where in its source a clip starts playing, in seconds. */
export const inOf = clip => (clip ? Number(clip.inpoint) || 0 : 0)

const MEDIA = new Set(['video', 'audio'])

/** A still picture: a length, but no position in a source to move. */
export const isStill = clip => Boolean(clip) && clip.type === 'image'

/** Whether a clip carries a window that its length has to be kept in step with. */
export function windowed(clip) {
  if (!clip) return false
  return MEDIA.has(clip.type) || clip.inpoint != null || clip.outpoint != null
}

/**
 * Give a clip its window: start `inpoint` seconds into its source, and play
 * for `length` seconds.
 *
 * Writes `duration`, and -- for a clip that has a window, or is given one by
 * starting past 0 -- `inpoint` and `outpoint` with them, so the three always
 * agree. A template starting at 0 with no window keeps none: it is the same
 * clip either way, and an unchanged clip should not change shape.
 */
export function place(clip, inpoint, length) {
  const seconds = toMs(Math.max(0, length))
  clip.duration = seconds
  const still = isStill(clip)
  const from = toMs(Math.max(0, inpoint))
  if (!windowed(clip) && (still || from === 0)) return clip
  // A picture's in-point means nothing; one it already carries is kept as it
  // is, and only the out-point follows the length.
  const start = still ? inOf(clip) : from
  clip.inpoint = start
  clip.outpoint = toMs(start + seconds)
  return clip
}

// otto's default fade for a clip, in seconds -- which the API also writes
// onto every clip it stores, whether or not anyone chose it.
export const MODEL_FADE = 1

/**
 * A clip's fade as it renders: none, unless one was chosen. The render
 * request sends it (RenderRequest.js) and the FX lane draws it (lanes/arith.js).
 *
 * The editor plays its timeline as hard cuts. otto fades every clip in and
 * out over a second unless told otherwise, so clips placed end to end would
 * render with a dip to black at every cut that the preview never showed. So
 * a clip with no fade goes out with 0.
 *
 * "No fade" includes a fade of exactly otto's default. The project routes
 * stored clips through otto's model, which filled in the default, so a clip
 * loaded from a project saved before saves went through `timelineEdl` carries
 * `fadeIn: 1` and `fadeOut: 1` that nobody set -- indistinguishable from a
 * chosen one-second fade, and far more likely. Any other value was chosen by
 * someone, and is kept. Saves write the explicit 0 now, so a project once
 * saved from here no longer depends on this guess.
 */
export function chosenFade(value) {
  if (value === undefined || value === null || value === '') return 0
  const seconds = Number(value)
  if (!Number.isFinite(seconds) || seconds === MODEL_FADE) return 0
  return Math.max(0, seconds)
}

// ---- cutting time out -------------------------------------------------------

/** Where a placed clip starts on the output: its `start`, absent as 0. */
const startOf = clip => Number(clip && clip.start) || 0

/** Where a timeline of placed clips ends: where the last of them ends. */
export function timelineEnd(clips) {
  return (clips || []).reduce(
    (end, clip) => (clip ? Math.max(end, startOf(clip) + clipSeconds(clip)) : end),
    0
  )
}

/** `ranges` clamped to [0, end], to the ms, empty ones dropped, sorted, overlaps merged. */
export function cutSpans(ranges, end) {
  const spans = []
  for (const range of ranges || []) {
    const [a, b] = Array.isArray(range) ? range : [range && range.start, range && range.end]
    const from = toMs(Math.max(0, Number(a)))
    const to = toMs(Math.min(Number(end) || 0, Number(b)))
    if (!Number.isFinite(from) || !Number.isFinite(to) || toMs(to - from) <= 0) continue
    spans.push([from, to])
  }
  spans.sort((x, y) => x[0] - y[0])
  const merged = []
  for (const [from, to] of spans) {
    const last = merged[merged.length - 1]
    if (last && from <= last[1]) last[1] = Math.max(last[1], to)
    else merged.push([from, to])
  }
  return merged
}

/** How many seconds of `spans` lie before `t`. */
const cutBefore = (t, spans) =>
  spans.reduce((sum, [from, to]) => sum + Math.max(0, Math.min(t, to) - from), 0)

/** Where second `t` lands once `spans` are cut; inside a span, at its start. */
const moved = (t, spans) => toMs(t - cutBefore(t, spans))

/** The stretches of `[from, to)` outside every span. */
function outside(from, to, spans) {
  const parts = []
  let at = from
  for (const [a, b] of spans) {
    if (b <= at) continue
    if (a >= to) break
    if (a > at) parts.push([at, a])
    at = Math.max(at, b)
    if (at >= to) break
  }
  if (at < to) parts.push([at, to])
  return parts.filter(([a, b]) => toMs(b - a) > 0)
}

/** A copy of a clip, settings and all, without the view's index. */
const copy = clip => {
  const { i, ...rest } = JSON.parse(JSON.stringify(clip))
  return rest
}

/** An item's times as numbers, or null while one is not (a caption being typed). */
function timesOf(item) {
  const start = item.start === '' ? NaN : Number(item.start)
  const end = item.end === '' ? NaN : Number(item.end)
  return Number.isFinite(start) && Number.isFinite(end) ? [start, end] : null
}

/** `item` at `[from, to]`: itself when that is where it is. */
const at = (item, from, to) =>
  Number(item.start) === from && Number(item.end) === to ? item : { ...item, start: from, end: to }

/**
 * A caption or word after the cut: moved and trimmed, or null when nothing is left.
 * Zero-length: gone if inside a span, edges included. Non-numeric times: left as is.
 */
export function afterCut(item, spans) {
  const times = timesOf(item)
  if (!times) return item
  const [start, end] = times
  if (end === start && spans.some(([a, b]) => a <= start && start <= b)) return null
  const from = moved(start, spans)
  const to = moved(end, spans)
  if (end > start && toMs(to - from) <= 0) return null
  return at(item, from, to)
}

// ---- a caption's words ------------------------------------------------------

// The longest a caption's text may be (alfred/core/models/captions.py).
const CAPTION_CHARS = 500

const middle = ([start, end]) => (start + end) / 2

/**
 * Captions after an edit, their text rewritten where they lost words.
 * `captions[i]` became `moved[i]`, `words[j]` became `kept[j]`; null is gone.
 * A caption's words: those whose middle lies in it. Lost some: says the rest, by spaces.
 * Lost all: null. Lost none, or held none: as moved. Rules: docs/captions.md, "Editing by text".
 */
export function retext(captions, moved, words, kept) {
  // Words by middle, for a binary search per caption.
  const order = []
  ;(words || []).forEach((word, j) => {
    const times = timesOf(word)
    if (times) order.push([middle(times), j])
  })
  order.sort((x, y) => x[0] - y[0])
  const firstFrom = t => {
    let lo = 0
    let hi = order.length
    while (lo < hi) {
      const mid = (lo + hi) >> 1
      if (order[mid][0] < t) lo = mid + 1
      else hi = mid
    }
    return lo
  }
  return (captions || []).map((caption, i) => {
    const after = moved[i]
    const times = timesOf(caption)
    if (!after || !times) return after
    const members = []
    for (let k = firstFrom(times[0]); k < order.length && order[k][0] <= times[1]; k++) {
      members.push(order[k][1])
    }
    if (!members.length) return after
    const span = timesOf(after)
    // Survived, and still under the caption (a move can take a word elsewhere).
    const left = members.filter(j => {
      const word = kept[j] && timesOf(kept[j])
      return word && span && word[0] <= span[1] && word[1] >= span[0]
    })
    if (left.length === members.length) return after
    if (!left.length) return null
    left.sort((a, b) => Number(kept[a].start) - Number(kept[b].start) || a - b)
    const text = left.map(j => String(kept[j].text).trim()).join(' ')
    return { ...after, text: text.slice(0, CAPTION_CHARS).trim() }
  })
}

/**
 * Cut `ranges` ([start, end] pairs, any order) out of `{clips, captions, words}`.
 * Clips are placed by `start`, on any number of tracks. Pure: returns
 * `{clips, captions, words, removed, spans, rewritten, dropped}`, the last two the
 * count of captions whose text changed and of captions gone.
 * Rules: docs/captions.md, "Editing by text".
 */
export function cutRanges({ clips = [], captions = [], words = [] } = {}, ranges = []) {
  const present = (clips || []).filter(Boolean)
  const spans = cutSpans(ranges, timelineEnd(present))
  const removed = toMs(spans.reduce((sum, [a, b]) => sum + (b - a), 0))
  const kept = []
  for (const clip of present) {
    const start = startOf(clip)
    const length = clipSeconds(clip)
    const end = start + length
    const parts = length > 0 ? outside(start, end, spans) : [[start, start]]
    // Untouched: same clip, moved.
    if (parts.length === 1 && parts[0][0] === start && parts[0][1] === end) {
      kept.push({ ...copy(clip), start: moved(start, spans) })
      continue
    }
    for (const [from, to] of parts) {
      const part = copy(clip)
      place(part, isStill(clip) ? inOf(clip) : inOf(clip) + (from - start), to - from)
      part.start = moved(from, spans)
      // Hard edit at a cut.
      if (from > start) part.fadeIn = 0
      if (to < end) part.fadeOut = 0
      kept.push(part)
    }
  }
  const cut = items => (items || []).map(item => afterCut(item, spans))
  const keptWords = cut(words)
  const keptCaptions = retext(captions, cut(captions), words, keptWords)
  return {
    clips: kept,
    captions: keptCaptions.filter(Boolean),
    words: keptWords.filter(Boolean),
    removed,
    spans,
    rewritten: keptCaptions.filter((c, i) => c && c.text !== captions[i].text).length,
    dropped: keptCaptions.filter(c => !c).length,
  }
}

// ---- following an edit made with the timeline tools -------------------------

/** A placed clip's window: where it starts, where in its source, and for how long. */
const windowOf = clip => ({ start: startOf(clip), from: inOf(clip), length: clipSeconds(clip) })

/**
 * What an edit kept of the timeline: `{from, to, at, place}`, old [from, to) now starting
 * at `at`, in the edited timeline's clip `place`. Lineage by `key`; the common part of a
 * clip's source windows is what it kept. Past the old end: left where it is.
 */
function keptPieces(before, after) {
  const places = new Map()
  after.forEach((clip, n) => places.set(clip.key, n))
  const pieces = []
  for (const clip of before) {
    const n = places.get(clip.key)
    if (n === undefined || clip.key === undefined || clip.key === null) continue
    const was = windowOf(clip)
    const now = windowOf(after[n])
    const lo = Math.max(was.from, now.from)
    const hi = Math.min(was.from + was.length, now.from + now.length)
    if (toMs(hi - lo) <= 0) continue
    pieces.push({
      from: was.start + lo - was.from,
      to: was.start + hi - was.from,
      at: now.start + lo - now.from,
      place: n,
    })
  }
  const end = timelineEnd(before)
  pieces.push({ from: end, to: Infinity, at: end, place: after.length })
  return pieces.sort((x, y) => x.from - y.from)
}

/**
 * A caption or word through `pieces`: null when none of it was kept. Its parts that
 * still follow each other, in the same or neighbouring clips, stay one; else it keeps
 * its longest such run. A moment goes with the piece holding it. Non-numeric: as is.
 */
function through(item, pieces) {
  const times = timesOf(item)
  if (!times) return item
  const [start, end] = times
  if (end <= start) {
    const piece = pieces.find(p => p.from <= start && start < p.to)
    if (!piece) return null
    const t = toMs(piece.at + start - piece.from)
    return at(item, t, t)
  }
  let best = null
  let run = null
  for (const p of pieces) {
    if (p.to <= start || p.from >= end) continue
    const a = p.at + Math.max(start, p.from) - p.from
    const b = p.at + Math.min(end, p.to) - p.from
    if (toMs(b - a) <= 0) continue
    const follows =
      run && a >= run.end - 0.0005 && (p.place === run.place || p.place === run.place + 1)
    if (follows) {
      run.end = b
      run.place = p.place
      run.length += b - a
    } else {
      run = { start: a, end: b, place: p.place, length: b - a }
    }
    // To the ms: a tie is a tie, and the first said wins it.
    if (!best || toMs(run.length) > toMs(best.length)) best = run
  }
  return best ? at(item, toMs(best.start), toMs(best.end)) : null
}

/**
 * Captions and words after an edit with the timeline tools: they follow the picture.
 * `before`, `after`: placed clips (`start`, `duration`, `inpoint`, `type`), each with a
 * `key` naming the clip it is, the same before and after. A clip with no partner is
 * new, or gone. Pure: returns `{captions, words}`, words in timeline order, captions in
 * the order given. Rules: docs/captions.md, "Words follow the picture".
 */
export function followClips({ before = [], after = [], captions = [], words = [] } = {}) {
  const placed = clips =>
    (clips || []).filter(Boolean).sort((x, y) => startOf(x) - startOf(y))
  const pieces = keptPieces(placed(before), placed(after))
  const keptWords = (words || []).map(word => through(word, pieces))
  const keptCaptions = retext(
    captions,
    (captions || []).map(caption => through(caption, pieces)),
    words,
    keptWords
  )
  // A move can put later speech first; stable, so equal starts keep their order.
  const ordered = keptWords
    .map((word, j) => [word, j])
    .filter(([word]) => word)
    .sort(([x, i], [y, j]) => Number(x.start) - Number(y.start) || i - j)
    .map(([word]) => word)
  return { captions: keptCaptions.filter(Boolean), words: ordered }
}

// ---- what an edit shows that the timeline held no words for ----------------

/**
 * The stretches of files an edit with the tools shows that the timeline did
 * not show before: for each clip after it that plays a file, the part of its
 * window now that its window before did not hold, and the whole of a clip
 * that is new. `before`, `after`: placed clips as `followClips` takes them,
 * each with the `name` of its file. Each `{key, name, start, end}`, in the
 * file's seconds, to the millisecond.
 */
export function revealed(before = [], after = []) {
  const was = new Map()
  for (const clip of before || []) {
    if (clip && clip.key !== undefined && clip.key !== null) was.set(clip.key, clip)
  }
  const shown = []
  for (const clip of after || []) {
    if (!clip || !MEDIA.has(clip.type) || !clip.name) continue
    const from = inOf(clip)
    const to = from + clipSeconds(clip)
    const old = was.get(clip.key)
    const parts = []
    const a = old ? Math.max(from, inOf(old)) : to
    const b = old ? Math.min(to, inOf(old) + clipSeconds(old)) : to
    if (!old || b - a <= 0) parts.push([from, to])
    else parts.push([from, a], [b, to])
    for (const [start, end] of parts) {
      if (toMs(end - start) > 0) {
        shown.push({ key: clip.key, name: clip.name, start: toMs(start), end: toMs(end) })
      }
    }
  }
  return shown
}

/**
 * What was said over a stretch an edit showed, put onto the timeline where
 * the clip plays it now. `stretch`: `{start, end, words, captions}` in the
 * file's seconds, as `POST /project/{id}/captions/said` answers; `clip`:
 * `{start, inpoint, duration}` as the clip is placed now; `held`: the
 * timeline's `{words, captions}`. Answers `{words, captions}` to add: those
 * whose middle is in the stretch and the clip's window, in timeline seconds
 * and cut to them, none over a word or a caption already held; each word's
 * stretch of speech numbered on from `segmentFrom`, in the order it comes.
 */
export function saidOnto(stretch, clip, held = {}, segmentFrom = 0) {
  const offset = Number(clip.start) - inOf(clip)
  const lo = Math.max(Number(stretch.start), inOf(clip))
  const hi = Math.min(Number(stretch.end), inOf(clip) + clipSeconds(clip))
  if (!(toMs(hi - lo) > 0)) return { words: [], captions: [] }
  const middleIn = item => {
    const middle = (Number(item.start) + Number(item.end)) / 2
    return lo <= middle && middle < hi
  }
  const onto = item => ({
    start: toMs(Math.max(Number(item.start), lo) + offset),
    end: toMs(Math.min(Number(item.end), hi) + offset),
  })
  const over = (list, start, end) =>
    (list || []).some(x => {
      const a = Number(x.start)
      const b = Number(x.end)
      return end > start ? Math.min(b, end) - Math.max(a, start) > 0.0005 : a <= start && start < b
    })
  const segments = new Map()
  const segmentOf = segment => {
    const known = segment === undefined || segment === null ? 'none' : segment
    if (!segments.has(known)) segments.set(known, segmentFrom + segments.size)
    return segments.get(known)
  }
  const words = (stretch.words || [])
    .filter(middleIn)
    .map(word => ({ ...word, ...onto(word), segment: segmentOf(word.segment) }))
    .filter(word => !over(held.words, word.start, word.end))
  const captions = (stretch.captions || [])
    .filter(middleIn)
    .map(caption => ({ ...caption, ...onto(caption) }))
    .filter(caption => caption.end > caption.start && !over(held.captions, caption.start, caption.end))
  return { words, captions }
}
