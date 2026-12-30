const { test, expect, SELECTORS } = require('./fixtures')

/**
 * Navigation and routing.
 *
 * Replaces the useful half of the Cypress suite's `window.js`. The rest of
 * that file tested the browser rather than the app -- that `localStorage.
 * setItem` followed by `getItem` returns what was set, that `document` has a
 * width and a height, and one case that set the page background to purple and
 * asserted nothing. Those were copied from a Cypress demo repository and are
 * dropped rather than converted.
 *
 * Its navigation assertions are kept but repaired. They checked that
 * `#login-link`, `#projects-link` and `#renders-link` were visible after
 * going back and forward; all three were rendered unconditionally, so those
 * assertions held on every route and in both auth states. These assert the
 * URL instead.
 *
 * The header no longer carries links at all. PROJECTS and RENDERS pointed at
 * `?stage=source` and `?stage=deliver` -- two of the stages the rail
 * lists directly below, with the other two beside them. A second control for
 * the same destination is not redundancy; it is a second thing to keep in
 * step and a second place to look. The rail is the navigation, and these
 * tests address it.
 */
test.describe('navigation', () => {
  test('the rail exposes every stage', async ({ authedPage }) => {
    await authedPage.goto('/')
    await expect(authedPage.locator(SELECTORS.stages)).toHaveCount(5)
    for (const stage of ['source', 'sculpt', 'edit', 'render', 'deliver']) {
      await expect(
        authedPage.locator(`.stagerail #stage-${stage}`),
        `missing stage: ${stage}`
      ).toBeVisible()
    }
  })

  test('the header carries no navigation of its own', async ({ authedPage }) => {
    // Pinned, so a link cannot drift back in beside the rail without this
    // failing and someone deciding that is what they meant.
    await authedPage.goto('/')
    await expect(authedPage.locator('header .menuLinks a')).toHaveCount(0)
  })

  test('the header holds the logo and no control that does nothing', async ({ authedPage }) => {
    /**
     * Below 1026 pixels the header had a menu button, which opened its links
     * as a drawer over the editor -- and once the rail had taken every link,
     * it opened an empty one. The only control in a phone's header did
     * nothing. The one button here changes the page's colours, and says so.
     */
    await authedPage.goto('/')
    await expect(authedPage.locator('header a')).toHaveCount(1)
    await expect(authedPage.locator('header button')).toHaveCount(1)
    await expect(authedPage.locator('header #scheme-button')).toHaveText('Light')
    await expect(authedPage.locator('header #home-link img')).toHaveAttribute('alt', 'Alfred')
  })

  test('the page opens dark, and the light colours are kept for the next visit', async ({ authedPage }) => {
    // Mutations: open in light -- the first ground is wrong; drop the
    // `setItem` from theme.js -- the reload is dark again.
    const ground = () => authedPage.evaluate(() => getComputedStyle(document.body).backgroundColor)
    await authedPage.goto('/')
    expect(await ground()).toBe('rgb(13, 17, 24)')
    await authedPage.locator('#scheme-button').click()
    expect(await ground()).toBe('rgb(243, 244, 247)')
    await expect(authedPage.locator('#scheme-button')).toHaveText('Dark')
    await authedPage.reload()
    await expect(authedPage.locator('#scheme-button')).toHaveText('Dark')
    expect(await ground()).toBe('rgb(243, 244, 247)')
  })

  test('the session link sits with the links beside it, at their size', async ({ authedPage }) => {
    /**
     * Styled as the header link it once was: 28 pixels, and below 1026 pixels
     * lifted out of the footer to the page's top right corner, where on a
     * phone it ran into the logo. Under the workspace it is in the footer; on
     * a phone, which has no footer, it is in the header beside Help.
     */
    const size = el => parseFloat(getComputedStyle(el).fontSize)
    const within = async (link, row) => {
      const outer = await authedPage.locator(row).boundingBox()
      const box = await link.boundingBox()
      expect(box.y).toBeGreaterThanOrEqual(outer.y - 1)
      expect(box.y + box.height).toBeLessThanOrEqual(outer.y + outer.height + 1)
    }
    await authedPage.goto('/')
    const session = authedPage.locator('footer a.loginLink')
    await within(session, 'body > footer')
    expect(await session.evaluate(size)).toBe(await authedPage.locator('footer a.docLink').first().evaluate(size))

    await authedPage.setViewportSize({ width: 390, height: 844 })
    await expect(authedPage.locator('body > footer')).toHaveCount(0)
    const header = authedPage.locator('header a.loginLink')
    await within(header, 'body > header')
    expect(await header.evaluate(size)).toBe(await authedPage.locator('header #help-link').evaluate(size))
  })

  test('choosing a stage changes the route', async ({ authedPage }) => {
    await authedPage.locator('.stagerail #stage-source').click()
    await expect(authedPage).toHaveURL(/stage=source/)

    await authedPage.locator('.stagerail #stage-deliver').click()
    await expect(authedPage).toHaveURL(/stage=deliver/)
  })

  test('back and forward move between routes', async ({ authedPage }) => {
    await authedPage.locator('.stagerail #stage-source').click()
    await expect(authedPage).toHaveURL(/stage=source/)

    await authedPage.locator('.stagerail #stage-deliver').click()
    await expect(authedPage).toHaveURL(/stage=deliver/)

    await authedPage.goBack()
    await expect(authedPage).toHaveURL(/stage=source/)

    await authedPage.goForward()
    await expect(authedPage).toHaveURL(/stage=deliver/)
  })

  test('serves the SPA shell at the root', async ({ page }) => {
    const res = await page.goto('/')
    expect(res.status()).toBe(200)
    expect(res.headers()['content-type']).toContain('text/html')
    await expect(page).toHaveTitle(/alfred/i)
  })

  test('every element id is unique', async ({ authedPage }) => {
    /**
     * This was annotated `test.fail()` as a known defect: the header rendered
     * the same links twice, once as a drawer and once as a bar, emitting
     * home-link, projects-link, renders-link and login-link
     * twice each -- and every clip repeated clipname, inpoint and outpoint, so
     * a page with 17 clips carried 52 duplicates.
     *
     * Both are fixed: the header renders one list and CSS decides whether it
     * is a drawer, and per-clip labels are classes. Invalid HTML either way,
     * and `#id` selectors silently address only the first match, which is a
     * trap for anything written against this page later.
     */
    await authedPage.goto('/')
    const duplicates = await authedPage.evaluate(() => {
      const counts = {}
      document.querySelectorAll('[id]').forEach(el => {
        counts[el.id] = (counts[el.id] || 0) + 1
      })
      return Object.entries(counts)
        .filter(([, n]) => n > 1)
        .map(([id, n]) => `${id} x${n}`)
    })

    expect(duplicates, `duplicate element ids: ${duplicates.join(', ')}`).toEqual([])
  })
})
