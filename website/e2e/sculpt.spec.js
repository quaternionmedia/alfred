/**
 * The Sculpt stage: the recipes on offer with their knobs, the run that cuts a
 * project into drafts, and the drafts it leaves, each a project on Edit.
 *
 * # Recipe: cut a long recording into drafts by recipe
 *
 * Tick a recipe, set its knobs, press Sculpt; the drafts appear under Drafts
 * and under the project on Source. The run is the worker's, so the test that
 * runs one needs the stack's worker; the rest needs the api alone.
 *
 * # Recipe: change a recipe's steps
 *
 * Copy a recipe, change a step or its parameters, Check, then Save as mine:
 * the copy is listed as yours and ticked, and a step the server refuses is
 * shown where it is.
 * Desktop and phone.
 */

const { test, expect } = require('./fixtures')

// These check what reaches the server.
test.use({ saves: 'real' })

const auth = token => ({ headers: { Authorization: token } })

/** Six seconds of colour, for words put on through the API. */
const COLOUR = {
  clips: [
    { type: 'template', name: 'makeColor', duration: 3, start: 0, fadeIn: 0, fadeOut: 0, data: { color: '#203040' } },
    { type: 'template', name: 'makeColor', duration: 3, start: 3, fadeIn: 0, fadeOut: 0, data: { color: '#402030' } },
  ],
  duration: 6,
}

/** One word a second from `start`, in `segment`. */
const spoken = (start, text, segment) =>
  text.split(' ').map((word, i) => ({ start: start + i, end: start + i + 1, text: word, segment }))

// Two stretches of speech, a pause of a second and a half between them.
const WORDS = [...spoken(0, 'One two.', 0), ...spoken(3.5, 'Four five.', 1)]
const CAPTIONS = [
  { start: 0, end: 2, text: 'One two.' },
  { start: 3.5, end: 5.5, text: 'Four five.' },
]

async function withProject(request, token, edl, use) {
  const created = await request.post('/project', {
    ...auth(token),
    data: {
      name: `sculpt ${test.info().title.slice(0, 40)} ${test.info().workerIndex}-${Date.now()}`,
      logic: {},
      edl,
    },
  })
  expect(created.status(), await created.text()).toBe(200)
  const project = await created.json()
  try {
    await use(project)
  } finally {
    // The drafts first: a source gone leaves them ownerless in the list.
    const drafts = await request.get(`/project/${project._id}/drafts`, auth(token))
    if (drafts.ok()) {
      const ids = (await drafts.json()).drafts.map(d => d.id)
      if (ids.length) {
        await request.delete(`/project/${project._id}/drafts`, { ...auth(token), data: { drafts: ids } })
      }
    }
    await request.delete(`/project/${project._id}`, auth(token))
  }
}

async function giveWords(request, token, project) {
  const res = await request.put(`/project/${project._id}/captions`, {
    ...auth(token),
    data: { captions: CAPTIONS, words: WORDS },
  })
  expect(res.status(), await res.text()).toBe(200)
}

const phone = () => test.info().project.name === 'phone'

/**
 * The copies a test saves from `page` are deleted, whatever the test did, and
 * no others: the chromium and phone runs share an account and run at once, and
 * a cleanup that deleted every copy took the other run's from under it.
 */
async function withoutCopies(page, request, token, use) {
  const made = new Set()
  const saved = async response => {
    const sent = response.request()
    if (sent.method() !== 'POST' || new URL(response.url()).pathname !== '/recipes' || !response.ok()) return
    const recipe = await response.json().catch(() => null)
    if (recipe && recipe.id) made.add(recipe.id)
  }
  page.on('response', saved)
  try {
    await use()
  } finally {
    page.off('response', saved)
    for (const id of made) await request.delete(`/recipes/${id}`, auth(token))
  }
}

/** A copy's name and label for this run, so the other run's is not found. */
const ofThisRun = (name, label) => {
  const run = test.info().project.name
  return { name: `${name}-${run}`, label: `${label}, ${run}` }
}

/** The Sculpt stage open on `project`, its Recipes panel showing. */
async function openSculpt(page, project) {
  await page.goto(`/#!/?project=${project._id}&stage=sculpt`)
  await expect(page.locator('#stage-sculpt')).toHaveClass(/active/)
  // On a phone the switch keeps the panel last chosen.
  if (phone()) await page.locator('#flowswitch-recipes').click()
  await expect(page.locator('#panel-recipes')).toBeVisible()
}

/** The Drafts panel: a tab on the desktop, the switch's second choice on a phone. */
async function showDrafts(page) {
  if (phone()) await page.locator('#flowswitch-drafts').click()
  else await page.locator('.lm_tab[data-panel="drafts"]').click()
  await expect(page.locator('#panel-drafts')).toBeVisible()
}

test.describe('the Sculpt stage', () => {
  test('sits between Source and Edit, and lists the built-in recipes with their knobs', async ({
    authedPage,
  }) => {
    await authedPage.goto('/#!/?stage=sculpt')
    await expect(authedPage.locator('#stage-sculpt')).toHaveClass(/active/)
    const labels = await authedPage.locator('.stagerail .stage .stagelabel').allInnerTexts()
    expect(labels.indexOf('Sculpt')).toBe(labels.indexOf('Source') + 1)
    expect(labels.indexOf('Edit')).toBe(labels.indexOf('Sculpt') + 1)

    await expect(authedPage.locator('#panel-recipes .recipe').first()).toBeVisible()
    // Highlights first, ticked, with the advice's first values as its knobs.
    await expect(authedPage.locator('#panel-recipes .recipe').first()).toHaveAttribute(
      'data-recipe',
      'highlights'
    )
    await expect(authedPage.locator('#recipe-highlights')).toBeChecked()
    await expect(authedPage.locator('#recipe-highlights-count')).toHaveValue('25')
    // Without a project there is nothing to sculpt.
    await expect(authedPage.locator('#sculpt-run')).toBeDisabled()
  })

  test('a project without a transcript is told to transcribe first', async ({
    authedPage,
    request,
    token,
  }) => {
    await withProject(request, token, COLOUR, async project => {
      await openSculpt(authedPage, project)
      await expect(authedPage.locator('#sculpt-blocker')).toContainText('Transcribe the timeline first')
      await expect(authedPage.locator('#sculpt-run')).toBeDisabled()
      await expect(authedPage.locator('#next-step')).toContainText('Transcribe the timeline first')
      await showDrafts(authedPage)
      await expect(authedPage.locator('#panel-drafts')).toContainText('No drafts yet')
    })
  })

  test('a transcribed project is offered Sculpt from Source', async ({ authedPage, request, token }) => {
    await withProject(request, token, COLOUR, async project => {
      await giveWords(request, token, project)
      await authedPage.goto(`/#!/?project=${project._id}&stage=source`)
      await expect(authedPage.locator('#next-step-go')).toHaveText(/Next: Sculpt/)
      await authedPage.locator('#next-step-go').click()
      await expect(authedPage.locator('#stage-sculpt')).toHaveClass(/active/)
      await expect(authedPage.locator('#sculpt-run')).toBeEnabled()
    })
  })

  test('a recipe is copied, a refused step is shown where it is, and the copy is saved as mine', async ({
    authedPage,
    request,
    token,
  }) => {
    await withoutCopies(authedPage, request, token, async () => {
      await withProject(request, token, COLOUR, async project => {
        await openSculpt(authedPage, project)
        await authedPage.locator('#recipe-highlights-copy').click()
        const editor = authedPage.locator('#recipe-editor')
        await expect(editor).toBeVisible()
        await expect(authedPage.locator('#recipe-editor-name')).toHaveValue('highlights-copy')
        await expect(authedPage.locator('#recipe-editor-label')).toHaveValue('Highlights (copy)')
        await expect(editor.locator('.step').first().locator('.stepop')).toHaveValue('windows')
        await expect(authedPage.locator('#recipe-editor-step-1-shortest')).toHaveValue('$shortest')

        // A value under the operation's bound is refused beside its step.
        await authedPage.locator('#recipe-editor-step-1-every').fill('0')
        await authedPage.locator('#recipe-editor-check').click()
        const first = editor.locator('.step[data-step="1"]')
        await expect(first.locator('.stepproblem')).toHaveText('step 1 (windows): every: 0.0 is below 0.1')
        await expect(first).toHaveClass(/refused/)
        await expect(editor.locator('.step[data-step="2"] .stepproblem')).toHaveCount(0)

        // Put right and named for this run, it checks, and saves as mine,
        // listed and ticked.
        const copy = ofThisRun('highlights-copy', 'Highlights (copy')
        await authedPage.locator('#recipe-editor-name').fill(copy.name)
        await authedPage.locator('#recipe-editor-label').fill(`${copy.label})`)
        await authedPage.locator('#recipe-editor-step-1-every').fill('3')
        await authedPage.locator('#recipe-editor-check').click()
        await expect(authedPage.locator('#recipe-editor-ok')).toBeVisible()
        await expect(first).not.toHaveClass(/refused/)
        await authedPage.locator('#recipe-editor-save').click()
        await expect(editor).toBeHidden()
        const mine = authedPage.locator('.recipe', { hasText: `${copy.label})` })
        await expect(mine).toHaveCount(1)
        await expect(mine.locator('.recipemine')).toBeVisible()
        await expect(mine.locator('.recipetick')).toBeChecked()
        await expect(authedPage.locator('#recipe-highlights')).not.toBeChecked()

        // The server holds the copy with the changed step, as a number.
        const listed = await request.get('/recipes', auth(token))
        const saved = (await listed.json()).find(r => r.name === copy.name)
        expect(saved.builtin).toBe(false)
        expect(saved.steps[0]).toEqual({
          op: 'windows',
          shortest: { var: 'shortest' },
          longest: { var: 'longest' },
          every: 3,
        })

        // Deleted from its row, it is gone from the list and the server.
        await mine.locator(`#recipe-${saved.id}-delete`).click()
        await expect(mine).toHaveCount(0)
        expect((await request.get(`/recipes/${saved.id}`, auth(token))).status()).toBe(404)
      })
    })
  })

  test('@slow a copy of the chapters recipe with a step changed is run from the panel', async ({
    authedPage,
    request,
    token,
  }) => {
    /**
     * The chapters recipe copied, its pause set in the step itself rather
     * than through its knob, saved as mine and run: the two stretches of
     * speech become two drafts named for the copy.
     */
    test.setTimeout(120_000)
    await withoutCopies(authedPage, request, token, async () => {
      await withProject(request, token, COLOUR, async project => {
        await giveWords(request, token, project)
        await openSculpt(authedPage, project)
        await authedPage.locator('#recipe-chapters-copy').click()
        // Mutation: set the step's operation as the select's value alone -- it reads 'windows', fails.
        await expect(authedPage.locator('#recipe-editor-step-1-op')).toHaveValue('chapters')
        const copy = ofThisRun('chapters-copy', 'Chapters (copy')
        await authedPage.locator('#recipe-editor-name').fill(copy.name)
        await authedPage.locator('#recipe-editor-label').fill(`${copy.label})`)
        await authedPage.locator('#recipe-editor-step-1-pause').fill('1')
        await authedPage.locator('#recipe-editor-save').click()
        await expect(authedPage.locator('#recipe-editor')).toBeHidden()
        const mine = authedPage.locator('.recipe', { hasText: `${copy.label})` })
        await expect(mine.locator('.recipetick')).toBeChecked()
        await authedPage.locator('#sculpt-run').click()
        await expect(authedPage.locator('#sculpt-job')).toHaveAttribute('data-state', 'done', {
          timeout: 90_000,
        })
        await expect(authedPage.locator('#sculpt-job')).toContainText('2 drafts made')
        await showDrafts(authedPage)
        const drafts = authedPage.locator('#panel-drafts .draft')
        await expect(drafts).toHaveCount(2)
        await expect(drafts.first()).toContainText(`${copy.label}) 1`)
      })
    })
  })

  test('@slow a run of the chapters recipe leaves a draft per chapter, listed, opened, dropped and made again', async ({
    authedPage,
    request,
    token,
  }) => {
    /**
     * Two stretches of speech with a pause between them: the chapters recipe,
     * its pause set to one second, leaves two drafts, each a project carrying
     * its source, grouped under the project on Source; the second is dropped
     * from the Drafts panel with its cue, once Drop has asked, and made again
     * from the Dropped list under the drafts.
     */
    test.setTimeout(120_000)
    await withProject(request, token, COLOUR, async project => {
      await giveWords(request, token, project)
      await openSculpt(authedPage, project)
      // Highlights off, chapters on, with its pause under the gap.
      await authedPage.locator('#recipe-highlights').uncheck()
      await authedPage.locator('#recipe-chapters').check()
      await authedPage.locator('#recipe-chapters-pause').fill('1')
      await authedPage.locator('#sculpt-run').click()
      await expect(authedPage.locator('#sculpt-job')).toHaveAttribute('data-state', 'done', {
        timeout: 90_000,
      })
      await expect(authedPage.locator('#sculpt-job')).toContainText('2 drafts made')

      await showDrafts(authedPage)
      const drafts = authedPage.locator('#panel-drafts .draft')
      await expect(drafts).toHaveCount(2)
      await expect(drafts.first()).toContainText('Chapters 1')
      await expect(drafts.first()).toContainText('2 s')
      // Named without the project every draft here is of; where each lies tells two of a name apart.
      // Mutation: draw draft.name whole -- the project's name leads it, fails.
      await expect(drafts.first().locator('.draftname')).toHaveText('Chapters 1')
      await expect(drafts.first().locator('.draftspan')).toHaveText('0:00.0–0:02.0')
      await expect(drafts.nth(1).locator('.draftspan')).toHaveText('0:03.5–0:05.5')

      // Each is a project of the owner's carrying its source, with its words.
      const listed = await request.get(`/project/${project._id}/drafts`, auth(token))
      const made = (await listed.json()).drafts
      expect(made.map(d => d.source.spans)).toEqual([[[0, 2]], [[3.5, 5.5]]])
      const words = await request.get(`/project/${made[1].id}/captions/words`, auth(token))
      expect((await words.json()).words.map(w => [w.text, w.start])).toEqual([
        ['Four', 0],
        ['five.', 1],
      ])
      // A cue per draft on the source.
      const cues = await request.get(`/project/${project._id}/cues`, auth(token))
      expect((await cues.json()).cues.filter(c => c.kind === 'draft')).toHaveLength(2)

      // Opening one goes to Edit, with its clips on the timeline.
      await drafts.first().locator('.draftopen').click()
      await expect(authedPage).toHaveURL(new RegExp(`project=${made[0].id}`))
      await expect(authedPage.locator('#stage-edit')).toHaveClass(/active/)
      await expect(authedPage.locator('#timeline .clip')).toHaveCount(1)

      // Back on the source, the second is dropped with its cue.
      await openSculpt(authedPage, project)
      await showDrafts(authedPage)
      const held = authedPage.locator('#panel-drafts .draft:not(.dropped)')
      const draftCues = async () => {
        const read = await request.get(`/project/${project._id}/cues`, auth(token))
        return (await read.json()).cues.filter(c => c.kind === 'draft')
      }
      await held.nth(1).locator('.draftmark').check()
      // Drop asks first, and Keep drops nothing.
      // Mutation: drop on the first press -- one draft is left here, fails.
      await authedPage.locator('#drafts-drop').click()
      await expect(authedPage.locator('#drafts-drop-confirm')).toContainText('Drop 1 draft, with its cue?')
      await authedPage.locator('#drafts-drop-no').click()
      await expect(authedPage.locator('#drafts-drop-confirm')).toHaveCount(0)
      await expect(held).toHaveCount(2)
      expect(await draftCues()).toHaveLength(2)
      await authedPage.locator('#drafts-drop').click()
      await authedPage.locator('#drafts-drop-yes').click()
      await expect(held).toHaveCount(1)
      expect(await draftCues()).toHaveLength(1)

      // What was dropped is listed under the drafts, and is made again there
      // under its name and its id, with its cue.
      // Mutation: Make again only redraws the list -- one draft is held, fails.
      const dropped = authedPage.locator('#drafts-dropped .draft.dropped')
      await expect(dropped).toHaveCount(1)
      await expect(dropped.locator('.draftname')).toHaveText('Chapters 2')
      await expect(dropped.locator('.draftspan')).toHaveText('0:03.5–0:05.5')
      await dropped.locator('.draftagain').click()
      await expect(held).toHaveCount(2)
      await expect(authedPage.locator('#drafts-dropped')).toHaveCount(0)
      const again = await request.get(`/project/${project._id}/drafts`, auth(token))
      expect((await again.json()).drafts.map(d => d.id)).toEqual(made.map(d => d.id))
      expect(await draftCues()).toHaveLength(2)

      // Dropped once more, for what Source shows.
      await held.nth(1).locator('.draftmark').check()
      await authedPage.locator('#drafts-drop').click()
      await authedPage.locator('#drafts-drop-yes').click()
      await expect(held).toHaveCount(1)

      // On Source, the draft sits under the project it came from.
      await authedPage.goto(`/#!/?project=${project._id}&stage=source`)
      const group = authedPage.locator(`.draftgroup[data-source="${project._id}"]`)
      await expect(group).toContainText('1 draft')
    })
  })
})
