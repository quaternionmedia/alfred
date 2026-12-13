import m from 'mithril'
import { Player } from './Player'
import { Video, Edl } from './Video'
import { auth } from './Login'
import { message, error } from 'alertifyjs'
import { Resolution, Aspect } from './Resolution'
import { queueRender, renderSize, timelineEdl, timelineRender } from './RenderRequest'
import { requestProblem } from './Problem'
import { Flow } from './Stages'
import { Draft } from './Draft'
import { Revision } from './Revision'
import { Captions } from './captions/store'
import { Transcript } from './captions/transcript'

// `downloadFile(url)` lived here and was never called: an anchor pointed at a
// protected URL cannot carry the session's Authorization header, so it could
// not have downloaded a render if anything had used it. Download.js fetches
// with the session and hands the browser the bytes.

/**
 * A toolbar control: a button drawn as its icon and named by its title, so
 * the keyboard reaches it and a screen reader says it. `disabled` dims it and
 * keeps the title, which then carries the reason; the handler decides what a
 * press does then.
 */
export const control = (icon, { id, title, disabled, onclick, label }) =>
  m(
    `button.control${id ? `#${id}` : ''}`,
    {
      type: 'button',
      title,
      'aria-label': title,
      'aria-disabled': disabled ? 'true' : null,
      class: disabled ? 'disabled' : '',
      onclick,
    },
    label ? m('i.custom', label) : m('i.material-icons', { 'aria-hidden': 'true' }, icon)
  )

export function PlaybackTools() {
  return {
    view() {
      const empty = !Player.playable()
      const seek = (title, icon, to) =>
        control(icon, { title, disabled: empty, onclick: () => Player.seek(to()) })
      return m('#PlaybackTools.tools.toolbar', {}, [
        seek('start', 'first_page', () => 0),
        seek('back 5s', 'fast_rewind', () => Math.max(Edl.time - 5, 0)),
        // The title is the action the press performs, so it changes with it.
        control(Video.paused ? 'play_arrow' : 'pause', {
          id: 'playpause',
          title: empty ? 'nothing on the timeline to play' : Video.paused ? 'play' : 'pause',
          disabled: empty,
          onclick: () => Player.toggle(),
        }),
        seek('forward 5s', 'fast_forward', () => Math.min(Edl.time + 5, Edl.duration())),
        seek('end', 'last_page', () => Edl.duration()),
      ])
    },
  }
}

export function SpeedTools() {
  return {
    view: () =>
      m('.tools.toolbar', {}, [
        control('slow_motion_video', { title: 'slower', onclick: () => Player.slower() }),
        control(null, {
          id: 'speed',
          title: 'reset speed',
          label: Video.speed + 'x',
          onclick: () => Player.resetSpeed(),
        }),
        control('speed', { title: 'faster', onclick: () => Player.faster() }),
      ]),
  }
}

/**
 * Save the timeline on screen to `project`; resolves to the clip count.
 * Used by Autosave.js, and by the Captions panel's Save once the captions
 * moved. Captions and words that moved with the timeline go with it, in one
 * request (docs/captions.md, "Saving").
 *
 * `/project/{id}/timeline`, and with a token. This posted to `/edl` with a
 * bare `m.request` -- no route of that name has ever existed on this server,
 * and no Authorization header would have been sent if it had. So the save
 * button had never once saved anything, and said nothing when it failed: the
 * response was parsed inside a `.then` with no `.catch`, so the rejection
 * went nowhere.
 *
 * The timeline as a render receives it (contract M4): every clip placed by an
 * explicit start, its fades explicit, its window in step with its length --
 * built by the same function, so a saved project renders as this editor
 * renders it, from here or from anything else that reads `project.edl`. This
 * sent the raw clips, view bookkeeping (`i`) included, with no starts:
 * rendered as saved, they stacked at second 0.
 */
export function saveTimeline(project) {
  const edl = timelineEdl(Edl.edl)
  const together = Transcript.moved(project)
  const saving = together
    ? withCaptions(project, edl)
    : Revision.save(project, `/project/${project}/timeline`, edl)
  return saving.then(updated => {
    // The project list shows clip counts and lengths.
    if (updated && updated._id) {
      Flow.projects = Flow.projects.map(p => (p._id === updated._id ? updated : p))
    } else if (together) {
      Flow.projects = Flow.projects.map(p => (p._id === project ? { ...p, edl } : p))
    }
    // What was saved is no longer a draft (Draft.js).
    Draft.saved(project, edl.clips)
    return edl.clips.length
  })
}

/** A refusal the page makes itself, read as the server's are (`requestProblem`). */
const refused = detail => Object.assign(new Error(detail), { response: { detail } })

/** The timeline, the captions and the words: one `PUT /project/{id}/captions`. */
function withCaptions(project, edl) {
  if (Captions.projectId !== project || !Captions.loaded) {
    return Promise.reject(refused('the captions, which moved with the timeline, are not loaded'))
  }
  const problem = Captions.problems().find(Boolean)
  if (problem) {
    return Promise.reject(
      refused(`fix the caption marked in the Captions panel first (${problem.toLowerCase()})`)
    )
  }
  const body = { ...Captions.body(), timeline: edl }
  const words = Transcript.wordsToSave()
  if (words) body.words = words
  Captions.busy = 'save'
  return Revision.save(project, `/project/${project}/captions`, body)
    .then(answer => {
      Captions.answered(project, answer)
      Transcript.saved()
      return null
    })
    .finally(() => {
      Captions.busy = null
    })
}

export function ProjectTools() {
  let rendering = false

  return {
    view: () => {
      const project = m.route.param('project')
      const clips = Edl.edl.length
      // The size the Render stage would offer for this project, so the two
      // ways of rendering agree -- and the title says what it will be, since
      // this button has no fields of its own to show it.
      const size = renderSize(Flow.project())

      // Why rendering is unavailable, or null when it is available.
      const cannotRender = !project
        ? 'Select a project before rendering'
        : !clips
          ? 'Nothing on the timeline to render'
          : null

      return m('.tools.toolbar', {}, [
        control(rendering ? 'hourglass_top' : 'file_upload', {
          id: 'render-timeline',
          title: cannotRender || `Render this timeline at ${size.width}×${size.height}`,
          disabled: Boolean(cannotRender),
          onclick: () => {
            if (cannotRender || rendering) return
            rendering = true
            // The Render stage's request, built by the same function.
            //
            // This sent the project and size as query parameters, which
            // `POST /render` never reads -- it takes the body -- so every
            // render from this button came out at the 1920x1080 default with
            // no project, and its clips without starts, stacked at second 0.
            queueRender(
              timelineRender({
                project: Flow.project(),
                projectId: project,
                ...size,
              })
            )
              .then(() => {
                rendering = false
                message('Added to the render queue', 5)
                // Already on Deliver means no remount to reload the list.
                Flow.loadRenders()
                // Into the flow, not to the retired `/renders` route.
                m.route.set('/', { stage: 'deliver', project })
              })
              .catch(e => {
                rendering = false
                const why = requestProblem(e)
                error(
                  why ? `Could not queue the render: ${why}` : 'Could not queue the render',
                  6
                )
                m.redraw()
              })
          },
        }),
      ])
    },
  }
}
