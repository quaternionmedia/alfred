import m from 'mithril'
import './styles/workshop.scss'
import { auth } from './Login'
import { camera, duration, layout, say, when } from './workshopStrip'

/**
 * The workshop: the jobs alfred has watched, and one job's record.
 *
 * The route `/workshop` (docs/workshop.md). A list of the jobs `GET /workshop`
 * says it knows, and for the one chosen its timeline as a strip -- the stages
 * along it, each picture where it falls, the stretches with no picture shown
 * as gaps, and each camera's recorded segments in a track of their own -- with
 * the report beside it, its sentence first. Everything is the server's: nothing
 * here computes a stage, a position or a count (workshopStrip.js only sizes
 * them). The page reads and asks nothing of the workshop but those routes.
 */

// How often the list is read again while the page is open, milliseconds.
const EVERY_MS = 10 * 1000

const Workshop = {
  state: null,
  error: null,
  chosen: null,
  timeline: null,
  report: null,
  problem: null,
  timer: null,

  load: () =>
    auth('/workshop').then(
      state => {
        Workshop.state = state
        Workshop.error = null
      },
      e => {
        Workshop.error = (e && e.response && e.response.detail) || 'The workshop could not be read.'
      }
    ),

  open: id => {
    Workshop.chosen = id
    Workshop.timeline = Workshop.report = Workshop.problem = null
    return Promise.all([
      auth(`/workshop/jobs/${encodeURIComponent(id)}/timeline`),
      auth(`/workshop/jobs/${encodeURIComponent(id)}/report`),
    ]).then(
      ([timeline, report]) => {
        if (Workshop.chosen !== id) return
        Workshop.timeline = timeline
        Workshop.report = report
      },
      e => {
        if (Workshop.chosen !== id) return
        Workshop.problem = (e && e.response && e.response.detail) || 'That job could not be read.'
      }
    )
  },
}

const Status = {
  view: () => {
    const s = Workshop.state
    if (Workshop.error) return m('p.workshop-note#workshop-status', Workshop.error)
    if (!s) return m('p.workshop-note#workshop-status', 'Reading the workshop…')
    if (!s.configured)
      return m('p.workshop-note#workshop-status', [
        'No workshop is watched. ',
        s.problem,
      ])
    return m('p.workshop-note#workshop-status', [
      `Watching ${s.hub}: `,
      s.reachable === false
        ? `it does not answer (${s.last_error}). `
        : s.reachable
        ? 'it answers. '
        : 'not read yet. ',
      s.faults ? `alfred's watching has stopped: ${s.faults} cycle${s.faults === 1 ? '' : 's'} in a row ended in a fault (${s.last_error}). ` : '',
      s.following ? 'The stream is open. ' : '',
      `${s.pictures_known} pictures listed. `,
      s.recordings_error
        ? `The recordings did not read (${s.recordings_error}). `
        : s.recordings_known === null || s.recordings_known === undefined
        ? 'The hub keeps no recordings. '
        : `${s.recordings_known} recorded segments listed. `,
      s.store_error ? `Not kept: ${s.store_error}. ` : '',
      s.jobs_not_taken ? `${s.jobs_not_taken} job${s.jobs_not_taken === 1 ? '' : 's'} could not be taken. ` : '',
    ])
  },
}

const said = (state, id) => {
  const r = state.reports[id]
  if (!r) return ''
  const word = r.state === 'refused' ? `refused (${r.status || '—'})` : r.state.replace('_', ' ')
  const again = n => (n ? `, said again ${n === 1 ? 'once' : `${n} times`}` : '')
  // The report the hub holds, apart from a later try to say it again that did not land.
  if (r.state !== 'posted' && r.held) return `posted${again(r.held.revisions)}; a try to say it again ${word}`
  return `${word}${again(r.revisions)}`
}

/** Seconds as a person reads them, or a dash where they are not known. */
const known = value => (value === null || value === undefined ? '—' : duration(value))

const Jobs = {
  view: () => {
    const s = Workshop.state
    if (!s || !s.jobs.length)
      return m('p.workshop-note#workshop-jobs-empty', s && s.configured ? 'The hub has told alfred of no job yet.' : '')
    return m('table#workshop-jobs', [
      m('thead', m('tr', ['Job', 'Machine', 'Site', 'Outcome', 'Length', 'Said to the hub'].map(h => m('th', h)))),
      m(
        'tbody',
        s.jobs.map(job =>
          m(
            'tr.workshop-job',
            { key: job.id, 'data-job': job.id, class: job.id === Workshop.chosen ? 'chosen' : '' },
            [
              m(
                'td',
                m(
                  'button.workshop-open',
                  { type: 'button', 'aria-pressed': job.id === Workshop.chosen ? 'true' : 'false', onclick: () => Workshop.open(job.id) },
                  job.part ? `${job.part} — ${job.id}` : job.id
                )
              ),
              m('td', job.machine || ''),
              m('td', job.site || ''),
              m('td', job.running ? 'running' : job.outcome),
              m('td', duration(job.seconds)),
              m('td', said(s, job.id)),
            ]
          )
        )
      ),
    ])
  },
}

const Outside = {
  view: ({ attrs: { title, entries, id } }) =>
    entries.length
      ? m(`.workshop-outside#${id}`, [
          m('h4', `${title} (${entries.length})`),
          m('ul', entries.map(e => m('li', { 'data-position': e.position, title: say(e) }, `${e.name} · ${when(e)}`))),
        ])
      : null,
}

const Strip = {
  view: ({ attrs: { timeline, report } }) => {
    const l = layout(timeline, report)
    return m('.workshop-strip#workshop-strip', [
      m('.strip-label', 'Stages'),
      m(
        '.strip-stages',
        l.stages.map(stage =>
          m(
            '.strip-stage',
            {
              class: `${stage.stage ? '' : 'unread '}basis-${stage.basis || 'none'}`,
              style: { left: `${stage.left}%`, width: `${stage.width}%` },
              'data-stage': stage.stage || 'not read',
              title: `${stage.stage || 'time nobody read'}: ${duration(stage.seconds)}${
                stage.basis ? ` (from ${stage.basis})` : ''
              }`,
            },
            stage.stage || '—'
          )
        )
      ),
      m('.strip-label', 'Pictures in the job'),
      m('.strip-track', [
        l.gaps.map(gap =>
          m('.strip-gap', {
            style: { left: `${gap.left}%`, width: `${gap.width}%` },
            title: `no picture for ${duration(gap.seconds)}`,
            'data-gap': gap.seconds,
          })
        ),
        l.marks.map(mark =>
          m('.strip-mark', {
            key: mark.path || mark.name,
            style: { left: `${mark.left}%` },
            'data-position': mark.position,
            'data-stage': mark.stage || '',
            title: say(mark),
          })
        ),
      ]),
      l.recordings.length || l.unrecorded.length
        ? [
            m('.strip-label', `Recorded${l.cameras.length ? `: ${l.cameras.join(', ')}` : ''}`),
            m('.strip-track.strip-recorded#workshop-recorded', [
              l.unrecorded.map(gap =>
                m('.strip-unrecorded', {
                  style: { left: `${gap.left}%`, width: `${gap.width}%` },
                  title: `no camera recorded ${duration(gap.seconds)}`,
                  'data-gap': gap.seconds,
                })
              ),
              l.recordings.map(segment =>
                m('.strip-recording', {
                  key: segment.path,
                  class: `cam-${l.cameras.indexOf(camera(segment)) % 4}`,
                  style: {
                    left: `${segment.left}%`,
                    width: `${segment.width}%`,
                    top: `${segment.top}%`,
                    height: `${segment.height}%`,
                  },
                  'data-camera': camera(segment),
                  'data-stage': segment.stage || '',
                  title: say(segment),
                })
              ),
            ]),
          ]
        : null,
      m('.strip-scale', [m('span', '0'), m('span', duration(l.span))]),
      m(Outside, { title: 'Before the job', entries: l.before, id: 'workshop-before' }),
      m(Outside, { title: 'After the job', entries: l.after, id: 'workshop-after' }),
      m(Outside, { title: 'No time known', entries: l.unknown, id: 'workshop-unknown' }),
      m('table#workshop-entries', [
        m('thead', m('tr', ['Picture', 'Place', 'At', 'Stage', 'Progress', 'Time rests on'].map(h => m('th', h)))),
        m(
          'tbody',
          timeline.entries
            .filter(e => e.kind !== 'recording')
            .map(e =>
              m('tr.workshop-entry', { 'data-position': e.position }, [
                m('td', e.name),
                m('td', e.position),
                m('td', when(e)),
                m('td', e.stage || ''),
                m('td', e.progress === null ? '' : `${Math.round(e.progress * 100)} %`),
                m('td', e.time_basis || ''),
              ])
            )
        ),
      ]),
      l.recordings.length
        ? m('table#workshop-recordings', [
            m('thead', m('tr', ['Segment', 'Camera', 'At', 'Length', 'Begun in'].map(h => m('th', h)))),
            m(
              'tbody',
              l.recordings.map(e =>
                m('tr.workshop-recording', { key: e.path, 'data-camera': camera(e) }, [
                  m('td', e.name),
                  m('td', camera(e)),
                  m('td', when(e)),
                  m('td', e.duration ? duration(e.duration) : 'no length'),
                  m('td', e.stage || ''),
                ])
              )
            ),
          ])
        : null,
    ])
  },
}

const Recorded = {
  view: ({ attrs: { report } }) => {
    const r = report.recordings
    if (!r && report.recordings_unread)
      return m('p#workshop-recorded-summary', `The hub's recordings could not be read, so what they cover is not known (${report.recordings_unread}).`)
    if (!r) return m('p#workshop-recorded-summary', 'The hub keeps no recordings, so what they cover is not known.')
    if (!r.segments) return m('p#workshop-recorded-summary', 'No camera recorded the job.')
    return [
      m('p#workshop-recorded-summary', [
        `Recorded: ${known(r.seconds)} of ${known(r.job_seconds)}, in ${r.segments} segment${r.segments === 1 ? '' : 's'}`,
        r.unmeasured ? ` (${r.unmeasured} with no length)` : '',
        '. ',
        Object.entries(r.cameras)
          .map(([name, s]) => `${name} ${duration(s)}`)
          .join(', '),
        '.',
      ]),
      r.unrecorded.length
        ? m(
            'ul#workshop-unrecorded',
            r.unrecorded.map(g =>
              m(
                'li',
                `${duration(g.seconds)} unrecorded, from ${duration((Date.parse(g.from) - Date.parse(report.job.started_at)) / 1000)} into the job`
              )
            )
          )
        : null,
    ]
  },
}

const Report = {
  view: ({ attrs: { report } }) =>
    m('aside#workshop-report', [
      m('h3', 'Report'),
      // What alfred said to the hub of the job, in one sentence.
      m('p#workshop-said', report.said),
      m('table#workshop-stages', [
        m('thead', m('tr', ['Stage', 'Time', 'Pictures', 'Recorded', 'Rests on'].map(h => m('th', h)))),
        m(
          'tbody',
          report.stages.map(s =>
            m('tr.workshop-stage', { 'data-stage': s.stage || 'not read' }, [
              m('td', s.stage || 'not read'),
              m('td', duration(s.seconds)),
              m('td', String(s.pictures)),
              m('td', known(s.recorded_seconds)),
              m('td', s.basis || ''),
            ])
          )
        ),
      ]),
      m(Recorded, { report }),
      m('p#workshop-counts', [
        `Pictures: ${report.pictures.during} in the job, ${report.pictures.before} before, `,
        `${report.pictures.after} after, ${report.pictures.unknown} with no time`,
        report.pictures.excluded_other_site ? `, ${report.pictures.excluded_other_site} from another site's camera left out` : '',
        '.',
      ]),
      m(
        'p#workshop-basis',
        `Their times: ${report.time_basis.captured} captured, ${report.time_basis.filed} filed, ${report.time_basis.file_modified} a library file's; ${report.time_basis.recorded || 0} recorded segments from their start.`
      ),
      m('h4', `Gaps with no picture (over ${duration(report.gap_seconds)})`),
      report.gaps.length
        ? m(
            'ul#workshop-gaps',
            report.gaps.map(g =>
              m(
                'li',
                `${duration(g.seconds)}, from ${duration((Date.parse(g.from) - Date.parse(report.job.started_at)) / 1000)} into the job`
              )
            )
          )
        : m('p#workshop-nogaps', 'None.'),
      m('ul#workshop-notes', report.notes.map(n => m('li', n))),
    ]),
}

const Record = {
  view: () => {
    if (Workshop.problem) return m('p.workshop-note#workshop-problem', Workshop.problem)
    if (!Workshop.chosen) return m('p.workshop-note', 'Choose a job to see its timeline.')
    if (!Workshop.timeline || !Workshop.report) return m('p.workshop-note', 'Reading the job…')
    const job = Workshop.timeline.job
    return m('section#workshop-record', [
      m('h3', `${job.part || job.id}`),
      m(
        'p.workshop-note',
        `${job.kind || 'job'} on ${job.machine || 'a machine'}, ${job.running ? 'running' : job.outcome}, ${duration(job.seconds)}. ${
          job.watched || job.stages_known ? '' : 'alfred was not reading it while it ran, so its stages are not known. '
        }`
      ),
      m('.workshop-pair', [
        m(Strip, { timeline: Workshop.timeline, report: Workshop.report }),
        m(Report, { report: Workshop.report }),
      ]),
    ])
  },
}

export default {
  oninit: () => {
    Workshop.load()
    Workshop.timer = setInterval(() => {
      Workshop.load()
      if (Workshop.chosen) Workshop.open(Workshop.chosen)
    }, EVERY_MS)
  },
  onremove: () => clearInterval(Workshop.timer),
  view: () =>
    m('#workshop', [m('h2', 'The workshop'), m(Status), m(Jobs), m(Record)]),
}
