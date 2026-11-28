/**
 * How a job's timeline is laid along a strip.
 *
 * Presentation only: the server has already decided where every picture falls
 * (`position`, `stage`, `progress`, `offset_seconds`), what the stages and the
 * gaps are, and what each rests on. This turns those seconds into percents of
 * the strip's width and sorts the pictures into the strip and the three places
 * outside it, and the recordings into a track of their own, a row a camera. It
 * decides nothing about the job.
 */

const seconds = (later, earlier) => (Date.parse(later) - Date.parse(earlier)) / 1000

/** `value` as a percent of `span`, kept inside the strip. */
const percent = (value, span) => Math.min(100, Math.max(0, (value / span) * 100))

/**
 * The strip's parts, from `GET /workshop/jobs/{id}/timeline` and `.../report`.
 *
 * `span` is the job's own length when it has ended, and else as far as
 * anything of it reaches (a job still running has no end yet).
 */
export function layout(timeline, report) {
  const job = timeline.job
  const during = timeline.entries.filter(e => e.position === 'during')
  const stills = during.filter(e => e.kind !== 'recording')
  const recorded = during.filter(e => e.kind === 'recording')
  const reach = Math.max(
    1,
    job.seconds || 0,
    ...during.map(e => (e.offset_seconds || 0) + (e.duration || 0)),
    ...timeline.stages.map(s => (s.until ? seconds(s.until, job.started_at) : 0))
  )
  const span = job.seconds || reach
  const cameras = [...new Set(recorded.map(camera))].sort()
  const stretch = (from, until) => ({ left: percent(from, span), width: percent(until, span) - percent(from, span) })
  return {
    span,
    stages: timeline.stages.map(stage => {
      const from = seconds(stage.from, job.started_at)
      const until = stage.until ? seconds(stage.until, job.started_at) : span
      return {
        ...stage,
        left: percent(from, span),
        width: Math.max(0.5, percent(until, span) - percent(from, span)),
      }
    }),
    marks: stills.map(entry => ({ ...entry, left: percent(entry.offset_seconds, span) })),
    gaps: ((report && report.gaps) || []).map(gap => ({
      ...gap,
      ...stretch(seconds(gap.from, job.started_at), seconds(gap.until, job.started_at)),
    })),
    // Each segment where it ran, in its camera's row; a segment of no length is a sliver.
    cameras,
    recordings: recorded.map(entry => {
      const row = cameras.indexOf(camera(entry))
      const placed = stretch(entry.offset_seconds, entry.offset_seconds + (entry.duration || 0))
      return {
        ...entry,
        ...placed,
        width: Math.max(0.3, placed.width),
        top: (row * 100) / cameras.length,
        height: 100 / cameras.length,
      }
    }),
    unrecorded: ((report && report.recordings && report.recordings.unrecorded) || []).map(gap => ({
      ...gap,
      ...stretch(seconds(gap.from, job.started_at), seconds(gap.until, job.started_at)),
    })),
    before: timeline.entries.filter(e => e.position === 'before'),
    after: timeline.entries.filter(e => e.position === 'after'),
    unknown: timeline.entries.filter(e => e.position === 'unknown'),
  }
}

/** The camera a recording is of, by name. */
export const camera = entry => (entry.camera && entry.camera.name) || 'unnamed'

/** A length of time as a person reads it: `1 h 02 min`, `4 min 05 s`, `12 s`. */
export function duration(total) {
  if (total === null || total === undefined) return 'not yet'
  const whole = Math.round(total)
  const h = Math.floor(whole / 3600)
  const min = Math.floor((whole % 3600) / 60)
  const s = whole % 60
  if (h) return `${h} h ${String(min).padStart(2, '0')} min`
  if (min) return `${min} min ${String(s).padStart(2, '0')} s`
  return `${s} s`
}

/** Where on the job's clock a picture stands, as a person reads it. */
export function when(entry) {
  if (entry.at === null) return 'no time'
  const offset = entry.offset_seconds
  const sign = offset < 0 ? '−' : '+'
  return `${sign}${duration(Math.abs(offset))}`
}

/** What a mark says when it is pointed at: the stage and progress at that moment. */
export function say(entry) {
  if (entry.kind === 'recording') {
    const length = entry.duration ? duration(entry.duration) : 'no length the hub gave'
    return `${camera(entry)}: ${length} from ${when(entry)}, begun in ${entry.stage || 'a stage not known'}`
  }
  const where = entry.stage
    ? `${entry.stage}${entry.progress === null ? '' : `, ${Math.round(entry.progress * 100)} %`}`
    : { before: 'before the job', after: 'after the job', unknown: 'no time known' }[entry.position] ||
      'stage not known'
  return `${entry.name}: ${when(entry)}, ${where} (${entry.time_basis || 'no time'})`
}
