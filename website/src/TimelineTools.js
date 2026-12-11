import m from 'mithril'
import { message } from 'alertifyjs'
import { Edl, array_move } from './Video'
import { clipSeconds, roll, slide, slip, trim } from './Timing'
import { Player } from './Player'
import { Transcript } from './captions/transcript'
var state = require("./Globals").state

/**
 * The tools beside the timeline.
 *
 * Seven were offered and three worked. Cut, slip, slide and dual roller set
 * `state.tool()` and nothing read it: the clip handlers knew trim and time,
 * and move was Sortable's. Choosing one highlighted it and then every press
 * on a clip did nothing, which is the worst way for a control to fail.
 *
 * All seven work now. The four that change clips -- trim, slip, slide, roll --
 * are drags on a clip, by mouse or by touch, with otto's meaning of a clip: a
 * window from its in-point to its out-point onto a source (Timing.js). A tool
 * that cannot act where it was pressed -- a slide with nothing on one side --
 * says why rather than doing nothing.
 */

/** Split the clip under the playhead, or say why not. */
export function cutAtPlayhead() {
  const at = Edl.time
  if (!Edl.edl.length) {
    message('Nothing on the timeline to cut', 3)
    return false
  }
  const before = Transcript.snapshot()
  const second = Edl.cut(at)
  if (second < 0) {
    message('Too close to the start or end of a clip to cut there', 3)
    return false
  }
  // A cut changes the list under Sortable, so the timeline is redrawn from
  // scratch rather than patched (see Edl.update).
  Edl.update()
  Transcript.remember(before, { what: 'the split' })
  // The playhead stays at the cut, on the second half: its start exactly,
  // not `at`, which a pixel position can leave a hair short of it -- on the
  // end of the first half, where the settings shown would be the wrong clip's.
  Player.seek(Edl.startOf(second))
  return true
}

/**
 * The edits a press on a clip can begin, by tool: each returns a gesture
 * (Timing.js), or `{refusal}` saying why it cannot begin there. `along` is
 * where on the clip the press landed, 0 at its start and 1 at its end.
 */
export const EDITS = {
  // The clip's end follows the pointer.
  trim: ({ index }) => trim(Edl.edl[index]),
  // The clip's picture follows the pointer; its length and place do not move.
  slip: ({ index }) => slip(Edl.edl[index]),
  // The clip follows the pointer, between its neighbours.
  slide: ({ index }) => slide(Edl.edl, index),
  // The cut nearest the press follows the pointer.
  'dual roller': under => roll(Edl.edl, cutNear(under)),
}

/**
 * The cut a roll takes, as the index of the clip before it: the one at this
 * clip's start when pressed on its first half, at its end when on its second
 * -- or the only one there is, at either end of the timeline.
 */
function cutNear({ index, along }) {
  const before = index - 1
  const after = index
  const nearest = along < 0.5 ? before : after
  const other = nearest === before ? after : before
  const exists = at => at >= 0 && at + 1 < Edl.edl.length
  return exists(nearest) ? nearest : other
}

// ---- the tools by keyboard --------------------------------------------------
// The chosen tool acts on the clip under the playhead (docs/tools.md, "Keys").

// One press is a drag this many seconds long; with Shift, the second.
const NUDGE = [0.1, 1]
// Short of a clip's end, which belongs to the clip after it.
const INSIDE = 0.001

/** The clip under the playhead: `{index, into, along}`, or null on an empty timeline. */
function underPlayhead() {
  const index = Edl.current
  const clip = Edl.edl[index]
  if (!clip) return null
  const length = clipSeconds(clip)
  const into = Math.max(0, Math.min(length, Edl.time - Edl.startOf(index)))
  return { index, into, along: length > 0 ? into / length : 0.5 }
}

// What marks a run of presses: one token for each tool on each clip.
const runs = new WeakMap()
function run(tool, clip) {
  if (!runs.has(clip)) runs.set(clip, {})
  const of = runs.get(clip)
  of[tool] = of[tool] || {}
  return of[tool]
}

/** The playhead `into` seconds along clip `index`, and the viewer with it. */
const stayOn = (index, into) =>
  Player.seek(Edl.startOf(index) + Math.max(0, Math.min(into, clipSeconds(Edl.edl[index]) - INSIDE)))

/**
 * The chosen tool's drag on the clip under the playhead, by a key: `direction`
 * -1 is a drag to the left and 1 to the right, `far` the longer one. The
 * playhead stays on what was edited, so the next press goes on with it.
 */
export function nudge(direction, far) {
  const tool = state.tool()
  const under = underPlayhead()
  if (!under) {
    message('Nothing on the timeline to edit', 3)
    return false
  }
  if (tool === 'move') return reorder(under, direction)
  if (!EDITS[tool]) {
    message('Choose Trim, Move, Slip, Slide or Dual roller first: A and D then drag the clip under the playhead', 5)
    return false
  }
  const before = Transcript.mark()
  const edit = EDITS[tool](under)
  if (edit.refusal) {
    message(edit.refusal, 4)
    return false
  }
  if (!edit.apply(direction * NUDGE[far ? 1 : 0])) {
    message(`No further ${direction < 0 ? 'left' : 'right'}: the ${tool} has reached its limit`, 3)
    return false
  }
  // Presses on one clip with one tool are one edit to take back.
  Transcript.follow(before, `the ${tool}`, run(tool, Edl.edl[under.index]))
  if (tool === 'dual roller') Player.seek(Edl.startOf(cutNear(under) + 1))
  else stayOn(under.index, under.into)
  m.redraw()
  return true
}

/** Move: the clip under the playhead goes one place earlier or later. */
function reorder({ index, into }, direction) {
  const to = index + direction
  if (to < 0 || to >= Edl.edl.length) {
    message(`This clip is already ${direction < 0 ? 'first' : 'last'}`, 3)
    return false
  }
  const before = Transcript.mark()
  Edl.edl = array_move(Edl.edl, index, to)
  Transcript.follow(before, 'the move')
  Edl.update()
  stayOn(to, into)
  return true
}

/** Move: the clip under the playhead is removed, as one dragged off the timeline is. */
export function removeUnderPlayhead() {
  const under = underPlayhead()
  if (!under) return false
  const before = Transcript.mark()
  Edl.edl.splice(under.index, 1)
  Transcript.follow(before, 'the clip removed')
  Edl.update()
  Player.seek(Math.min(Edl.time, Edl.duration()))
  return true
}

/** Choose the tool at `place`, counted from 1 as the buttons are laid out. */
export function chooseTool(place) {
  const tool = TOOLS[place - 1]
  if (tool) state.tool(tool.id)
  return Boolean(tool)
}

const TOOLS = [
  { id: 'time', label: 'Time', title: 'time selector', glyph: '|' },
  {
    id: 'trim',
    label: 'Trim',
    title: "trim: drag a clip's end; A and D move the end of the clip under the playhead",
    glyph: '[ ]',
  },
  // `swap_horiz`: the icon font has no `swap_horizontal`. The longer name
  // drew the arrow followed by the letters "ontal", and only a fixed-width
  // box clipping them off kept that from showing.
  {
    id: 'move',
    label: 'Move',
    title:
      'move: drag a clip to another place in the order, or off the timeline to remove it; A and D move the clip under the playhead, Delete removes it',
    icon: 'swap_horiz',
  },
  {
    id: 'cut',
    label: 'Cut',
    title: 'cut: click a clip to split it there, or press S to split at the playhead',
    icon: 'content_cut',
  },
  {
    id: 'slip',
    label: 'Slip',
    title: 'slip: drag a clip to change which part of its source it shows, keeping its length and place; A and D slip the clip under the playhead',
    icon: 'swap_calls',
  },
  {
    id: 'slide',
    label: 'Slide',
    title: 'slide: drag a clip along the timeline between its neighbours, which give and take the time; A and D slide the clip under the playhead',
    icon: 'sync_alt',
  },
  {
    id: 'dual roller',
    label: 'Dual roller',
    title: 'dual roller: drag near a cut to move it, ending one clip and starting the next together; A and D move the cut nearest the playhead',
    icon: 'compare_arrows',
  },
]

/**
 * One tool: a real button.
 *
 * These were `<i>` icons with `role="button"`, which a screen reader announced
 * as buttons that the keyboard could not reach -- no tab stop, and Enter or
 * Space did nothing. A `<button>` is focusable and answers both keys by
 * itself, so the keyboard gets exactly what the pointer gets.
 *
 * Its name is the tool's (`aria-label`); the icon is decoration, hidden from
 * assistive technology, so it does not announce itself as "content_cut". The
 * title stays as the tooltip, which is where a tool explains how to use it.
 */
const ToolButton = {
  view: ({ attrs: { tool } }) => {
    const active = state.tool() === tool.id
    return m(
      'button.tool',
      {
        type: 'button',
        title: tool.title,
        'aria-label': tool.label,
        'data-tool': tool.id,
        class: active ? 'active' : '',
        'aria-pressed': active ? 'true' : 'false',
        onclick: () => state.tool(tool.id),
      },
      tool.icon
        ? m('i.material-icons', { 'aria-hidden': 'true' }, tool.icon)
        : m('span.glyph', { 'aria-hidden': 'true' }, tool.glyph)
    )
  },
}

export default class TimelineTools {
  view() {
    // A group, not a `toolbar`: that role promises arrow keys moving between
    // the tools, and these are reached with Tab like every other control.
    return m(
      'span#TTools.tools.toolcol',
      { role: 'group', 'aria-label': 'Timeline tools' },
      TOOLS.map(tool => m(ToolButton, { tool }))
    )
  }
}
