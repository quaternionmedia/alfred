/**
 * The workshop: the jobs alfred has watched, and one job's timeline.
 *
 * # Recipe: see a printer's job lined up with its pictures
 *
 * `/#!/workshop` lists the jobs `GET /workshop` says alfred knows, and
 * choosing one draws its timeline as a strip -- the stages along it, each
 * picture where it falls, the stretches with no picture hatched as gaps --
 * with its report beside it (docs/workshop.md).
 *
 * No hub runs in this stack, so the three routes the page reads are answered
 * in the browser with `workshop-answers.js`: a copy of what alfred's own
 * routes answer for the recorded job of tests/unit/workshop_world.py (a print
 * of half an hour, pictures before it, in it, after it, with no time and from
 * another site's camera). The server's side of those answers is the unit
 * tier's; this holds what the page does with them.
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
