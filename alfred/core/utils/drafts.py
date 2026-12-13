"""Making a source's drafts: the worker's half of `POST /project/{id}/drafts`.

`make_drafts` takes the source project as stored, the recipes asked for with
their values, and the collections, and leaves one project per draft each
recipe made (`utils.sculpt.run`), with its captions and its words moved into
it, named for the source and the recipe and numbered on from the source's
drafts of that label, carrying `source`
(`models.drafts.DraftSource`); and on the source, a cue per span a draft
took, under the source `alfred-drafts`, so the Cues lane shows what each
draft took and a draft's cue is dropped with it.

The timeline's measures come from `utils.measures`, kept beside the library,
so a source measured once is measured once however many times recipes run
over it; a file that cannot be measured is a note, and the recipes run over
what there is. Where a recipe has a `label` step, the language engine reads
the source's words once per run (`utils.language_engine`), kept the same way
by what was read, and each draft is named by the topic live over it; without
an engine the draft keeps its recipe's name and the job says why. Where the
step asks a category or a score, the labeller (`utils.labeller`) is handed to
the run and asked a candidate at a time; without one the job says why.
"""

from datetime import datetime, timezone
from typing import List, Optional, Sequence, Tuple

from bson import ObjectId

from ..models.cues import Cue, checked_cues
from ..models.drafts import CUE_KIND, CUE_SOURCE
from ..models.recipes import RecipeError
from . import analyses, labeller, language_engine, measures, sculpt
from .recipes_builtin import BY_NAME

# Where recipes are kept: beanie names the collection after the class.
RECIPES = 'Recipe'

# What a reading of a source's words is kept under, beside the library.
READING = 'reading'


class UnknownRecipe(LookupError):
    """No recipe of that name or id for this owner."""


def find_recipe(reference: str, owner, recipes) -> dict:
    """The recipe `reference` names: a built-in by its name, or one of the
    owner's by its id, from the `recipes` collection."""
    if reference in BY_NAME:
        return dict(BY_NAME[reference])
    if ObjectId.is_valid(reference):
        found = recipes.find_one({'_id': ObjectId(reference), 'owner': owner})
        if found is not None:
            return found
    raise UnknownRecipe(f'no recipe is named {reference!r}')


def draft_name(source_name, recipe_label, number) -> str:
    return f'{source_name or "source"} – {recipe_label} {number}'


def numbered(name) -> Tuple[str, int]:
    """A draft's name as `(label, number)`: what follows its source's name,
    less the number it ends with; `('', 0)` for a name that ends with none."""
    label, _, number = str(name or '').split(' – ', 1)[-1].rpartition(' ')
    return (label, int(number)) if label and number.isdigit() else ('', 0)


def numbers_used(source: dict, projects) -> dict:
    """The highest number under each label among the source's drafts, held
    and dropped, so a later run numbers on and no two share a name."""
    names = [
        d.get('name')
        for d in projects.find({'source.project': str(source['_id'])}, {'name': 1})
    ] + [d.get('name') for d in source.get('drafts_dropped') or []]
    used: dict = {}
    for label, number in map(numbered, names):
        used[label] = max(used.get(label, 0), number)
    return used


def draft_document(
    source: dict, recipe: dict, values: dict, draft: sculpt.Draft, made_at
) -> dict:
    """A draft as a project the editor opens."""
    timeline = draft.timeline
    return {
        'name': draft_name(
            source.get('name'),
            draft.title or recipe.get('label') or recipe['name'],
            draft.number,
        ),
        'description': draft.description,
        'owner': source.get('owner'),
        'logic': {},
        'fields': [],
        'edl': {'clips': timeline['clips'], 'duration': timeline['duration']},
        'captions': timeline['captions'],
        'words': timeline['words'],
        # Drawn into renders only where the recipe said so.
        'caption_style': {
            **(source.get('caption_style') or {}),
            'enabled': draft.captions_drawn,
        },
        'render_settings': draft.render_settings or source.get('render_settings'),
        'destination': source.get('destination'),
        'source': {
            'project': str(source['_id']),
            'recipe': str(recipe.get('_id') or recipe['name']),
            'values': dict(values or {}),
            'spans': draft.spans,
            'scores': draft.scores,
            'category': draft.category,
            'made_at': made_at,
            'made_duration': timeline['duration'],
        },
    }


def cues_for(drafts: Sequence[Tuple[ObjectId, dict, dict]]) -> List[dict]:
    """A cue per span each draft took: `(id, document, recipe)` each."""
    cues = []
    for draft_id, document, _ in drafts:
        for start, end in document['source']['spans']:
            cues.append(
                Cue(
                    start=start,
                    end=end,
                    label=document['name'].split(' – ', 1)[-1],
                    kind=CUE_KIND,
                    state='made',
                    source=CUE_SOURCE,
                    ref=str(draft_id),
                    note=document.get('description') or None,
                ).model_dump()
            )
    return cues


def marked(held: Sequence[dict], cues: Sequence[dict]) -> List[dict]:
    """`cues` beside the `held` ones, in the order a project keeps its cues."""
    ordered = checked_cues([Cue.model_validate(c) for c in [*held, *cues]])
    return [c.model_dump() for c in ordered]


def mark_source(source: dict, cues: List[dict], projects) -> None:
    """Add `cues` to the source's: a run's drafts are marked beside those of
    the runs before it, and a draft's cue goes when the draft is dropped."""
    projects.update_one(
        {'_id': source['_id']},
        {'$set': {'cues': marked(source.get('cues') or [], cues)}},
    )


def again(source: dict, kept: dict, made_at) -> Optional[dict]:
    """A dropped draft as a project once more, from what its source keeps of
    it (`models.drafts.DroppedDraft`): the spans it took, cut from the source
    as it stands, under the name and the id it had. What the recipe took out
    inside those spans and what was edited in the draft are not kept, so
    neither is made again. None when the source has nothing left there."""
    spans = [[float(a), float(b)] for a, b in kept.get('spans') or []]
    reading = sculpt.Source(
        clips=(source.get('edl') or {}).get('clips') or [],
        captions=source.get('captions') or [],
        words=source.get('words') or [],
    )
    where = ', '.join(
        f'{sculpt.timecode(a)}-{sculpt.timecode(b)}' for a, b in sorted(spans)
    )
    draft = sculpt.make_draft(
        reading,
        spans,
        [],
        1,
        f'{where} of the source, made again after it was dropped',
        kept.get('scores') or {},
    )
    if draft is None:
        return None
    document = draft_document(
        source, {'name': kept.get('recipe') or ''}, kept.get('values'), draft, made_at
    )
    if kept.get('name'):
        document['name'] = kept['name']
    held = str(kept.get('id') or '')
    document['_id'] = ObjectId(held) if ObjectId.is_valid(held) else ObjectId()
    return document


def topics_of(source: dict) -> Tuple[List[dict], Optional[str]]:
    """The topics the language engine reads over the source's words, kept
    beside the library by the engine asked and what was read; or none, and
    why: no words, no engine, or the engine's failure, in one line."""
    lines = language_engine.lines_of(source.get('words') or [])
    if not lines:
        return [], 'the source has no words to read'
    key = [READING, language_engine.describe(), language_engine.digest(lines)]
    kept = analyses.get(key)
    if isinstance(kept, list):
        return kept, None
    try:
        reading = language_engine.read(lines, str(source.get('_id')))
    except language_engine.LanguageEngineError as exc:
        return [], str(exc)
    analyses.put(key, reading.topics)
    return reading.topics, None


def wants_titles(recipes: Sequence[dict]) -> bool:
    return any(
        step.get('op') == 'label'
        for recipe in recipes
        for step in recipe.get('steps') or []
    )


def wants_labels(recipes: Sequence[dict]) -> bool:
    """Whether a `label` step asks a labeller anything: categories, or a score."""
    return any(
        step.get('op') == 'label'
        and bool(str(step.get('categories') or '').strip() or step.get('score'))
        for recipe in recipes
        for step in recipe.get('steps') or []
    )


def labeller_for(recipes: Sequence[dict]):
    """The labeller the recipes' `label` steps ask, where one asks a category
    or a score and one is configured; else None, and why none."""
    if not wants_labels(recipes):
        return None, None
    reason = labeller.problem()
    if reason:
        return None, reason
    return labeller.Labeller(), None


def make_drafts(
    source: dict, requests: Sequence[dict], projects, recipes
) -> Tuple[int, List[str]]:
    """Run each of `requests` (`{recipe, values}`) over `source`, insert the
    drafts into `projects`, mark the source, and return how many were made
    and the run's notes, each recipe's own before what was not measured.
    UnknownRecipe and RecipeError say what stopped it."""
    chosen = [
        (
            find_recipe(str(r.get('recipe')), source.get('owner'), recipes),
            r.get('values') or {},
        )
        for r in requests
    ]
    clips = (source.get('edl') or {}).get('clips') or []
    measured = measures.timeline_measures(clips)
    notes: List[str] = []
    topics, unread = (
        topics_of(source)
        if wants_titles([recipe for recipe, _ in chosen])
        else ([], None)
    )
    asked, unlabelled = labeller_for([recipe for recipe, _ in chosen])
    reading = sculpt.Source(
        clips=clips,
        captions=source.get('captions') or [],
        words=source.get('words') or [],
        levels=measured.levels,
        motion=measured.motion,
        silences=measured.silences,
        topics=topics,
        unread=unread,
        scenes=measured.scenes,
        unlabelled=unlabelled,
    )
    made_at = datetime.now(timezone.utc)
    documents = []
    used = numbers_used(source, projects)
    for recipe, values in chosen:
        try:
            run = sculpt.run(
                recipe['steps'],
                values,
                recipe.get('fields') or [],
                reading,
                labeller=asked,
            )
        except RecipeError as exc:
            raise RecipeError(f'{recipe["name"]}: {exc}') from exc
        notes.extend(f'{recipe["name"]}: {note}' for note in run.notes)
        # Numbered on from what each label has reached, as it stood before
        # this recipe ran: its own drafts keep their order.
        reached = dict(used)
        for draft in run.drafts:
            label = draft.title or recipe.get('label') or recipe['name']
            draft.number += reached.get(label, 0)
            used[label] = max(used.get(label, 0), draft.number)
            documents.append(
                (draft_document(source, recipe, values, draft, made_at), recipe)
            )
    if documents:
        result = projects.insert_many([document for document, _ in documents])
        made = list(zip(result.inserted_ids, documents, strict=True))
        mark_source(
            source,
            cues_for(
                [(draft_id, document, recipe) for draft_id, (document, recipe) in made]
            ),
            projects,
        )
    return len(documents), notes + list(measured.notes)
