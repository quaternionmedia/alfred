/**
 * How a job's timeline is laid along a strip.
 *
 * Presentation only: the server has already decided where every picture falls
 * (`position`, `stage`, `progress`, `offset_seconds`), what the stages and the
 * gaps are, and what each rests on. This turns those seconds into percents of
 * the strip's width and sorts the pictures into the strip and the three places
 * outside it. It decides nothing about the job.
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
  const reach = Math.max(
    1,
    job.seconds || 0,
    ...during.map(e => e.offset_seconds || 0),
    ...timeline.stages.map(s => (s.until ? seconds(s.until, job.started_at) : 0))
  )
  const span = job.seconds || reach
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
    marks: during.map(entry => ({ ...entry, left: percent(entry.offset_seconds, span) })),
    gaps: ((report && report.gaps) || []).map(gap => {
      const from = seconds(gap.from, job.started_at)
      const until = seconds(gap.until, job.started_at)
      return { ...gap, left: percent(from, span), width: percent(until, span) - percent(from, span) }
    }),
    before: timeline.entries.filter(e => e.position === 'before'),
    after: timeline.entries.filter(e => e.position === 'after'),
    unknown: timeline.entries.filter(e => e.position === 'unknown'),
  }
}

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
  const where = entry.stage
    ? `${entry.stage}${entry.progress === null ? '' : `, ${Math.round(entry.progress * 100)} %`}`
    : { before: 'before the job', after: 'after the job', unknown: 'no time known' }[entry.position] ||
      'stage not known'
  return `${entry.name}: ${when(entry)}, ${where} (${entry.time_basis || 'no time'})`
}
