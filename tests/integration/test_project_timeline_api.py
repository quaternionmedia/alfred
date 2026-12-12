"""A saved timeline round-trips as the editor sent it (contract M4).

`PUT /project/{id}/timeline` stored each clip through otto's model, so a clip
saved without fades came back from `GET /project/{id}` with `fadeIn: 1` and
`fadeOut: 1` -- fades nobody chose, which rendered. A saved `project.edl` now
means exactly what was sent: absent stays absent, an explicit 0 stays 0, a
`start` stays where it was put. Every route that writes a project stores its
EDL that way, and every route that answers with one serves it as stored.
"""

import pytest
from bson import ObjectId

pytestmark = pytest.mark.needs_db

PLAIN = {'type': 'template', 'name': 'makeColor', 'duration': 2.0, 'start': 0.0}
FADED = {
    'type': 'template',
    'name': 'makeColor',
    'duration': 3.0,
    'start': 2.0,
    'fadeIn': 0,
    'fadeOut': 0.5,
    'data': {'color': '#f2aa4c'},
}
TIMELINE = {'clips': [PLAIN, FADED], 'duration': 5.0}


def save_timeline(api, account, project_id, edl):
    res = api.put(f'/project/{project_id}/timeline', json=edl, headers=account.headers)
    assert res.status_code == 200, res.text
    return res.json()


def get(api, account, project_id):
    res = api.get(f'/project/{project_id}', headers=account.headers)
    assert res.status_code == 200, res.text
    return res.json()


def stored(projects, project_id):
    return projects.find_one({'_id': ObjectId(project_id)})


@pytest.fixture
def alice(make_account):
    return make_account('alice')


@pytest.fixture
def project(alice, make_project):
    return make_project(alice)


class TestASaveFromAnOlderCopy:
    """Two savers hold the same project; the second to save is refused."""

    OTHER = {'clips': [PLAIN], 'duration': 2.0}

    def put(self, api, account, project_id, edl, **params):
        return api.put(
            f'/project/{project_id}/timeline',
            json=edl,
            params=params,
            headers=account.headers,
        )

    def test_is_refused_and_the_first_save_stands(self, api, alice, project):
        held = get(api, alice, project['_id'])['revision']
        first = self.put(api, alice, project['_id'], TIMELINE, revision=held)
        assert first.status_code == 200, first.text
        assert first.json()['revision'] == held + 1

        second = self.put(api, alice, project['_id'], self.OTHER, revision=held)
        assert second.status_code == 409, second.text
        assert second.json()['code'] == 'project_changed'
        assert get(api, alice, project['_id'])['edl'] == TIMELINE

    def test_overwrites_when_it_names_no_revision(self, api, alice, project):
        held = get(api, alice, project['_id'])['revision']
        self.put(api, alice, project['_id'], TIMELINE, revision=held)
        over = self.put(api, alice, project['_id'], self.OTHER)
        assert over.status_code == 200, over.text
        assert get(api, alice, project['_id'])['edl'] == self.OTHER

    def test_a_project_stored_without_a_revision_is_at_zero(
        self, api, alice, project, projects
    ):
        projects.update_one(
            {'_id': ObjectId(project['_id'])}, {'$unset': {'revision': ''}}
        )
        assert (
            self.put(api, alice, project['_id'], TIMELINE, revision=1).status_code
            == 409
        )
        assert (
            self.put(api, alice, project['_id'], TIMELINE, revision=0).status_code
            == 200
        )

    def test_the_captions_save_is_refused_the_same_way(self, api, alice, project):
        held = get(api, alice, project['_id'])['revision']
        self.put(api, alice, project['_id'], TIMELINE, revision=held)
        res = api.put(
            f'/project/{project["_id"]}/captions',
            json={'captions': [{'start': 0, 'end': 1, 'text': 'One'}]},
            params={'revision': held},
            headers=alice.headers,
        )
        assert res.status_code == 409, res.text
        assert res.json()['code'] == 'project_changed'

    def test_a_whole_project_update_cannot_set_the_revision(self, api, alice, project):
        res = api.put(
            f'/project/{project["_id"]}',
            json={'name': 'renamed', 'logic': {}, 'revision': 40},
            headers=alice.headers,
        )
        assert res.status_code == 200, res.text
        assert get(api, alice, project['_id'])['revision'] == project['revision']


class TestRenaming:
    def rename(self, api, account, project_id, name):
        return api.put(
            f'/project/{project_id}/name', json={'name': name}, headers=account.headers
        )

    def test_the_name_changes_and_nothing_else_does(self, api, alice, project):
        save_timeline(api, alice, project['_id'], TIMELINE)
        before = get(api, alice, project['_id'])
        res = self.rename(api, alice, project['_id'], '  The second cut  ')
        assert res.status_code == 200, res.text
        after = get(api, alice, project['_id'])
        assert after == {**before, 'name': 'The second cut'}

    @pytest.mark.parametrize('name', ['', '   ', 'x' * 201])
    def test_a_name_that_is_empty_or_too_long_is_refused(
        self, api, alice, project, name
    ):
        assert self.rename(api, alice, project['_id'], name).status_code == 422
        assert get(api, alice, project['_id'])['name'] == project['name']

    def test_another_account_s_project_is_not_found(
        self, api, alice, project, make_account
    ):
        bob = make_account('bob')
        assert self.rename(api, bob, project['_id'], 'mine now').status_code == 404
        assert get(api, alice, project['_id'])['name'] == project['name']


class TestTheRoundTrip:
    def test_what_was_sent_is_what_comes_back(self, api, alice, project):
        save_timeline(api, alice, project['_id'], TIMELINE)
        assert get(api, alice, project['_id'])['edl'] == TIMELINE

    def test_an_absent_fade_stays_absent(self, api, alice, project, projects):
        save_timeline(api, alice, project['_id'], TIMELINE)

        for clip in (
            stored(projects, project['_id'])['edl']['clips'][0],
            get(api, alice, project['_id'])['edl']['clips'][0],
        ):
            assert 'fadeIn' not in clip and 'fadeOut' not in clip, clip

    def test_an_explicit_zero_stays_zero(self, api, alice, project, projects):
        save_timeline(api, alice, project['_id'], TIMELINE)

        for clip in (
            stored(projects, project['_id'])['edl']['clips'][1],
            get(api, alice, project['_id'])['edl']['clips'][1],
        ):
            assert clip['fadeIn'] == 0
            assert clip['fadeOut'] == 0.5

    def test_each_start_stays_where_it_was_put(self, api, alice, project):
        save_timeline(api, alice, project['_id'], TIMELINE)
        starts = [c['start'] for c in get(api, alice, project['_id'])['edl']['clips']]
        assert starts == [0.0, 2.0]

    def test_nothing_else_is_written_in(self, api, alice, project, projects):
        """No nulls, no `relative`, no template `method`: only what was sent."""
        save_timeline(api, alice, project['_id'], TIMELINE)
        assert stored(projects, project['_id'])['edl'] == TIMELINE

    def test_the_editor_s_view_index_is_not_stored(self, api, alice, project, projects):
        sent = {'clips': [dict(PLAIN, i=0), dict(FADED, i=1)], 'duration': 5.0}
        save_timeline(api, alice, project['_id'], sent)
        assert stored(projects, project['_id'])['edl'] == TIMELINE

    def test_the_answer_to_a_save_is_the_project_as_stored(self, api, alice, project):
        """Without a `duration` sent, the answer must not invent `null` for it."""
        sent = {'clips': [PLAIN]}
        answer = save_timeline(api, alice, project['_id'], sent)
        assert answer['edl'] == sent
        assert answer == get(api, alice, project['_id'])

    def test_each_clip_is_still_validated(self, api, alice, project):
        bad = {'clips': [{'type': 'template', 'duration': 'a while'}]}
        res = api.put(
            f'/project/{project["_id"]}/timeline', json=bad, headers=alice.headers
        )
        assert res.status_code == 422


class TestEveryWayInStoresItAsSent:
    def test_creating_a_project_with_a_timeline(self, alice, make_project, projects):
        project = make_project(alice, edl=TIMELINE)
        assert project['edl'] == TIMELINE
        assert stored(projects, project['_id'])['edl'] == TIMELINE

    def test_replacing_a_project(self, api, alice, project, projects):
        res = api.put(
            f'/project/{project["_id"]}',
            json={'name': 'replaced', 'logic': {}, 'edl': TIMELINE},
            headers=alice.headers,
        )
        assert res.status_code == 200, res.text
        assert res.json()['edl'] == TIMELINE
        assert stored(projects, project['_id'])['edl'] == TIMELINE


class TestATimelineSavedBefore:
    """Clips stored with otto's defaults written in are left as they are."""

    def test_keeps_its_written_in_fades(self, api, alice, projects):
        legacy = dict(PLAIN, fadeIn=1, fadeOut=1, relative=True, inpoint=None)
        inserted = projects.insert_one(
            {
                'name': 'old',
                'logic': {},
                'owner': alice.email,
                'edl': {'clips': [legacy]},
            }
        ).inserted_id

        clip = get(api, alice, str(inserted))['edl']['clips'][0]

        assert clip['fadeIn'] == 1 and clip['fadeOut'] == 1
        assert clip['inpoint'] is None


@pytest.fixture
def interleaved(monkeypatch, projects):
    """Another write landing between a route's read and its own write.

    Each project route loads the project first (`_owned`) and writes after.
    This lets a test put a concurrent write exactly in that gap.
    """
    from alfred.main import projects as project_api

    def between(write):
        real = project_api._owned

        async def owned_then_somebody_writes(item_id, user):
            loaded = await real(item_id, user)
            projects.update_one({'_id': ObjectId(item_id)}, {'$set': write})
            return loaded

        monkeypatch.setattr(project_api, '_owned', owned_then_somebody_writes)

    return between


class TestEachSaveWritesOnlyItsOwnFields:
    """Both routes loaded the project and saved the whole document back."""

    def test_a_settings_save_keeps_a_timeline_saved_meanwhile(
        self, api, alice, project, projects, interleaved
    ):
        interleaved({'edl': TIMELINE})

        res = api.put(
            f'/project/{project["_id"]}/settings',
            json={'destination': 'local'},
            headers=alice.headers,
        )

        assert res.status_code == 200, res.text
        after = stored(projects, project['_id'])
        assert after['edl'] == TIMELINE
        assert after['destination'] == 'local'

    def test_a_timeline_save_keeps_settings_saved_meanwhile(
        self, api, alice, project, projects, interleaved
    ):
        interleaved({'destination': 'local'})

        save_timeline(api, alice, project['_id'], TIMELINE)

        after = stored(projects, project['_id'])
        assert after['destination'] == 'local'
        assert after['edl'] == TIMELINE


class TestADroppedDraftMadeAgain:
    """`POST /project/{id}/drafts/{draft}` against the real collection."""

    def dropped(self, api, alice, project, projects):
        save_timeline(api, alice, project['_id'], TIMELINE)
        source = stored(projects, project['_id'])
        draft = projects.insert_one(
            {
                'name': 'a draft',
                'owner': source['owner'],
                'logic': {},
                'edl': {'clips': [], 'duration': 1.5},
                'source': {
                    'project': project['_id'],
                    'recipe': 'highlights',
                    'spans': [[1.0, 3.0]],
                },
            }
        ).inserted_id
        res = api.request(
            'DELETE',
            f'/project/{project["_id"]}/drafts',
            json={'drafts': [str(draft)]},
            headers=alice.headers,
        )
        assert res.status_code == 200, res.text
        assert projects.find_one({'_id': draft}) is None
        return draft

    def again(self, api, account, project_id, draft):
        return api.post(
            f'/project/{project_id}/drafts/{draft}', headers=account.headers
        )

    def test_it_is_stored_under_its_id_and_no_longer_kept_as_dropped(
        self, api, alice, project, projects
    ):
        draft = self.dropped(api, alice, project, projects)
        res = self.again(api, alice, project['_id'], draft)
        assert res.status_code == 201, res.text
        made = projects.find_one({'_id': draft})
        assert made['name'] == 'a draft'
        assert made['edl']['duration'] == 2.0
        assert made['source']['spans'] == [[1.0, 3.0]]
        source = stored(projects, project['_id'])
        assert source['drafts_dropped'] == []
        assert [c['ref'] for c in source['cues']] == [str(draft)]
        listed = api.get(f'/project/{project["_id"]}/drafts', headers=alice.headers)
        assert [d['id'] for d in listed.json()['drafts']] == [str(draft)]
        assert listed.json()['dropped'] == []

    def test_a_second_asking_is_refused_and_makes_nothing(
        self, api, alice, project, projects
    ):
        draft = self.dropped(api, alice, project, projects)
        assert self.again(api, alice, project['_id'], draft).status_code == 201
        assert self.again(api, alice, project['_id'], draft).status_code == 422
        assert projects.count_documents({'source.project': project['_id']}) == 1

    def test_another_account_s_dropped_draft_is_not_found(
        self, api, alice, project, projects, make_account
    ):
        draft = self.dropped(api, alice, project, projects)
        bob = make_account('bob')
        assert self.again(api, bob, project['_id'], draft).status_code == 404
        assert projects.find_one({'_id': draft}) is None
