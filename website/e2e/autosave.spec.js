/**
 * The timeline saves itself.
 *
 * # Recipe: saving
 *
 * The timeline has no Save button. A moment after it stops changing (a clip
 * added, moved, trimmed or cut, a title retyped, words cut from the
 * transcript) it is saved to the project, with the captions and words a cut
 * moved. The indicator beside the timeline says **Saving…**, then **Saved**.
 * When a save fails it says **Not saved**, with the reason on hover and a
 * **Retry**; the edits are kept in the tab meanwhile, and it tries again by
 * itself. Opening another project saves the one being left, and transcribing
 * saves first, so the audio engine hears what is on screen. Captions typed or
 * styled by hand keep their own Save.
 */

const { test, expect, expectSaved, addTemplate, MEDIA_PROJECT } = require('./fixtures')

const state = page => page.locator('#save-state')
const clips = page => page.locator('#timeline .clip')

/** A project of the test's own, empty; deleted after. */
async function ownProject(request, token, name) {
  const created = await request.post('/project', {
    headers: { Authorization: token },
    data: { name: `${name} ${test.info().workerIndex}-${test.info().repeatEachIndex}`, logic: {}, edl: { clips: [] } },
  })
  expect(created.status(), await created.text()).toBeLessThan(400)
  return created.json()
}

/** How many clips the server holds for `project`. */
const savedClips = async (request, token, project) => {
  const saved = await (await request.get(`/project/${project._id}`, { headers: { Authorization: token } })).json()
  return ((saved.edl || {}).clips || []).length
}

test.describe('the timeline saves itself', () => {
  test.use({ saves: 'real' })

  test('an edit is saved a moment later', async ({ authedPage, request, token }) => {
    const project = await ownProject(request, token, 'autosave')
    try {
      await authedPage.goto(`/#!/?project=${project._id}&stage=edit`)
      await expect(state(authedPage)).toHaveAttribute('data-state', 'saved')
      await addTemplate(authedPage, 'title')
      await expect(clips(authedPage)).toHaveCount(1)
      await expectSaved(authedPage)
      await expect(state(authedPage)).toHaveText(/Saved/)
      await expect.poll(() => savedClips(request, token, project)).toBe(1)
    } finally {
      await request.delete(`/project/${project._id}`, { headers: { Authorization: token } })
    }
  })

  test('opening another project saves the one being left', async ({ authedPage, request, token }) => {
    // The project changes at once, inside the moment the save waits for.
    const left = await ownProject(request, token, 'left')
    const next = await ownProject(request, token, 'next')
    try {
      await authedPage.goto(`/#!/?project=${left._id}&stage=source`)
      // Made after the login: the list is fetched again.
      await authedPage.reload()
      await addTemplate(authedPage, 'title')
      await expect(clips(authedPage)).toHaveCount(1)
      await authedPage.locator('.projectchoice', { hasText: next.name }).click()
      await expect(authedPage).toHaveURL(new RegExp(`project=${next._id}`))
      await expect.poll(() => savedClips(request, token, left)).toBe(1)
      expect(await savedClips(request, token, next)).toBe(0)
    } finally {
      for (const p of [left, next]) {
        await request.delete(`/project/${p._id}`, { headers: { Authorization: token } })
      }
    }
  })
})

/**
 * A save names the revision of the project the tab read. One made after the
 * project was saved from another tab or device is refused, and overwrites
 * nothing: the indicator says **Saved elsewhere**. **Load it** shows the saved
 * timeline and offers this tab's back; **Keep mine** saves this tab's over it.
 */
test.describe('a project saved elsewhere since this tab opened it', () => {
  test.use({ saves: 'real' })

  const COLOUR = { type: 'template', name: 'makeColor', duration: 2, start: 0, data: { color: '#336699' } }
  /** Another tab's save: two clips, naming no revision. */
  const savedElsewhere = (request, token, project) =>
    request.put(`/project/${project._id}/timeline`, {
      headers: { Authorization: token },
      data: { clips: [COLOUR, { ...COLOUR, start: 2 }], duration: 4 },
    })

  /** Open `project`, have it saved elsewhere, then edit it here. */
  async function refusedHere(authedPage, request, token, project) {
    await authedPage.goto(`/#!/?project=${project._id}&stage=edit`)
    await expect(state(authedPage)).toHaveAttribute('data-state', 'saved')
    expect((await savedElsewhere(request, token, project)).status()).toBe(200)
    await addTemplate(authedPage, 'title')
    await expect(clips(authedPage)).toHaveCount(1)
    // Mutation: a save that names no revision -- overwrites, and this fails.
    await expect(state(authedPage)).toHaveAttribute('data-state', 'changed', { timeout: 15000 })
    await expect(state(authedPage)).toContainText('Saved elsewhere')
    expect(await savedClips(request, token, project)).toBe(2)
  }

  test('is not overwritten, and Keep mine saves over it', async ({ authedPage, request, token }) => {
    const project = await ownProject(request, token, 'elsewhere')
    try {
      await refusedHere(authedPage, request, token, project)
      await authedPage.locator('#save-state-mine').click()
      await expectSaved(authedPage)
      await expect.poll(() => savedClips(request, token, project)).toBe(1)
      // The tab holds the revision its own save made: the next edit saves.
      await addTemplate(authedPage, 'title')
      await expect.poll(() => savedClips(request, token, project)).toBe(2)
      await expect(state(authedPage)).toHaveAttribute('data-state', 'saved')
    } finally {
      await request.delete(`/project/${project._id}`, { headers: { Authorization: token } })
    }
  })

  test('Load it shows the saved timeline and offers this one back', async ({ authedPage, request, token }) => {
    const project = await ownProject(request, token, 'elsewhere loaded')
    try {
      await refusedHere(authedPage, request, token, project)
      await authedPage.locator('#save-state-theirs').click()
      await expect(clips(authedPage)).toHaveCount(2)
      await expect(authedPage.locator('#draft-offer')).toBeVisible()
      await authedPage.locator('#draft-restore').click()
      await expect(clips(authedPage)).toHaveCount(1)
      await expectSaved(authedPage)
      await expect.poll(() => savedClips(request, token, project)).toBe(1)
    } finally {
      await request.delete(`/project/${project._id}`, { headers: { Authorization: token } })
    }
  })
})

test.describe('a save that fails', () => {
  test.use({ saves: 'refused' })

  test('says so, keeps the edit, and saves once it can', async ({ authedPage, request, token }) => {
    const projects = await (await request.get('/project', { headers: { Authorization: token } })).json()
    const project = projects.find(p => p.name === MEDIA_PROJECT)
    await authedPage.goto(`/#!/?project=${project._id}&stage=edit`)
    await expect(clips(authedPage)).toHaveCount(project.edl.clips.length)

    await addTemplate(authedPage, 'title')
    await expect(state(authedPage)).toHaveAttribute('data-state', 'failed', { timeout: 15000 })
    await expect(state(authedPage)).toHaveText(/Not saved/)
    await expect(state(authedPage)).toHaveAttribute('title', /refused by the test/)

    // The server answers again (a later route wins); Retry saves.
    await authedPage.route(
      url => url.pathname === `/project/${project._id}/timeline`,
      route => route.fulfill({ json: {} })
    )
    await authedPage.locator('#save-state-retry').click()
    await expectSaved(authedPage)
  })
})
