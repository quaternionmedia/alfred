/**
 * Editing by text: words deleted from the Transcript panel cut the timeline.
 *
 * # Recipe: cut the video by deleting words
 *
 * Select words and press Delete; the cut saves itself. Ctrl+Z, or Undo, takes
 * a cut back. A trim moves the words with the picture, and a draft keeps them
 * with its timeline.
 * Desktop and phone; the @slow test transcribes via the stub engine.
 */

const { test, expect, expectSaved, savesSoFar, letSavesThrough } = require('./fixtures')

// These check what reaches the server.
test.use({ saves: 'real' })

// Stub engine fixture: tone at 0.5-1.5 and 2.0-3.2 s.
const FIXTURE = 'videos/e2e-speech.wav'

const auth = token => ({ headers: { Authorization: token } })

/** The speech, then 2 s of colour, placed end to end. */
const SPOKEN = {
  clips: [
    { type: 'audio', name: FIXTURE, duration: 4, start: 0, inpoint: 0, outpoint: 4, fadeIn: 0, fadeOut: 0 },
    { type: 'template', name: 'makeColor', duration: 2, start: 4, fadeIn: 0, fadeOut: 0, data: { color: '#203040' } },
  ],
  duration: 6,
}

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

const WORDS = [...spoken(0, 'One two three', 0), ...spoken(3, 'four five six', 1)]
const CAPTIONS = [
  { start: 0, end: 3, text: 'One two three' },
  { start: 3, end: 6, text: 'four five six' },
]

/** A project of the caller's own for one test, removed after it. */
async function withProject(request, token, edl, use) {
  const created = await request.post('/project', {
    ...auth(token),
    data: {
      name: `transcript ${test.info().title.slice(0, 40)} ${test.info().workerIndex}-${Date.now()}`,
      logic: {},
      edl,
    },
  })
  expect(created.status(), await created.text()).toBe(200)
  const project = await created.json()
  try {
    await use(project)
  } finally {
    await request.delete(`/project/${project._id}`, auth(token))
  }
}

async function wordsOf(request, token, project) {
  const res = await request.get(`/project/${project._id}/captions/words`, auth(token))
  expect(res.status()).toBe(200)
  return (await res.json()).words
}

async function captionsOf(request, token, project) {
  return (await (await request.get(`/project/${project._id}/captions`, auth(token))).json()).captions
}

async function timelineOf(request, token, project) {
  return (await (await request.get(`/project/${project._id}`, auth(token))).json()).edl
}

/** Store `words` and `captions` as a transcription would. */
async function transcribed(request, token, project, words = WORDS, captions = CAPTIONS) {
  const res = await request.put(`/project/${project._id}/captions`, {
    ...auth(token),
    data: { captions, words },
  })
  expect(res.status(), await res.text()).toBe(200)
}

/** Seconds to the ms; null stays null. */
const ms = n => (n === null || n === undefined ? null : Math.round(Number(n) * 1000) / 1000)

/** The playhead, from the transport's timecode. */
const playhead = async page => {
  const [m, s] = (await page.locator('.timecode').innerText()).split(':')
  return Number(m) * 60 + Number(s)
}

const words = page => page.locator('#transcript-text .word')
const going = page => page.locator('#transcript-text .word.going')

const phone = () => test.info().project.name === 'phone'

/**
 * Open Edit with the Transcript panel shown: its tab at 1200x800, the stage's switch on a
 * phone. The phone is a tall one: a drag near a scrolling panel's edge scrolls it, and on a
 * short phone the whole panel is near its edge.
 */
async function openTranscript(page, project) {
  await page.setViewportSize(phone() ? { width: 390, height: 1100 } : { width: 1200, height: 800 })
  await page.goto(`/#!/?project=${project._id}&stage=edit`)
  await showTranscript(page)
}

/** The Transcript panel, on the Edit stage already open. */
async function showTranscript(page) {
  await expect(page.locator('#timeline .clip').first()).toBeVisible()
  const tab = page.locator('#paneltab-transcript')
  if (test.info().project.name === 'phone') {
    // No tab: the Edit stage's switch, Captions shown until it is used.
    await expect(tab).toHaveCount(0)
    await expect(page.locator('#panel-captions')).toBeVisible()
    await page.locator('#flowswitch-transcript').click()
    await expect(page.locator('#panel-captions')).toHaveCount(0)
  } else {
    await tab.click()
  }
  await expect(page.locator('#panel-transcript')).toBeVisible()
}

/**
 * Mouse-drag from word `a` to word `b`, from the middle of the panel: a drag begun
 * at its edge scrolls it, and the words leave the pointer.
 */
async function dragAcross(page, a, b) {
  await a.evaluate(word => word.scrollIntoView({ block: 'center' }))
  const from = await a.boundingBox()
  const to = await b.boundingBox()
  await page.mouse.move(from.x + 2, from.y + from.height / 2)
  await page.mouse.down()
  await page.mouse.move(to.x + to.width - 2, to.y + to.height / 2, { steps: 8 })
  await page.mouse.up()
}

/** Skip without an audio engine, as captions.spec.js does. */
async function needEngine(request, token) {
  const health = await (await request.get('/health', auth(token))).json()
  const engine = health.audio_engine || {}
  test.skip(!engine.configured, 'no audio engine is configured on this stack')
  test.skip(/vox\.media/.test(engine.detail || ''), `the vendored vox has no media client: ${engine.detail}`)
  expect(engine.ok, engine.detail).toBe(true)
}

/** What each paragraph says: its words, without the label naming who said it. */
const said = page =>
  page
    .locator('#transcript-text .transcriptpara')
    .evaluateAll(paras => paras.map(p => [...p.querySelectorAll('.word')].map(w => w.textContent).join(' ')))

test.describe('@slow from the transcription to the cut', () => {
  test('words deleted from the transcript cut the timeline, the captions and the words', async ({
    authedPage,
    request,
    token,
  }) => {
    /**
     * Transcribe from the empty panel, delete "first thing": timeline, captions
     * and words all lose the half second, saved together.
     */
    test.setTimeout(180_000)
    await needEngine(request, token)
    await withProject(request, token, SPOKEN, async project => {
      await openTranscript(authedPage, project)
      await expect(authedPage.locator('#transcript-empty')).toContainText('No transcript yet')
      await authedPage.locator('#transcript-transcribe').click()
      await expect(authedPage.locator('#transcript-job')).toHaveAttribute('data-state', 'done', {
        timeout: 150_000,
      })

      await expect(words(authedPage)).toHaveCount(9)
      await expect.poll(() => said(authedPage)).toEqual([
        'the first thing said',
        'and then a second line',
      ])
      const heard = await wordsOf(request, token, project)
      const [first, thing] = [heard[1], heard[2]]
      expect([first.text, thing.text]).toEqual(['first', 'thing'])
      const before = await captionsOf(request, token, project)
      expect(before.map(c => c.text)).toEqual(['the first thing said', 'and then a second line'])

      // Click, shift-click: both struck through.
      await words(authedPage).nth(1).click()
      await words(authedPage).nth(2).click({ modifiers: ['Shift'] })
      await expect(going(authedPage)).toHaveText(['first', 'thing'])
      await expect(authedPage.locator('#transcript-cut')).toContainText('Cut 2 words')

      await authedPage.keyboard.press('Delete')
      await expect(words(authedPage)).toHaveCount(7)
      await expect.poll(async () => (await said(authedPage))[0]).toBe('the said')
      await expect(going(authedPage)).toHaveCount(0)
      // The sound clip is split: three clips.
      await expect(authedPage.locator('#timeline .clip')).toHaveCount(3)

      const removed = Math.round((thing.end - first.start) * 1000) / 1000
      await expectSaved(authedPage, {})

      // Mutation: don't shift parts after the cut -- fails.
      const edl = await timelineOf(request, token, project)
      expect(ms(edl.duration)).toBe(ms(6 - removed))
      expect(edl.clips.map(c => [c.name, ms(c.start), ms(c.inpoint), ms(c.outpoint)])).toEqual([
        [FIXTURE, 0, 0, ms(first.start)],
        [FIXTURE, ms(first.start), ms(thing.end), 4],
        ['makeColor', ms(4 - removed), null, null],
      ])

      const after = await captionsOf(request, token, project)
      // First caption trimmed, and says what is left of it; second moved up.
      expect(after.map(c => c.text)).toEqual(['the said', 'and then a second line'])
      expect(after[0].start).toBeCloseTo(before[0].start, 3)
      expect(after[0].end).toBeCloseTo(before[0].end - removed, 3)
      expect(after[1].start).toBeCloseTo(before[1].start - removed, 3)
      expect(after[1].end).toBeCloseTo(before[1].end - removed, 3)

      const kept = await wordsOf(request, token, project)
      expect(kept.map(w => w.text)).toEqual(['the', 'said', 'and', 'then', 'a', 'second', 'line'])
      expect(kept[1].start).toBeCloseTo(first.start, 3)
      expect(kept[2].start).toBeCloseTo(heard[4].start - removed, 3)
    })
  })
})

test.describe('the transcript', () => {
  test('a drag selects words, and Cut takes them, however they were selected', async ({
    authedPage,
    request,
    token,
  }) => {
    /** "three four" spans the clip boundary: both clips lose a second, and each caption a word. */
    await withProject(request, token, COLOUR, async project => {
      await transcribed(request, token, project)
      await openTranscript(authedPage, project)
      await expect(words(authedPage)).toHaveCount(6)

      await dragAcross(authedPage, words(authedPage).nth(2), words(authedPage).nth(3))
      await expect(going(authedPage)).toHaveText(['three', 'four'])
      await expect(authedPage.locator('#transcript-cut')).toContainText('Cut 2 words, 2 s')
      await authedPage.locator('#transcript-cut').click()

      await expect(words(authedPage)).toHaveText(['One', 'two', 'five', 'six'])
      await expect(authedPage.locator('#transcript-last')).toContainText('2 s shorter')
      // Mutation: a cut that does not count the captions it rewrote -- fails.
      await expect(authedPage.locator('#transcript-last')).toContainText(
        '2 captions now say only the words left'
      )
      // End: playhead to the timeline's end.
      await authedPage.keyboard.press('End')
      await expect.poll(() => playhead(authedPage)).toBeCloseTo(4, 1)

      await expectSaved(authedPage, {})
      const edl = await timelineOf(request, token, project)
      expect(edl.clips.map(c => [c.start, c.duration, c.inpoint ?? null])).toEqual([
        [0, 2, null],
        // Resumes one second in.
        [2, 2, 1],
      ])
      // Mutation: keep a caption's text through a cut -- fails.
      expect(await captionsOf(request, token, project)).toEqual([
        { start: 0, end: 2, text: 'One two' },
        { start: 2, end: 4, text: 'five six' },
      ])
    })
  })

  test('a double-click selects one word, and Backspace cuts it', async ({
    authedPage,
    request,
    token,
  }) => {
    /** The cut stays the page's until Save. */
    await withProject(request, token, COLOUR, async project => {
      await transcribed(request, token, project)
      await openTranscript(authedPage, project)
      await words(authedPage).nth(4).dblclick()
      await expect(going(authedPage)).toHaveText(['five'])
      await authedPage.keyboard.press('Backspace')
      await expect(words(authedPage)).toHaveText(['One', 'two', 'three', 'four', 'six'])
      // Unsaved until Save.
      expect((await wordsOf(request, token, project)).length).toBe(6)
    })
  })

  test('clicking a word moves the playhead to it, and the word playing is marked', async ({
    authedPage,
    request,
    token,
  }) => {
    /** Click seeks and drops the selection; Escape drops it; playback marks the word. */
    await withProject(request, token, COLOUR, async project => {
      await transcribed(request, token, project)
      await openTranscript(authedPage, project)

      await words(authedPage).nth(3).click()
      await expect.poll(() => playhead(authedPage)).toBeCloseTo(3, 1)
      await expect(words(authedPage).nth(3)).toHaveClass(/current/)
      await expect(going(authedPage)).toHaveCount(0)

      await dragAcross(authedPage, words(authedPage).nth(0), words(authedPage).nth(1))
      await expect(going(authedPage)).toHaveCount(2)
      await authedPage.keyboard.press('Escape')
      await expect(going(authedPage)).toHaveCount(0)
      await expect(authedPage.locator('#transcript-cut')).toBeDisabled()

      // Playing from "four" moves the mark to "five".
      await authedPage.locator('#playpause').click()
      await expect(words(authedPage).nth(4)).toHaveClass(/current/, { timeout: 5000 })
      await authedPage.locator('#playpause').click()
    })
  })

  test('without a transcript the panel says how to get one', async ({ authedPage, request, token }) => {
    /** One line and a Transcribe button. */
    await withProject(request, token, COLOUR, async project => {
      await openTranscript(authedPage, project)
      await expect(authedPage.locator('#transcript-empty')).toBeVisible()
      await expect(authedPage.locator('#transcript-transcribe')).toBeVisible()
      await expect(words(authedPage)).toHaveCount(0)
      await expect(authedPage.locator('#transcript-cut')).toHaveCount(0)
    })
  })
})

test.describe('undo', () => {
  /** Ctrl+Z at a desk; the Undo button on a phone, which has no keys. */
  const undo = page =>
    phone() ? page.locator('#undo').click() : page.keyboard.press('Control+z')

  test('Undo puts back what a cut took: the words, the clips and the captions', async ({
    authedPage,
    request,
    token,
  }) => {
    /**
     * Two cuts are undone one at a time, last first. The words come back
     * selected, so Delete would cut them again; the second undo is the
     * project as it was, and the server comes back to it.
     */
    await withProject(request, token, COLOUR, async project => {
      await transcribed(request, token, project)
      await openTranscript(authedPage, project)
      await expect(authedPage.locator('#undo')).toBeDisabled()

      await words(authedPage).nth(1).dblclick()
      await expect(going(authedPage)).toHaveText(['two'])
      await authedPage.keyboard.press('Delete')
      await expect(words(authedPage)).toHaveText(['One', 'three', 'four', 'five', 'six'])
      await words(authedPage).nth(3).dblclick()
      await expect(going(authedPage)).toHaveText(['five'])
      await authedPage.keyboard.press('Delete')
      await expect(words(authedPage)).toHaveText(['One', 'three', 'four', 'six'])
      await expect(authedPage.locator('#timeline .clip')).toHaveCount(4)

      // Mutation: drop Transcript.undo's restore of the words -- fails.
      await undo(authedPage)
      await expect(words(authedPage)).toHaveText(['One', 'three', 'four', 'five', 'six'])
      await expect(going(authedPage)).toHaveText(['five'])
      await expect(authedPage.locator('#timeline .clip')).toHaveCount(3)
      await expect(authedPage.locator('#transcript-last')).toContainText('Undid a cut of 1 word')

      await undo(authedPage)
      await expect(words(authedPage)).toHaveText(['One', 'two', 'three', 'four', 'five', 'six'])
      await expect(authedPage.locator('#timeline .clip')).toHaveCount(2)
      await expect(authedPage.locator('#undo')).toBeDisabled()
      // A cut that saved itself meanwhile is saved back.
      await expect.poll(async () => (await wordsOf(request, token, project)).length).toBe(6)
    })
  })

  test('a saved cut can be undone, and that saves too; a split is undone first, and another change keeps the cut', async ({
    authedPage,
    request,
    token,
  }) => {
    /**
     * Undo after a cut has saved puts the project back as it was, and that
     * saves too. A split after a cut is taken back first. A change Undo does
     * not hold, made after a cut, keeps it: Undo takes an edit back only while
     * nothing else has changed since.
     */
    await withProject(request, token, COLOUR, async project => {
      await transcribed(request, token, project)
      await openTranscript(authedPage, project)
      await words(authedPage).nth(1).dblclick()
      await expect(going(authedPage)).toHaveText(['two'])
      await authedPage.keyboard.press('Delete')
      await expectSaved(authedPage, {})
      expect((await wordsOf(request, token, project)).map(w => w.text)).toEqual([
        'One',
        'three',
        'four',
        'five',
        'six',
      ])

      const cut = await savesSoFar(authedPage, 'save-state')
      await undo(authedPage)
      await expect(words(authedPage)).toHaveCount(6)
      await expectSaved(authedPage, { since: cut })
      expect(await wordsOf(request, token, project)).toEqual(WORDS)
      expect(await captionsOf(request, token, project)).toEqual(CAPTIONS)
      expect((await timelineOf(request, token, project)).clips.map(c => c.duration)).toEqual([3, 3])

      // "two" is selected again: cut it, then split "five"'s clip at the word.
      await authedPage.keyboard.press('Delete')
      await expect(words(authedPage)).toHaveCount(5)
      await expect(authedPage.locator('#undo')).toBeEnabled()
      await words(authedPage).nth(3).click()
      await expect.poll(() => playhead(authedPage)).toBeCloseTo(3, 1)
      await authedPage.keyboard.press('s')
      await expect(authedPage.locator('#timeline .clip')).toHaveCount(4)
      // Mutation: drop cutAtPlayhead's Transcript.remember -- Undo does nothing, 4 clips, fails.
      await undo(authedPage)
      await expect(authedPage.locator('#timeline .clip')).toHaveCount(3)
      await expect(words(authedPage)).toHaveCount(5)

      // A colour typed for a clip is not an edit Undo holds, so the cut before it stays.
      if (phone()) return
      await authedPage.locator('#timeline .clip').first().click()
      await authedPage.locator('#paneltab-template').click()
      await authedPage.locator('#param-color').fill('#112233')
      // Mutation: make undoable() ignore the timeline -- enabled, fails.
      await expect(authedPage.locator('#undo')).toBeDisabled()
    })
  })
})

test.describe('words follow the picture', () => {
  test('a trim moves the words and the captions with it, and the toolbar saves all three', async ({
    authedPage,
    request,
    token,
  }) => {
    /**
     * The first clip trimmed to half its length: "three" goes with its end,
     * "two" is cut short, the second clip's words and caption move up, and
     * the first caption says what it has left. The toolbar's save writes
     * the timeline, the captions and the words in one request.
     */
    await withProject(request, token, COLOUR, async project => {
      await transcribed(request, token, project)
      await openTranscript(authedPage, project)
      await expect(words(authedPage)).toHaveCount(6)

      await authedPage.locator('#TTools [data-tool="trim"]').click()
      const clip = authedPage.locator('#timeline .clip').first()
      await clip.scrollIntoViewIfNeeded()
      const box = await clip.boundingBox()
      const y = box.y + box.height / 2
      await authedPage.mouse.move(box.x + box.width - 4, y)
      await authedPage.mouse.down()
      await authedPage.mouse.move(box.x + box.width / 2 - 4, y, { steps: 8 })
      await authedPage.mouse.up()

      // Mutation: drop Transcript.follow from the trim's release -- "three" stays, fails.
      await expect(words(authedPage)).toHaveText(['One', 'two', 'four', 'five', 'six'])

      // Saved with the trim: the timeline, the captions and the words in one request.
      const path = `/project/${project._id}/captions`
      const saved = await authedPage.waitForResponse(
        r => r.request().method() === 'PUT' && new URL(r.url()).pathname === path
      )
      expect(saved.request().postDataJSON().timeline.clips).toHaveLength(2)

      const edl = await timelineOf(request, token, project)
      const first = edl.clips[0].duration
      expect(first).toBeGreaterThan(1)
      expect(first).toBeLessThan(2)
      const kept = await wordsOf(request, token, project)
      expect(kept.map(w => w.text)).toEqual(['One', 'two', 'four', 'five', 'six'])
      expect(kept[1].end).toBeCloseTo(first, 3)
      expect(kept[2].start).toBeCloseTo(first, 3)
      const captions = await captionsOf(request, token, project)
      expect(captions.map(c => c.text)).toEqual(['One two', 'four five six'])
      expect(captions[0].end).toBeCloseTo(first, 3)
      expect(captions[1].start).toBeCloseTo(first, 3)
      expect(captions[1].end).toBeCloseTo(first + 3, 3)

      // The trim is taken back as a cut is: the clip, "three" and the captions, saved again.
      // Mutation: drop Transcript.remember from Transcript.follow -- Undo stays disabled, fails.
      await authedPage.locator('#undo').click()
      await expect(words(authedPage)).toHaveText(['One', 'two', 'three', 'four', 'five', 'six'])
      await expect.poll(async () => (await wordsOf(request, token, project)).length).toBe(6)
      expect((await timelineOf(request, token, project)).clips.map(c => c.duration)).toEqual([3, 3])
      expect(await captionsOf(request, token, project)).toEqual(CAPTIONS)
    })
  })
})

test.describe('what an edit shows', () => {
  test('a longer clip says what was said over what it shows, and saves it', async ({
    authedPage,
    request,
    token,
  }) => {
    /**
     * The first two seconds of the speech, then colour. Trimmed longer, the
     * clip shows its file past two seconds, which the project holds no words
     * for: the editor asks what was said there, puts it where the clip plays
     * it, and saves it with the trim. The answer is served here, in the
     * file's seconds, so this holds the editor to its half; the server's half
     * is `tests/unit/test_said.py` and the said route's tests.
     *
     * Mutation: drop the ask from `Transcript.apply` -- "three" never
     * arrives, and this fails.
     */
    const short = {
      clips: [
        { ...SPOKEN.clips[0], duration: 2, outpoint: 2 },
        { ...SPOKEN.clips[1], start: 2 },
      ],
      duration: 4,
    }
    await withProject(request, token, short, async project => {
      await transcribed(
        request,
        token,
        project,
        [
          { start: 0.5, end: 0.9, text: 'One', segment: 0 },
          { start: 1.1, end: 1.5, text: 'two', segment: 0 },
        ],
        [{ start: 0.5, end: 1.5, text: 'One two' }]
      )
      const asked = []
      await authedPage.route(
        url => url.pathname === `/project/${project._id}/captions/said`,
        async route => {
          const body = route.request().postDataJSON()
          asked.push(body)
          await route.fulfill({
            json: {
              said: body.windows.map(window => ({
                ...window,
                words: [
                  { start: 2.2, end: 2.6, text: 'three', segment: 4 },
                  { start: 2.8, end: 3.0, text: 'four', segment: 4 },
                  { start: 3.7, end: 3.9, text: 'beyond', segment: 5 },
                ],
                captions: [{ start: 2.2, end: 3.0, text: 'three four' }],
              })),
            },
          })
        }
      )
      await openTranscript(authedPage, project)
      await expect(words(authedPage)).toHaveCount(2)

      await authedPage.locator('#TTools [data-tool="trim"]').click()
      const clip = authedPage.locator('#timeline .clip').first()
      await clip.scrollIntoViewIfNeeded()
      const box = await clip.boundingBox()
      const scale = box.width / 2
      const y = box.y + box.height / 2
      await authedPage.mouse.move(box.x + box.width - 4, y)
      await authedPage.mouse.down()
      // About 1.3 s longer: to 3.3 s of the file, short of "beyond".
      await authedPage.mouse.move(box.x + box.width - 4 + Math.round(1.3 * scale), y, { steps: 8 })
      await authedPage.mouse.up()

      await expect(words(authedPage)).toHaveText(['One', 'two', 'three', 'four'])
      expect(asked).toHaveLength(1)
      const [window] = asked[0].windows
      expect(window.name).toBe(FIXTURE)
      expect(window.start).toBeCloseTo(2, 3)
      expect(window.end).toBeCloseTo(3.3, 1)

      // Saved with the trim, in timeline seconds: the clip starts at 0, so as said.
      await expect
        .poll(async () => (await wordsOf(request, token, project)).map(w => w.text))
        .toEqual(['One', 'two', 'three', 'four'])
      const kept = await wordsOf(request, token, project)
      expect(kept[2].start).toBeCloseTo(2.2, 3)
      // A stretch of speech of its own, numbered on from the project's.
      expect(kept[2].segment).toBe(1)
      const captions = await captionsOf(request, token, project)
      expect(captions.map(c => c.text)).toEqual(['One two', 'three four'])
    })
  })
})

test.describe('a draft', () => {
  // Kept, not saved, until the test lets saves through.
  test.use({ saves: 'refused' })

  test('a cut kept as a draft comes back with the captions and the words it moved', async ({
    authedPage,
    request,
    token,
  }) => {
    /**
     * Cut "five" while saves fail, and leave the page. Opened again, the
     * project shows as saved, words and all, and offers the cut back; Restore
     * brings the timeline, the captions and the words together, and once the
     * server answers they save together.
     */
    await withProject(request, token, COLOUR, async project => {
      await transcribed(request, token, project)
      await openTranscript(authedPage, project)
      await words(authedPage).nth(4).dblclick()
      await expect(going(authedPage)).toHaveText(['five'])
      await authedPage.keyboard.press('Delete')
      await expect(words(authedPage)).toHaveText(['One', 'two', 'three', 'four', 'six'])

      await authedPage.reload()
      await showTranscript(authedPage)
      await expect(words(authedPage)).toHaveCount(6)
      await expect(authedPage.locator('#draft-offer')).toContainText(
        'the captions and words that moved with them'
      )
      await authedPage.locator('#draft-restore').click()
      // Mutation: drop Transcript.restore from Draft.restore -- six words, fails.
      await expect(words(authedPage)).toHaveText(['One', 'two', 'three', 'four', 'six'])
      await expect(authedPage.locator('#timeline .clip')).toHaveCount(3)
      await expect(authedPage.locator('#save-state')).toHaveAttribute('data-state', 'failed', {
        timeout: 15000,
      })

      await letSavesThrough(authedPage)
      await authedPage.locator('#save-state-retry').click()
      await expectSaved(authedPage, {})
      expect((await wordsOf(request, token, project)).map(w => w.text)).toEqual([
        'One',
        'two',
        'three',
        'four',
        'six',
      ])
      expect(await captionsOf(request, token, project)).toEqual([
        { start: 0, end: 3, text: 'One two three' },
        { start: 3, end: 5, text: 'four six' },
      ])
      expect((await timelineOf(request, token, project)).duration).toBe(5)
    })
  })
})
