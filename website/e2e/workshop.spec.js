/**
 * The workshop: the jobs alfred has watched, and one job's timeline.
 *
 * # Recipe: see a printer's job lined up with its pictures
 *
 * `/#!/workshop` lists the jobs `GET /workshop` says alfred knows, and
 * choosing one draws its timeline as a strip -- the stages along it, each
 * picture where it falls, the stretches with no picture hatched as gaps, each
 * camera's recorded segments in a track of their own -- with its report beside
 * it, first the sentence alfred said to the hub (docs/workshop.md).
 *
 * No hub runs in this stack, so the three routes the page reads are answered
 * in the browser with `workshop-answers.js`: a copy of what alfred's own
 * routes answer for the recorded job of tests/unit/workshop_world.py (a print
 * of half an hour, pictures before it, in it, after it, with no time and from
 * another site's camera, two cameras' recordings of it). The server's side
 * of those answers is the unit tier's, which also checks that the file is
 * what the routes answer; this holds what the page does with them.
 */

const { test, expect } = require('./fixtures')
const answers = require('./workshop-answers')

const JOB = answers.state.jobs[0].id

/** Answer the workshop's three routes from `answers`, and count what was asked. */
async function answerWorkshop(page, state = answers.state) {
  const asked = []
  await page.route(
    url => url.pathname === '/workshop' || url.pathname.startsWith('/workshop/'),
    route => {
      const request = route.request()
      const path = new URL(request.url()).pathname
      asked.push(`${request.method()} ${path}`)
      if (path === '/workshop') return route.fulfill({ json: state })
      if (path.endsWith('/timeline')) return route.fulfill({ json: answers.timeline })
      if (path.endsWith('/report')) return route.fulfill({ json: answers.report })
      return route.fulfill({ status: 404, json: { detail: 'no such route' } })
    }
  )
  return asked
}

test.describe('the workshop', () => {
  test('lists the jobs the watcher knows, and what was said to the hub of each', async ({ authedPage: page }) => {
    await answerWorkshop(page)
    await page.goto('/#!/workshop')
    await expect(page.locator('#workshop-status')).toContainText('Watching http://127.0.0.1:6283')
    const row = page.locator(`.workshop-job[data-job="${JOB}"]`)
    await expect(row).toHaveCount(1)
    await expect(row).toContainText('bracket')
    await expect(row).toContainText('done')
    await expect(row).toContainText('30 min 00 s')
    await expect(row).toContainText('posted')
  })

  test('a job opens as a strip with its stages, its pictures and its gaps', async ({ authedPage: page }) => {
    await answerWorkshop(page)
    await page.goto('/#!/workshop')
    await page.locator(`.workshop-job[data-job="${JOB}"] .workshop-open`).click()
    const strip = page.locator('#workshop-strip')
    await expect(strip).toBeVisible()

    // The stages along it, each saying what it rests on.
    await expect(strip.locator('.strip-stage')).toHaveText(['starting', 'heating', 'printing', 'finishing'])
    await expect(strip.locator('.strip-stage[data-stage="printing"]')).toHaveAttribute('title', /26 min 00 s \(from reads\)/)

    // The pictures in the job are marks on the strip, each in the stage it stands at.
    const marks = strip.locator('.strip-mark[data-position="during"]')
    await expect(marks).toHaveCount(6)
    await expect(strip.locator('.strip-mark[data-stage="heating"]')).toHaveCount(1)
    await expect(strip.locator('.strip-mark[data-stage="printing"]')).toHaveCount(4)
    await expect(strip.locator('.strip-mark[data-stage="finishing"]')).toHaveCount(1)
    await expect(marks.first()).toHaveAttribute('title', /heating, 0 %/)

    // The stretches with no picture are drawn as gaps, as many as the report lists.
    await expect(strip.locator('.strip-gap')).toHaveCount(answers.report.gaps.length)

    // What is outside the job is listed, not drawn in it.
    await expect(page.locator('#workshop-before li')).toHaveCount(1)
    await expect(page.locator('#workshop-after li')).toHaveCount(1)
    await expect(page.locator('#workshop-unknown li')).toHaveCount(1)
    await expect(page.locator('#workshop-unknown')).toContainText('no-time.png')
  })

  test('the report is beside it: stage durations, pictures at each, and what the times rest on', async ({ authedPage: page }) => {
    await answerWorkshop(page)
    await page.goto('/#!/workshop')
    await page.locator(`.workshop-job[data-job="${JOB}"] .workshop-open`).click()
    const rows = page.locator('#workshop-stages .workshop-stage')
    await expect(rows).toHaveCount(4)
    await expect(rows.nth(2)).toContainText('printing')
    await expect(rows.nth(2)).toContainText('26 min 00 s')
    await expect(rows.nth(2)).toContainText('4')
    await expect(page.locator('#workshop-counts')).toContainText('6 in the job, 1 before, 1 after, 1 with no time')
    await expect(page.locator('#workshop-counts')).toContainText("1 from another site's camera left out")
    await expect(page.locator('#workshop-basis')).toContainText('5 captured, 1 filed, 0 a library file')
    await expect(page.locator('#workshop-gaps li')).toHaveCount(answers.report.gaps.length)
    await expect(page.locator('#workshop-notes')).toContainText('rest on a file')
    // Each picture, with the stage and progress it stands at.
    await expect(page.locator('#workshop-entries .workshop-entry[data-position="during"]')).toHaveCount(6)
    await expect(page.locator('#workshop-entries')).toContainText('35 %')
  })

  test("the job's recordings are drawn as recordings, and the report says itself", async ({ authedPage: page }) => {
    await answerWorkshop(page)
    await page.goto('/#!/workshop')
    await expect(page.locator('#workshop-status')).toContainText('22 recorded segments listed')
    await page.locator(`.workshop-job[data-job="${JOB}"] .workshop-open`).click()

    // The sentence alfred said to the hub of the job, first in the report.
    await expect(page.locator('#workshop-said')).toHaveText(answers.report.said)

    // Each segment in the job is a bar in its camera's row, never a picture's mark.
    const during = answers.timeline.entries.filter(e => e.kind === 'recording' && e.position === 'during')
    const recorded = page.locator('#workshop-recorded .strip-recording')
    await expect(recorded).toHaveCount(during.length)
    await expect(page.locator('#workshop-recorded .strip-recording[data-camera="camera_2"]')).toHaveCount(1)
    await expect(page.locator('#workshop-strip .strip-mark')).toHaveCount(6)
    await expect(recorded.first()).toHaveAttribute('title', /camera_1: 1 min 00 s from \+30 s, begun in heating/)
    // What no camera recorded is hatched, as the report lists it.
    await expect(page.locator('#workshop-recorded .strip-unrecorded')).toHaveCount(answers.report.recordings.unrecorded.length)

    // The segments have a table of their own; the pictures' table has none of them.
    await expect(page.locator('#workshop-recordings .workshop-recording')).toHaveCount(during.length)
    await expect(page.locator('#workshop-entries')).not.toContainText('.webm')

    // How much of each stage was recorded, and of the job.
    const heating = page.locator('#workshop-stages .workshop-stage[data-stage="heating"]')
    await expect(heating).toContainText('2 min 30 s')
    await expect(page.locator('#workshop-recorded-summary')).toContainText('Recorded: 20 min 00 s of 30 min 00 s, in 21 segments')
    await expect(page.locator('#workshop-unrecorded li')).toHaveCount(1)
    await expect(page.locator('#workshop-basis')).toContainText('21 recorded segments')
  })

  test('from a hub that keeps no recordings it says so, not that none were made', async ({ authedPage: page }) => {
    await answerWorkshop(page, { ...answers.state, recordings_known: null })
    await page.route(
      url => url.pathname.endsWith('/report'),
      route => route.fulfill({ json: { ...answers.report, recordings: null, said: 'The hub keeps no recordings; 6 pictures taken during it.' } })
    )
    await page.goto('/#!/workshop')
    await expect(page.locator('#workshop-status')).toContainText('The hub keeps no recordings')
    await page.locator(`.workshop-job[data-job="${JOB}"] .workshop-open`).click()
    await expect(page.locator('#workshop-recorded-summary')).toContainText('what they cover is not known')
    await expect(page.locator('#workshop-said')).toHaveText('The hub keeps no recordings; 6 pictures taken during it.')
  })

  test('recordings that could not be read are said so, not that the hub keeps none', async ({ authedPage: page }) => {
    const unread = 'the workshop at http://127.0.0.1:6283: it failed (500): it broke'
    await answerWorkshop(page, { ...answers.state, recordings_known: null, recordings_error: unread })
    await page.route(
      url => url.pathname.endsWith('/report'),
      route =>
        route.fulfill({
          json: { ...answers.report, recordings: null, recordings_unread: unread, said: "The hub's recordings could not be read; 6 pictures taken during it." },
        })
    )
    await page.goto('/#!/workshop')
    await expect(page.locator('#workshop-status')).toContainText('The recordings did not read')
    await expect(page.locator('#workshop-status')).not.toContainText('keeps no recordings')
    await page.locator(`.workshop-job[data-job="${JOB}"] .workshop-open`).click()
    await expect(page.locator('#workshop-recorded-summary')).toContainText("The hub's recordings could not be read")
    await expect(page.locator('#workshop-recorded-summary')).toContainText('it broke')
  })

  test("a watcher that keeps failing says its watching has stopped, though the hub answers", async ({ authedPage: page }) => {
    const why = "alfred's watcher failed: TypeError: no"
    await answerWorkshop(page, { ...answers.state, reachable: true, faults: 3, last_error: why })
    await page.goto('/#!/workshop')
    await expect(page.locator('#workshop-status')).toContainText("alfred's watching has stopped: 3 cycles in a row ended in a fault")
    await expect(page.locator('#workshop-status')).toContainText(why)
  })

  test('a report the hub holds is shown apart from a later try to say it again that was refused', async ({ authedPage: page }) => {
    const reports = {
      [JOB]: { state: 'refused', status: 422, attempts: 1, revisions: 1, segments: 22, held: { revisions: 0, segments: 21 } },
    }
    await answerWorkshop(page, { ...answers.state, reports })
    await page.goto('/#!/workshop')
    await expect(page.locator(`.workshop-job[data-job="${JOB}"]`)).toContainText('posted; a try to say it again refused (422)')
  })

  test('with no hub it says why and lists nothing', async ({ authedPage: page }) => {
    await answerWorkshop(page, {
      ...answers.state,
      configured: false,
      hub: null,
      reachable: null,
      jobs: [],
      problem: 'No workshop is configured: set ALFRED_WORKSHOP_URL to the address of the hub.',
    })
    await page.goto('/#!/workshop')
    await expect(page.locator('#workshop-status')).toContainText('ALFRED_WORKSHOP_URL')
    await expect(page.locator('.workshop-job')).toHaveCount(0)
  })

  test('the page only reads', async ({ authedPage: page }) => {
    const asked = await answerWorkshop(page)
    await page.goto('/#!/workshop')
    await page.locator(`.workshop-job[data-job="${JOB}"] .workshop-open`).click()
    await expect(page.locator('#workshop-strip')).toBeVisible()
    expect(asked.length).toBeGreaterThanOrEqual(3)
    expect(asked.every(line => line.startsWith('GET '))).toBe(true)
  })
})
