"""What the watcher saw is kept, so a timeline outlives a restart.

The unit tier has no database: the record's stored form, the merge two
processes' writes make, and the watcher's use of a store are tested against
`MemoryStore`, which keeps documents in a dict and merges as `RecordStore`
does. What only MongoDB shows (the unique index, the BSON round trip, two
real processes) is the integration tier's, which this does not run.
"""

import ast
from datetime import datetime, timezone
from pathlib import Path

import pytest

from alfred import config
from alfred.core.models.workshop import StoredRead, WorkshopRecord
from alfred.core.utils import workshop, workshop_watch
from alfred.core.utils.workshop_record import JobRecord, parse_time, stages
from alfred.core.utils.workshop_store import COLLECTION, merged
from alfred.core.utils.workshop_watch import Watcher
from tests.unit.render_harness import offline_documents
from tests.unit.workshop_world import (
    ENDED_AT,
    JOB_ID,
    PICTURES,
    SAMPLES,
    MemoryStore,
    StubHub,
    at,
    ended,
    job,
)

ROOT = Path(__file__).resolve().parents[2]


def watched(source='reads'):
    record = JobRecord(JOB_ID)
    for clock, stage, progress in SAMPLES:
        record.see(job(stage, progress), parse_time(at(clock)), source)
    record.see(ended(), parse_time(ENDED_AT), source)
    return record


class TestTheStoredForm:
    def test_a_record_round_trips(self):
        record = watched()
        back = JobRecord.from_dict(record.to_dict())
        assert back.summary() == record.summary()
        assert stages(back) == stages(record)
        assert back.samples == record.samples

    def test_the_source_of_each_read_is_kept(self):
        mixed = watched('reads')
        mixed.samples[0] = type(mixed.samples[0])(
            mixed.samples[0].at, 'starting', 0.0, 'events'
        )
        back = JobRecord.from_dict(mixed.to_dict())
        assert [s.source for s in back.samples][:2] == ['events', 'reads']

    def test_times_come_back_with_a_zone_as_mongodb_hands_them_without(self):
        doc = watched().to_dict()
        doc['started_at'] = doc['started_at'].replace(tzinfo=None)
        doc['samples'][0]['at'] = doc['samples'][0]['at'].replace(tzinfo=None)
        back = JobRecord.from_dict(doc)
        assert back.started_at.tzinfo is not None
        assert back.samples[0].at == watched().samples[0].at

    @pytest.mark.parametrize('doc', [None, {}, {'job_id': 4}, 'x', []])
    def test_what_is_not_a_record_is_none(self, doc):
        assert JobRecord.from_dict(doc) is None

    def test_a_read_that_is_not_one_is_left_out(self):
        doc = watched().to_dict()
        doc['samples'] += [{'at': 'nonsense'}, 'x', {'stage': 'printing'}]
        assert len(JobRecord.from_dict(doc).samples) == len(watched().samples)


class TestTheModel:
    def test_its_fields_are_the_stored_form(self):
        fields = set(WorkshopRecord.model_fields)
        assert set(watched().to_dict()) <= fields
        assert {'said', 'updated_at'} <= fields
        assert set(StoredRead.model_fields) == {'at', 'stage', 'progress', 'source'}

    def test_a_stored_document_is_one_the_model_reads(self, monkeypatch):
        offline_documents(monkeypatch, WorkshopRecord)
        doc = merged(None, watched(), {'state': 'posted'})
        model = WorkshopRecord(**doc)
        assert model.job_id == JOB_ID and len(model.samples) == len(watched().samples)
        assert model.samples[0].source == 'reads' and model.said == {'state': 'posted'}

    def test_there_is_one_document_a_job(self):
        [index] = WorkshopRecord.Settings.indexes
        assert index.document['unique'] is True and index.document['key']['job_id'] == 1

    def test_the_collection_is_the_models(self):
        assert WorkshopRecord.Settings.name == COLLECTION

    def test_the_api_registers_it_at_startup(self):
        tree = ast.parse((ROOT / 'alfred' / 'main.py').read_text(encoding='utf-8'))
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        assert 'WorkshopRecord' in names


class TestTheMerge:
    def test_two_processes_reads_are_both_kept(self):
        one, two = JobRecord(JOB_ID), JobRecord(JOB_ID)
        one.see(job('starting'), parse_time(at('20:00:00')))
        one.see(job('heating'), parse_time(at('20:00:10')))
        two.see(job('heating'), parse_time(at('20:00:10')))
        two.see(job('printing', 0.1), parse_time(at('20:03:00')))
        doc = merged(one.to_dict(), two)
        assert [(s['stage']) for s in doc['samples']] == [
            'starting',
            'heating',
            'printing',
        ]

    def test_an_end_one_saw_and_the_other_did_not_is_kept(self):
        running = JobRecord(JOB_ID)
        running.see(job('printing', 0.9), parse_time(at('20:25:00')))
        doc = merged(watched().to_dict(), running)
        assert doc['outcome'] == 'done' and doc['finished_at'].isoformat() == ENDED_AT
        assert [s['stage'] for s in doc['samples']].count('done') == 1

    def test_what_was_said_once_stays_said(self):
        stored = {**watched().to_dict(), 'said': {'state': 'posted', 'attempts': 1}}
        doc = merged(stored, watched(), {'state': 'failed', 'attempts': 1})
        assert doc['said']['state'] == 'posted'

    def test_a_report_said_again_is_kept_over_the_one_it_follows(self):
        first = {'state': 'posted', 'attempts': 1, 'segments': 3}
        again = {'state': 'posted', 'attempts': 1, 'segments': 4, 'revisions': 1}
        stored = {**watched().to_dict(), 'said': first}
        assert merged(stored, watched(), again)['said'] == again
        # An older one does not displace it.
        stored = {**watched().to_dict(), 'said': again}
        assert merged(stored, watched(), first)['said'] == again
        # An attempt to say it again once more is kept, failed or not, so its tries
        # are counted wherever they are made, and it is given up on.
        failed = {'state': 'failed', 'attempts': 1, 'segments': 4, 'revisions': 2}
        assert merged(stored, watched(), failed)['said'] == failed
        tried = {**failed, 'attempts': 2}
        stored = {**watched().to_dict(), 'said': tried}
        assert merged(stored, watched(), failed)['said'] == tried

    def test_what_has_not_been_said_takes_what_is_said_now(self):
        doc = merged(
            watched().to_dict(), watched(), {'state': 'refused', 'status': 403}
        )
        assert doc['said']['state'] == 'refused'

    def test_the_time_of_the_save_is_written(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        assert merged(None, watched(), now=now)['updated_at'] == now

    def test_merging_what_is_already_there_adds_nothing(self):
        once = merged(None, watched())
        twice = merged(once, watched())
        assert len(twice['samples']) == len(once['samples'])


@pytest.fixture
def hub(monkeypatch):
    stub = StubHub()
    monkeypatch.setattr(config, 'WORKSHOP_URL', 'http://127.0.0.1:6283')
    monkeypatch.setattr(config, 'WORKSHOP_POLL', 0.01)
    monkeypatch.setattr(workshop, 'transport', lambda: stub)
    return stub


def the_job_as_it_runs(watcher):
    for clock, stage, progress in SAMPLES:
        watcher.take_jobs([job(stage, progress)], parse_time(at(clock)))
    watcher.take_pictures(PICTURES)
    watcher.persist()


class TestTheWatcherKeepsWhatItSaw:
    def test_a_restart_keeps_the_stages_alfred_saw(self):
        store = MemoryStore()
        first = Watcher(store=store)
        the_job_as_it_runs(first)
        first.take_jobs([ended()])
        first.persist()
        after = Watcher(store=store)
        assert after.records == {}
        after.restore()
        spans = stages(after.record(JOB_ID))
        assert [s['stage'] for s in spans] == [
            'starting',
            'heating',
            'printing',
            'finishing',
        ]
        assert after.record(JOB_ID).watched

    def test_without_a_store_a_restart_keeps_nothing_but_the_hub_s_own_words(self):
        first = Watcher()
        the_job_as_it_runs(first)
        after = Watcher()
        after.take_jobs([ended()])
        assert [s['stage'] for s in stages(after.record(JOB_ID))] == [None]

    def test_two_processes_agree(self):
        store = MemoryStore()
        one, two = Watcher(store=store), Watcher(store=store)
        one.take_jobs([job('starting')], parse_time(at('20:00:00')))
        one.persist()
        two.restore()
        two.take_jobs([job('heating')], parse_time(at('20:00:10')))
        two.persist()
        one.restore()
        assert [s.stage for s in one.record(JOB_ID).samples] == ['starting', 'heating']
        assert [s.stage for s in two.record(JOB_ID).samples] == ['starting', 'heating']

    def test_only_what_changed_is_written(self):
        store = MemoryStore()
        watcher = Watcher(store=store)
        the_job_as_it_runs(watcher)
        saved = store.saves
        watcher.persist()
        assert store.saves == saved

    def test_a_database_that_is_down_is_noted_and_the_watcher_goes_on(self):
        store = MemoryStore()
        store.down = True
        watcher = Watcher(store=store)
        the_job_as_it_runs(watcher)
        assert 'ConnectionError' in watcher.state()['store_error']
        watcher.restore()
        assert 'could not be read' in watcher.state()['store_error']
        assert watcher.record(JOB_ID) is not None
        store.down = False
        watcher.persist()
        assert watcher.state()['store_error'] is None and JOB_ID in store.documents

    def test_what_was_said_to_the_hub_is_not_said_twice_by_another_process(self, hub):
        store = MemoryStore()
        one, two = Watcher(store=store), Watcher(store=store)
        the_job_as_it_runs(one)
        one.take_jobs([ended()])
        one.say_finished()
        one.persist()
        two.restore()
        two.take_pictures(PICTURES)
        two.say_finished()
        assert len(hub.posted) == 1 and two.reports[JOB_ID]['state'] == 'posted'

    def test_a_job_that_ended_while_alfred_was_down_is_reported_once_it_is_back(
        self, hub
    ):
        store = MemoryStore()
        first = Watcher(store=store)
        the_job_as_it_runs(first)
        after = Watcher(store=store)
        after.restore()
        after.take_jobs([ended()])
        after.take_pictures(PICTURES)
        after.say_finished()
        assert [s['stage'] for s in hub.posted[0]['body']['stages']] == [
            'starting',
            'heating',
            'printing',
            'finishing',
        ]

    def test_the_state_says_whether_records_are_kept(self):
        assert Watcher().state()['stored'] is False
        assert Watcher(store=MemoryStore()).state()['stored'] is True

    def test_the_started_watcher_keeps_them_in_the_database(self, monkeypatch):
        monkeypatch.setattr(config, 'WORKSHOP_URL', 'http://127.0.0.1:1')
        monkeypatch.setattr(workshop_watch, '_watcher', Watcher())
        monkeypatch.setattr(workshop_watch, '_thread', None)

        class Thread:
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                pass

            def is_alive(self):
                return False

        monkeypatch.setattr(workshop_watch.threading, 'Thread', Thread)
        assert workshop_watch.start() is True
        assert type(workshop_watch.current().store).__name__ == 'RecordStore'
