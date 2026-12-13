import m from 'mithril'
import { auth } from '../Login'
import { TemplateEditor } from '../TemplateEditor'
import { AsyncButton, Empty, Flow, FlowPanel, Generate } from '../Stages'
import { requestProblem } from '../Problem'
import { seconds } from '../lanes/arith'

/**
 * Projects: the Source stage's project picker, as a panel.
 *
 * The first half of what the Source stage showed; the material it listed
 * beside the projects is the Media panel (Media.js) and the Templates panel
 * (Templates.js). What this
 * says about itself is as the stage said it:
 *
 * Stage 1 -- pick the project, see what material is available to it.
 *
 * This is now the only project selector in the app.
 *
 * There were two, fetching /project independently and rendering it
 * differently: this picker, and the table at #!/projects. Two components with
 * separate state for one list means they disagree -- generate a project here
 * and the table did not know, and neither told the other when a selection
 * changed. `Flow` is the single source now, and #!/projects redirects here.
 *
 * It absorbs what the table offered rather than dropping it: the edit-template
 * and create-video actions per project, which were the table's only reason to
 * exist beyond listing.
 */
const ProjectsPanel = {
  // Re-read on entering the stage.
  //
  // `Flow.load` caches, so it does not refetch on every draw -- but the cache
  // is module state and a hash navigation keeps it, so arriving at Source
  // after creating a project elsewhere showed the list from before. This panel
  // is the one place freshness matters, and it is mounted anew each time the
  // stage is entered, so this is once per visit rather than once per frame.
  oninit: () => Flow.load({ force: true }),
  view: () => {
    const current = m.route.param('project')
    const matches = Flow.matchingProjects()

    return m('.stagepanel#panel-source', [
      m('.panelhead', [
        m('h3', `Project${Flow.projects.length ? ` (${Flow.projects.length})` : ''}`),
        // A filter rather than pagination: the list is small enough to render
        // whole, and typing a name beats scrolling for one.
        Flow.projects.length > 3
          ? m('input#project-filter.filter', {
              type: 'search',
              placeholder: 'Filter projects',
              value: Flow.filter,
              oninput: e => {
                Flow.filter = e.target.value
              },
            })
          : null,
        // In the heading's row: a row of its own cost a phone a project.
        m(NewProject),
      ]),

      Flow.projects.length
        ? matches.length
          ? m(
              'ul.projectpicker',
              grouped(matches).map(({ project, drafts }) => [
                m(ProjectCard, { project, current }),
                drafts.length ? m(DraftGroup, { source: project, drafts, current }) : null,
              ])
            )
          : Empty(`Nothing matches "${Flow.filter}".`)
        : Generate(
            'No projects yet.',
            'Generate a demo project',
            () => auth('/demo/project', { method: 'POST' }),
            'project'
          ),

      // A project id in the URL that names nothing is worth saying out loud.
      // It arrives from a stale bookmark or a hand-edited link, and silently
      // ignoring it leaves the stages looking empty for no stated reason.
      current && Flow.projects.length && !Flow.project()
        ? m('p.stagewarn#unknown-project', [
            'No project with that id. ',
            m(
              'button.linklike',
              { onclick: () => m.route.set('/', { stage: 'source' }) },
              'Clear it'
            ),
          ])
        : null,

      // The template editor: a property of the selected project, so it sits
      // beside the project you selected, inside the stage flow and beside the
      // timeline.
      // No `key` here. A keyed vnode among unkeyed siblings makes mithril
      // reject the whole fragment -- "vnodes must either all have keys or none
      // have keys" -- and it throws during render, so this entire panel
      // produced no DOM at all. Not a subtle degradation: no project list, no
      // media, no warning above, and a timeline that stayed empty because the
      // panel that populates it never rendered. The key was there to reset the
      // editor when the selection changed, which ProjectTemplate now does by
      // watching the id itself.
      current ? m(ProjectTemplate) : null,
    ])
  },
}

/** Start an empty project, named, and open it on Source to fill. */
const NewProject = () => {
  let open = false
  let name = ''
  let busy = false
  let error = null

  const close = () => {
    open = false
    name = ''
    error = null
  }

  const create = () => {
    const title = name.trim()
    if (!title || busy) return
    busy = true
    error = null
    auth('/project', { method: 'POST', body: { name: title, logic: {}, edl: { clips: [] } } })
      .then(project => {
        busy = false
        close()
        Flow.projects = [project, ...Flow.projects.filter(p => p._id !== project._id)]
        m.route.set('/', { project: project._id, stage: 'source' })
      })
      .catch(e => {
        busy = false
        error = `Could not create the project: ${requestProblem(e) || 'no answer'}`
        m.redraw()
      })
  }

  return {
    view: () =>
      open
        ? m(
            'form.newproject#project-new-form',
            {
              onsubmit: e => {
                e.preventDefault()
                create()
              },
            },
            [
              m('input#project-new-name', {
                type: 'text',
                placeholder: 'Name',
                'aria-label': 'New project name',
                value: name,
                oninput: e => (name = e.target.value),
                oncreate: ({ dom }) => dom.focus(),
              }),
              m(AsyncButton, {
                id: 'project-new-create',
                type: 'submit',
                class: 'primary',
                busy,
                disabled: !name.trim(),
                label: 'Create',
                busyLabel: 'Creating…',
              }),
              m('button#project-new-cancel', { type: 'button', onclick: close }, 'Cancel'),
              error ? m('p.stageerror', error) : null,
            ]
          )
        : m(
            'button.newprojectopen#project-new',
            {
              type: 'button',
              title: 'New project: start an empty one, then add material to it',
              'aria-label': 'New project',
              onclick: () => (open = true),
            },
            [m('i.material-icons', { 'aria-hidden': 'true' }, 'add'), m('span.newprojectlabel', 'New project')]
          ),
  }
}

/** The selected project's logic and fields, collapsed until asked for.
 *
 * Collapsed because it is reference material: most visits to this stage are to
 * pick a project, not to inspect one. Open, it is the whole of what #!/editor
 * showed.
 */
const ProjectTemplate = () => {
  let open = false
  let shownFor = null

  return {
    view: () => {
      // Collapse when the selection moves on. Carrying an open editor from one
      // project to the next shows the new project's fields under the previous
      // one's heading, which reads as the edit having followed you across.
      const current = m.route.param('project')
      if (current !== shownFor) {
        shownFor = current
        open = false
      }

      return m('.projecttemplate', [
        m(
          'button.disclosure#template-toggle',
          {
            onclick: () => (open = !open),
            'aria-expanded': open ? 'true' : 'false',
            title: "The project's form and the logic that builds its clips: for a project made from a form",
          },
          [m('i.material-icons', open ? 'expand_more' : 'chevron_right'), 'Form and logic']
        ),
        open ? m('.templatebody', m(TemplateEditor)) : null,
      ])
    },
  }
}

/**
 * The projects with their drafts under them: each `{project, drafts}`, a draft
 * being a project carrying `source`, grouped under the project it came from
 * when that one is in the list, and listed on its own when it is not.
 */
export function grouped(projects) {
  const ids = new Set(projects.map(p => p._id))
  const drafts = new Map()
  const sources = []
  for (const p of projects) {
    const from = p.source && p.source.project
    if (from && ids.has(from)) {
      if (!drafts.has(from)) drafts.set(from, [])
      drafts.get(from).push(p)
    } else sources.push(p)
  }
  return sources.map(project => ({ project, drafts: drafts.get(project._id) || [] }))
}

/** A source's drafts, collapsed under it; open while one of them is the project open. */
const DraftGroup = () => {
  let open = null

  return {
    view: ({ attrs: { source, drafts, current } }) => {
      const holds = drafts.some(d => d._id === current)
      const shown = open === null ? holds : open
      return m('li.draftgroup', { 'data-source': source._id }, [
        m(
          'button.disclosure.draftgrouptoggle',
          {
            onclick: () => (open = !shown),
            'aria-expanded': shown ? 'true' : 'false',
            title: 'The drafts cut from this project by a recipe, on the Sculpt stage',
          },
          [
            m('i.material-icons', shown ? 'expand_more' : 'chevron_right'),
            `${drafts.length} draft${drafts.length === 1 ? '' : 's'}`,
          ]
        ),
        shown
          ? m(
              'ul.projectpicker.draftgroupitems',
              drafts.map(d => m(ProjectCard, { project: d, current }))
            )
          : null,
      ])
    },
  }
}

/** One project, with everything known about it and everything you can do. */
const ProjectCard = () => {
  // 'rename' while the row shows its name to type and its Delete; 'delete'
  // while it asks whether to. The name being typed.
  let asking = null
  let name = ''
  let busy = false
  let error = null

  const ask = (what, p) => {
    asking = what
    name = p.name || ''
    error = null
  }
  const failed = what => e => {
    busy = false
    error = `Could not ${what} the project: ${requestProblem(e) || 'no answer'}`
    m.redraw()
  }

  const rename = p => {
    const title = name.trim()
    if (!title || busy) return
    if (title === p.name) return ask(null, p)
    busy = true
    auth(`/project/${p._id}/name`, { method: 'PUT', body: { name: title } })
      .then(updated => {
        busy = false
        asking = null
        Flow.projects = Flow.projects.map(q => (q._id === p._id ? updated : q))
      })
      .catch(failed('rename'))
  }

  const remove = (p, current) => {
    if (busy) return
    busy = true
    auth(`/project/${p._id}`, { method: 'DELETE' })
      .then(() => {
        busy = false
        asking = null
        Flow.projects = Flow.projects.filter(q => q._id !== p._id)
        // The project open is gone: back to choosing one.
        if (current === p._id) m.route.set('/', { stage: 'source' })
      })
      .catch(failed('delete'))
  }

  /** The row while it asks: a name to type, or a delete to confirm. */
  const question = (p, current) =>
    m('li.projectrow.asking', { class: p._id === current ? 'active' : '' }, [
      asking === 'rename'
        ? m(
            'form.newproject.projectrename',
            {
              onsubmit: e => {
                e.preventDefault()
                rename(p)
              },
            },
            [
              m('input.projectrenamename', {
                type: 'text',
                'aria-label': `New name for ${p.name || 'this project'}`,
                maxlength: 200,
                value: name,
                oninput: e => (name = e.target.value),
                onkeydown: e => {
                  if (e.key === 'Escape') ask(null, p)
                },
                oncreate: ({ dom }) => {
                  dom.focus()
                  dom.select()
                },
              }),
              m(AsyncButton, {
                type: 'submit',
                class: 'primary projectrenamesave',
                busy,
                disabled: !name.trim(),
                label: 'Rename',
                busyLabel: 'Renaming…',
              }),
              m(
                'button.projectdeleteopen',
                {
                  type: 'button',
                  title: 'Delete this project; its drafts and its renders stay',
                  onclick: () => ask('delete', p),
                },
                'Delete…'
              ),
              m('button.projectrenamecancel', { type: 'button', onclick: () => ask(null, p) }, 'Cancel'),
            ]
          )
        : m('span.mediaconfirm.projectdeleteconfirm', [
            `Delete ${p.name || 'this project'}? Its drafts and its renders stay. `,
            m(
              'button.projectdeleteyes',
              { type: 'button', disabled: busy, onclick: () => remove(p, current) },
              'Delete'
            ),
            m('button.projectdeleteno', { type: 'button', onclick: () => ask(null, p) }, 'Keep'),
          ]),
      error ? m('p.stageerror', { role: 'alert' }, error) : null,
    ])

  return {
  view: vnode => {
    const p = vnode.attrs.project
    if (asking) return question(p, vnode.attrs.current)
    const clips = ((p.edl || {}).clips || []).length
    const duration = (p.edl || {}).duration
    const size = p.render_settings
      ? `${p.render_settings.width}×${p.render_settings.height}`
      : null

    return m('li.projectrow', { class: p._id === vnode.attrs.current ? 'active' : '' }, [
      m(
        'button.projectchoice',
        {
          title: 'Open this project on the timeline',
          class: p._id === vnode.attrs.current ? 'active' : '',
          onclick: () => m.route.set('/', { project: p._id, stage: 'edit' }),
        },
        [
          m('span.projectname', p.name || '(unnamed)'),
          // What the old table could not show: whether there is anything to
          // edit, how long it runs, and what it last rendered at.
          m('span.projectmeta', [
            p.source ? m('span.projectdraft', 'draft') : null,
            m('span.projectclips', `${clips} clip${clips === 1 ? '' : 's'}`),
            duration ? m('span.projectduration', seconds(duration)) : null,
            size ? m('span.projectsize', size) : null,
            p.destination ? m('span.projectdest', `→ ${p.destination}`) : null,
          ]),
        ]
      ),
      // Carried over from the projects table, which was the only place these
      // lived.
      m('.projectactions', [
        // Both actions stay inside the flow. They used to leave it for
        // #!/editor and #!/form, which had no rail and no way back to the
        // project you had just been looking at.
        m(
          'button.iconaction',
          {
            title: 'Edit the template for this project',
            'aria-label': `Edit the template for ${p.name || 'this project'}`,
            onclick: () => m.route.set('/', { project: p._id, stage: 'source' }),
          },
          m('i.material-icons', { 'aria-hidden': 'true' }, 'edit')
        ),
        m(
          'button.iconaction',
          {
            title: 'Create a video from this project',
            'aria-label': `Create a video from ${p.name || 'this project'}`,
            onclick: () => m.route.set('/', { project: p._id, stage: 'render' }),
          },
          m('i.material-icons', { 'aria-hidden': 'true' }, 'video_call')
        ),
        // One button for both, so a narrow panel keeps room for the name.
        m(
          'button.iconaction.projectmore',
          {
            title: 'Rename or delete this project',
            'aria-label': `Rename or delete ${p.name || 'this project'}`,
            onclick: () => ask('rename', p),
          },
          m('i.material-icons', { 'aria-hidden': 'true' }, 'more_vert')
        ),
      ]),
    ])
  },
  }
}

/** The project picker, loading the flow's lists as the stage panel did. */
export const Projects = FlowPanel(ProjectsPanel)

export default Projects
