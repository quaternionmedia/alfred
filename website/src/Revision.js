import m from 'mithril'
import { auth } from './Login'
import { refusalCode } from './Problem'

/**
 * The revision of each project this tab holds, which every save names so the
 * server can refuse one made from an older copy (`project_changed`,
 * docs/api/errors.md). docs/journeys.md, "Saving".
 */

// project id -> the revision read with its timeline, or answered by a save.
const held = new Map()

export const Revision = {
  /** The project whose last save was refused as made from an older copy. */
  refused: null,
  /** The project whose next save overwrites whatever is stored. */
  over: null,

  /** `project` was read, or saved, at `revision`. */
  read: (project, revision) => {
    held.set(project, revision || 0)
    if (Revision.refused === project) Revision.refused = null
    if (Revision.over === project) Revision.over = null
  },

  /** The next save of `project` overwrites what was saved elsewhere. */
  overwrite: project => {
    Revision.over = project
    Revision.refused = null
  },

  /** `PUT path` with `body` as a save of `project`; resolves to the answer. */
  save: (project, path, body) => {
    const names = held.has(project) && Revision.over !== project
    return auth(names ? `${path}?revision=${held.get(project)}` : path, { method: 'PUT', body }).then(
      answer => {
        if (answer && typeof answer.revision === 'number') Revision.read(project, answer.revision)
        return answer
      },
      err => {
        if (refusalCode(err) === 'project_changed') {
          Revision.refused = project
          m.redraw()
        }
        throw err
      }
    )
  },
}

export default Revision
