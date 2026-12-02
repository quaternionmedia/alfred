"""The record of a job: stages, the timeline of what is shown, the report.

Pure times and metadata, so these run on dicts in the shape the hub gives
(`workshop_world`). The job is 20:00 to 20:30; the pictures stand before it,
in it, after it, at no time, at another site's camera and from an upload.
"""

import ast
import json
from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path

import pytest
from otto.models import Edl

from alfred.core.utils import workshop_record as record_module
from alfred.core.utils.workshop import BODY_MOST
from alfred.core.utils.workshop_record import (
    CLIP_LEAST,
    JobRecord,
    clip_from_file,
    cut,
    fit,
    parse_time,
    pictures_from,
    recordings_from,
    report,
    stages,
    timeline,
)
from tests.unit.workshop_world import (
    ENDED_AT,
    HUB_STAGES,
    JOB_ID,
    PICTURES,
    RECORDINGS,
    SAMPLES,
    SITE,
    at,
    ended,
    job,
    picture,
    recording,
)


def watched():
    """A job read at each of `SAMPLES` while it ran, then seen to end."""
    record = JobRecord(JOB_ID)
    for clock, stage, progress in SAMPLES:
        record.see(job(stage, progress), parse_time(at(clock)))
    record.see(ended(), parse_time(ENDED_AT))
    return record


def unwatched():
    """A job alfred heard begin and end, and read in between not at all."""
    record = JobRecord(JOB_ID)
    record.see(job(), parse_time(at('20:00:00')))
    record.see(ended(), parse_time(ENDED_AT))
    return record


def names(entries, position):
    return [e['name'] for e in entries if e['position'] == position]


class TestTheStages:
    def test_each_runs_from_the_first_read_showing_it_to_the_first_showing_another(
        self,
    ):
        spans = stages(watched())
        assert [
            (s['stage'], s['from'][11:19], s['until'][11:19], s['seconds'])
            for s in spans
        ] == [
            ('starting', '20:00:00', '20:00:10', 10.0),
            ('heating', '20:00:10', '20:03:00', 170.0),
            ('printing', '20:03:00', '20:29:00', 1560.0),
            ('finishing', '20:29:00', '20:30:00', 60.0),
        ]

    def test_the_time_after_a_stage_was_last_seen_is_said_not_smoothed(self):
        printing = stages(watched())[2]
        assert printing['reads'] == 3
        assert printing['unwatched_seconds'] == 540.0  # last read 20:20, next 20:29

    def test_the_end_is_not_a_stage(self):
        assert 'done' not in [s['stage'] for s in stages(watched())]

    def test_a_job_that_was_not_watched_says_so_instead_of_inventing_stages(self):
        record = JobRecord(JOB_ID)
        record.see(ended(), parse_time(ENDED_AT))
        record.started_at = parse_time(at('20:00:00'))
        [span] = stages(record)
        assert (span['stage'], span['seconds'], span['reads']) == (None, 1800.0, 0)
        assert not record.watched

    def test_a_job_seen_only_at_its_begin_and_end_leaves_its_one_stage_in_question(
        self,
    ):
        record = unwatched()
        [span] = stages(record)
        assert (span['stage'], span['reads']) == ('starting', 1)
        assert span['unwatched_seconds'] == 1800.0
        assert not record.watched

    def test_a_job_alfred_came_to_late_has_time_nobody_read(self):
        record = JobRecord(JOB_ID)
        record.see(job('printing', 0.4), parse_time(at('20:15:00')))
        record.see(ended(), parse_time(ENDED_AT))
        assert [(s['stage'], s['seconds']) for s in stages(record)] == [
            (None, 900.0),
            ('printing', 900.0),
        ]

    def test_a_stage_that_comes_back_is_a_second_span(self):
        record = JobRecord(JOB_ID)
        for clock, stage in [
            ('20:00:00', 'printing'),
            ('20:05:00', 'paused'),
            ('20:08:00', 'printing'),
        ]:
            record.see(job(stage), parse_time(at(clock)))
        record.see(ended(), parse_time(ENDED_AT))
        assert [s['stage'] for s in stages(record)] == [
            'printing',
            'paused',
            'printing',
        ]

    def test_a_running_job_s_last_stage_has_no_end_yet(self):
        record = JobRecord(JOB_ID)
        record.see(job('printing', 0.1), parse_time(at('20:03:00')))
        record.see(job('printing', 0.2), parse_time(at('20:04:00')))
        last = stages(record)[-1]
        assert (last['until'], last['seconds'], last['unwatched_seconds']) == (
            None,
            None,
            None,
        )

    def test_a_read_that_shows_nothing_new_is_not_kept(self):
        record = JobRecord(JOB_ID)
        for minute in range(5):
            record.see(job('printing', 0.1), parse_time(at(f'20:0{minute}:00')))
        assert len(record.samples) == 1

    def test_the_reads_kept_of_one_job_are_bounded(self, monkeypatch):
        monkeypatch.setattr(record_module, 'SAMPLES_MOST', 50)
        record = JobRecord(JOB_ID)
        for tick in range(200):
            record.see(
                job('printing', tick / 1000),
                parse_time(at('20:00:00')) + _seconds(tick),
            )
        assert len(record.samples) <= 50
        assert (
            record.samples[0].progress == 0.0 and record.samples[-1].progress == 0.199
        )


def _seconds(count):
    from datetime import timedelta

    return timedelta(seconds=count)


class TestWhatEachStageRestsOn:
    """The hub says a stage change on its stream; where it does not, alfred's
    reads of the job say it. Each stage says which it rests on."""

    def by_events(self):
        record = JobRecord(JOB_ID)
        for clock, stage, progress in SAMPLES:
            record.see(job(stage, progress), parse_time(at(clock)), 'events')
        record.see(ended(), parse_time(ENDED_AT), 'events')
        return record

    def test_reads_alone_are_said_to_be_reads(self):
        assert {s['basis'] for s in stages(watched())} == {'reads'}

    def test_a_stage_the_hub_said_is_said_to_be_events(self):
        assert [s['basis'] for s in stages(self.by_events())] == ['events'] * 4

    def test_each_stage_says_its_own(self):
        record = JobRecord(JOB_ID)
        record.see(job('starting'), parse_time(at('20:00:00')), 'events')
        record.see(job('heating'), parse_time(at('20:00:10')), 'reads')
        record.see(job('printing', 0.1), parse_time(at('20:03:00')), 'events')
        record.see(ended(), parse_time(ENDED_AT), 'reads')
        assert [(s['stage'], s['basis']) for s in stages(record)] == [
            ('starting', 'events'),
            ('heating', 'reads'),
            ('printing', 'events'),
        ]

    def test_the_hub_s_word_replaces_a_read_of_the_same_thing_at_the_earlier_time(self):
        record = JobRecord(JOB_ID)
        record.see(job('printing', 0.1), parse_time(at('20:03:05')), 'reads')
        record.see(job('printing', 0.1), parse_time(at('20:03:00')), 'events')
        [only] = record.samples
        assert (only.source, only.at.isoformat()[11:19]) == ('events', '20:03:00')

    def test_a_read_after_an_event_does_not_displace_it(self):
        record = JobRecord(JOB_ID)
        record.see(job('printing', 0.1), parse_time(at('20:03:00')), 'events')
        record.see(job('printing', 0.1), parse_time(at('20:03:05')), 'reads')
        assert [(s.source, s.at.isoformat()[11:19]) for s in record.samples] == [
            ('events', '20:03:00')
        ]

    def test_an_event_that_names_no_stage_keeps_the_last_known(self):
        record = JobRecord(JOB_ID)
        record.see(job('printing', 0.1), parse_time(at('20:03:00')), 'events')
        silent = job('printing', 0.4)
        silent['detail'] = {}
        record.see(silent, parse_time(at('20:10:00')), 'events')
        assert [(s.stage, s.progress) for s in record.samples] == [
            ('printing', 0.1),
            ('printing', 0.4),
        ]

    def test_one_that_names_none_before_any_is_known_says_nothing(self):
        record = JobRecord(JOB_ID)
        silent = job('printing', 0.4)
        silent['detail'] = {}
        record.see(silent, parse_time(at('20:10:00')), 'events')
        assert record.samples == []

    def test_the_summary_counts_each_kind_of_read(self):
        record = JobRecord(JOB_ID)
        record.see(job('starting'), parse_time(at('20:00:00')), 'events')
        record.see(job('printing', 0.9), parse_time(at('20:25:00')), 'reads')
        summary = record.summary()
        assert (summary['events'], summary['reads']) == (1, 1)

    def test_the_timeline_and_the_report_carry_it(self):
        made = report(self.by_events(), pictures_from(PICTURES))
        assert {s['basis'] for s in made['stages']} == {'events'}


class TestTheHubsOwnStages:
    """A hub that lists a job's stages (`detail.stages`, each from when it
    began): the stages are its own, and alfred's reads give progress alone."""

    def listed(self, upto=None):
        return [(c, s) for c, s in HUB_STAGES if upto is None or c <= upto]

    def read_as_it_ran(self):
        """Read at `SAMPLES`'s clocks, each read carrying the list so far, and
        each saying the stage the hub said last, as `detail.stage` does."""
        record = JobRecord(JOB_ID)
        for clock, _stage, progress in SAMPLES:
            so_far = self.listed(clock)
            record.see(
                job(so_far[-1][1], progress, stages=so_far), parse_time(at(clock))
            )
        record.see(
            {
                **ended(),
                'detail': {
                    **ended()['detail'],
                    'stages': [{'stage': s, 'from': at(c)} for c, s in HUB_STAGES]
                    + [{'stage': 'done', 'from': ENDED_AT}],
                },
            },
            parse_time(ENDED_AT),
        )
        return record

    def test_the_stages_are_the_hub_s_from_when_each_began(self):
        made = stages(self.read_as_it_ran())
        assert [(s['stage'], s['from'], s['basis']) for s in made] == [
            (stage, at(clock), 'hub') for clock, stage in HUB_STAGES
        ]
        # Each ends where the next begins, and the last at the job's end; none
        # is in question.
        assert made[-1]['until'] == ENDED_AT and made[-1]['seconds'] == 50.0
        assert {s['unwatched_seconds'] for s in made} == {0.0}

    def test_progress_still_rests_on_the_reads(self):
        lined = timeline(self.read_as_it_ran(), pictures_from(PICTURES))
        at_12 = next(e for e in lined['entries'] if e['at'] == at('20:12:00'))
        assert (at_12['stage'], at_12['progress']) == ('printing', 0.35)
        assert at_12['progress_as_of'] == at('20:10:00')
        at_2 = next(e for e in lined['entries'] if e['at'] == at('20:02:00'))
        assert (
            at_2['stage'] == 'heating'
        )  # the hub's, not the read's 'heating' at 20:00:10

    def test_a_read_with_an_older_stage_word_does_not_split_a_stage(self):
        record = self.read_as_it_ran()
        record.see(
            job('homing', 0.0, stages=self.listed('20:00:40')),
            parse_time(at('20:00:41')),
        )
        assert [s['stage'] for s in stages(record)] == [s for _, s in HUB_STAGES]

    def test_a_job_read_only_at_its_begin_and_end_knows_its_stages_from_the_hub(self):
        record = JobRecord(JOB_ID)
        record.see(job(stages=self.listed('20:00:00')), parse_time(at('20:00:00')))
        record.see(
            {
                **ended(),
                'detail': {
                    **ended()['detail'],
                    'stages': [{'stage': s, 'from': at(c)} for c, s in HUB_STAGES],
                },
            },
            parse_time(ENDED_AT),
        )
        assert (record.watched, record.stages_known) == (False, True)
        made = report(record, [])
        assert [s['stage'] for s in made['stages']] == [s for _, s in HUB_STAGES]
        assert not any('not reading' in n for n in made['notes'])
        assert record.summary()['hub_stages'] == len(HUB_STAGES)

    def test_the_hub_s_stages_are_kept_whole_when_reads_are_thinned(self, monkeypatch):
        monkeypatch.setattr(record_module, 'SAMPLES_MOST', 12)
        record = self.read_as_it_ran()
        record.see(
            job('printing', 0.5, stages=self.listed()), parse_time(at('20:15:00'))
        )
        for second in range(40):
            record.see(
                job('printing', 0.5 + second / 1000),
                parse_time(at(f'20:16:{second:02d}')),
            )
        assert len([s for s in record.samples if s.source == 'hub']) == len(HUB_STAGES)
        assert len(record.samples) <= 12 + len(HUB_STAGES)
        assert [s['stage'] for s in stages(record)] == [s for _, s in HUB_STAGES]

    def test_a_round_trip_through_the_store_takes_nothing_again(self):
        # BSON keeps a time to the millisecond; the hub and alfred's clock give
        # microseconds.
        def kept(doc):
            def ms(value):
                if isinstance(value, datetime):
                    return value.replace(microsecond=value.microsecond // 1000 * 1000)
                if isinstance(value, dict):
                    return {k: ms(v) for k, v in value.items()}
                if isinstance(value, list):
                    return [ms(v) for v in value]
                return value

            return ms(doc)

        fine = [
            {'stage': s, 'from': at(c).replace('+00:00', '.123456+00:00')}
            for c, s in HUB_STAGES[:3]
        ]
        record = JobRecord(JOB_ID)
        running = job('homing', 0.1)
        running['detail']['stages'] = fine
        record.see(
            running, parse_time(at('20:01:00').replace('+00:00', '.654321+00:00'))
        )
        before = list(record.samples)
        record.merge(JobRecord.from_dict(kept(record.to_dict())))
        record.see(
            running, parse_time(at('20:01:02').replace('+00:00', '.987654+00:00'))
        )
        assert record.samples == before
        assert record.summary()['hub_stages'] == 3

    def test_they_are_stored_as_the_hub_s(self):
        record = self.read_as_it_ran()
        back = JobRecord.from_dict(record.to_dict())
        assert stages(back) == stages(record)
        assert back.samples == record.samples


class TestTheTimeBasis:
    """A picture's time in the hub is its file's: a reader is told how much of
    the line-up rests on which."""

    def test_the_report_counts_what_each_picture_in_the_job_rests_on(self):
        made = report(watched(), pictures_from(PICTURES))
        assert made['time_basis'] == {
            'captured': 5,
            'recorded': 0,
            'filed': 1,
            'file_modified': 0,
        }

    def test_pictures_outside_the_job_are_not_counted(self):
        made = report(
            watched(), pictures_from([picture('19:55:00'), picture('20:40:00')])
        )
        assert made['time_basis'] == {
            'captured': 0,
            'recorded': 0,
            'filed': 0,
            'file_modified': 0,
        }

    def test_a_clip_adds_to_the_files_time(self):
        clip = clip_from_file('videos/a.mp4', parse_time(at('20:10:00')), None)
        made = report(watched(), pictures_from(PICTURES) + [clip])
        assert made['time_basis']['file_modified'] == 1

    def test_it_says_in_words_how_many_rest_on_a_file_s_time(self):
        notes = report(watched(), pictures_from(PICTURES))['notes']
        assert any("1 of the 6 in the job rest on a file's time" in n for n in notes)

    def test_nothing_is_said_when_every_one_is_a_capture(self):
        only = [p for p in PICTURES if p['kept'] == 'capture']
        notes = report(watched(), pictures_from(only))['notes']
        assert not any("rest on a file's time" in n for n in notes)

    def test_the_timeline_says_it_too(self):
        assert timeline(watched(), pictures_from(PICTURES))['time_basis']['filed'] == 1


class TestTheTimeline:
    def lined(self):
        return timeline(watched(), pictures_from(PICTURES))

    def test_before_during_after_and_no_time_are_told_apart(self):
        entries = self.lined()['entries']
        assert names(entries, 'before') == ['20261116T195500.000-garage--camera_1.png']
        assert names(entries, 'after') == ['20261116T204000.000-garage--camera_1.png']
        assert names(entries, 'unknown') == ['no-time.png']
        assert len(names(entries, 'during')) == 6

    def test_in_time_order_with_what_has_no_time_last(self):
        entries = self.lined()['entries']
        timed = [e['at'] for e in entries if e['at']]
        assert timed == sorted(timed)
        assert entries[-1]['name'] == 'no-time.png' and entries[-1]['at'] is None
        assert entries[0]['position'] == 'before'

    def test_a_picture_with_no_time_is_placed_nowhere_and_given_none(self):
        [entry] = [e for e in self.lined()['entries'] if e['name'] == 'no-time.png']
        assert entry['at'] is None and entry['offset_seconds'] is None
        assert entry['stage'] is None and entry['progress'] is None
        assert entry['time_basis'] is None

    def test_a_picture_outside_the_job_has_no_stage(self):
        for entry in self.lined()['entries']:
            if entry['position'] in ('before', 'after'):
                assert (entry['stage'], entry['progress']) == (None, None)

    def test_each_picture_in_the_job_stands_at_the_stage_and_progress_last_read(self):
        got = {
            e['at'][11:19]: (e['stage'], e['progress'], e['progress_as_of'][11:19])
            for e in self.lined()['entries']
            if e['position'] == 'during'
        }
        assert got == {
            '20:02:00': ('heating', 0.0, '20:00:10'),
            '20:05:00': ('printing', 0.05, '20:03:00'),
            '20:12:00': ('printing', 0.35, '20:10:00'),
            '20:15:00': ('printing', 0.35, '20:10:00'),
            '20:21:00': ('printing', 0.7, '20:20:00'),
            '20:29:30': ('finishing', 0.99, '20:29:00'),
        }

    def test_the_offset_is_from_the_job_s_start_and_negative_before_it(self):
        offsets = {
            e['name']: e['offset_seconds'] for e in self.lined()['entries'] if e['at']
        }
        assert offsets['20261116T195500.000-garage--camera_1.png'] == -300.0
        assert offsets['20261116T200200.000-garage--camera_1.png'] == 120.0

    def test_another_site_s_camera_is_left_out_and_counted(self):
        lined = self.lined()
        assert lined['counts']['excluded_other_site'] == 1
        assert not [
            e for e in lined['entries'] if e['camera'] and e['camera']['site'] == 'shed'
        ]

    def test_an_upload_no_camera_took_is_kept_and_says_its_time_is_when_it_was_filed(
        self,
    ):
        [entry] = [
            e for e in self.lined()['entries'] if e['name'] == 'bench-upload.jpg'
        ]
        assert (entry['camera'], entry['time_basis']) == (None, 'filed')

    def test_a_kept_camera_frame_is_a_captured_time(self):
        assert {
            e['time_basis'] for e in self.lined()['entries'] if e['camera'] and e['at']
        } == {'captured'}

    def test_a_job_with_no_site_takes_every_camera(self):
        record = watched()
        record.site = None
        assert (
            timeline(record, pictures_from(PICTURES))['counts']['excluded_other_site']
            == 0
        )

    def test_a_time_with_no_zone_is_no_time(self):
        naive = picture('20:05:00')
        naive['taken_at'] = '2026-11-16T20:05:00'
        [entry] = timeline(watched(), pictures_from([naive]))['entries']
        assert (entry['position'], entry['at']) == ('unknown', None)

    @pytest.mark.parametrize(
        'bad', [None, '', 'yesterday', 7, [], '2026-13-40T00:00:00+00:00']
    )
    def test_a_time_that_is_not_one_is_no_time(self, bad):
        odd = picture('20:05:00')
        odd['taken_at'] = bad
        [entry] = timeline(watched(), pictures_from([odd]))['entries']
        assert entry['position'] == 'unknown'

    def test_a_listing_entry_that_is_not_a_picture_is_passed_over(self):
        assert pictures_from(['x', 3, None, {}, {'taken_at': at('20:05:00')}]) == []

    def test_a_clip_of_alfred_s_own_carries_the_time_its_file_does(self):
        clip = clip_from_file('videos/lapse.mp4', parse_time(at('20:10:00')), 12.5)
        [entry] = timeline(watched(), [clip])['entries']
        assert (
            entry['kind'],
            entry['source'],
            entry['time_basis'],
            entry['duration'],
        ) == (
            'clip',
            'alfred.library',
            'file_modified',
            12.5,
        )
        assert (entry['position'], entry['stage']) == ('during', 'printing')

    def test_a_job_that_is_still_running_has_no_after(self):
        record = JobRecord(JOB_ID)
        record.see(job('printing', 0.1), parse_time(at('20:03:00')))
        late = picture('23:59:00')
        [entry] = timeline(record, pictures_from([late]))['entries']
        assert entry['position'] == 'during' and entry['stage'] == 'printing'

    def test_nothing_is_placed_against_a_job_with_no_start(self):
        record = JobRecord(JOB_ID)
        [entry] = timeline(record, pictures_from([picture('20:05:00')]))['entries']
        assert entry['position'] == 'unknown'
        assert any('no start time' in note for note in timeline(record, [])['notes'])

    def test_the_notes_say_what_the_record_does_not_know(self):
        notes = timeline(unwatched(), pictures_from(PICTURES))['notes']
        assert any('not reading this job' in n for n in notes)
        assert any('had no time' in n for n in notes)
        assert any('before the job' in n for n in notes)

    def test_the_same_inputs_make_the_same_timeline(self):
        assert self.lined() == self.lined()


class TestTheReport:
    def made(self, **kwargs):
        return report(watched(), pictures_from(PICTURES), **kwargs)

    def test_stages_with_their_durations_and_pictures(self):
        got = [(s['stage'], s['seconds'], s['pictures']) for s in self.made()['stages']]
        assert got == [
            ('starting', 10.0, 0),
            ('heating', 170.0, 1),
            ('printing', 1560.0, 4),
            ('finishing', 60.0, 1),
        ]

    def test_counts_of_pictures_in_the_job_and_outside_it(self):
        assert self.made()['pictures'] == {
            'before': 1,
            'during': 6,
            'after': 1,
            'unknown': 1,
            'excluded_other_site': 1,
        }

    def test_a_picture_is_counted_at_the_stage_it_stands_at_not_the_stage_s_name(self):
        record = JobRecord(JOB_ID)
        for clock, stage in [
            ('20:00:00', 'printing'),
            ('20:10:00', 'paused'),
            ('20:20:00', 'printing'),
        ]:
            record.see(job(stage), parse_time(at(clock)))
        record.see(ended(), parse_time(ENDED_AT))
        made = report(
            record,
            pictures_from(
                [picture('20:01:00'), picture('20:21:00'), picture('20:22:00')]
            ),
        )
        assert [(s['stage'], s['pictures']) for s in made['stages']] == [
            ('printing', 1),
            ('paused', 0),
            ('printing', 2),
        ]

    def test_the_gaps_are_the_stretches_with_no_picture(self):
        gaps = self.made(gap_seconds=400)['gaps']
        assert [(g['from'][11:19], g['until'][11:19], g['seconds']) for g in gaps] == [
            ('20:05:00', '20:12:00', 420.0),
            ('20:21:00', '20:29:30', 510.0),
        ]
        assert gaps[0]['after_picture'].endswith('200500.000-garage--camera_1.png')

    def test_the_start_and_the_end_of_the_job_bound_a_gap(self):
        gaps = self.made(gap_seconds=100)['gaps']
        assert gaps[0]['after_picture'] is None and gaps[0]['from'][11:19] == '20:00:00'
        record = watched()
        end = report(record, pictures_from([picture('20:01:00')]), gap_seconds=100)[
            'gaps'
        ][-1]
        assert (
            end['before_picture'] is None
            and end['until'] == record.summary()['finished_at']
        )

    def test_a_job_with_no_picture_is_one_gap_the_length_of_it(self):
        [gap] = report(watched(), [])['gaps']
        assert gap['seconds'] == 1800.0
        assert (gap['after_picture'], gap['before_picture']) == (None, None)

    def test_pictures_outside_the_job_do_not_close_a_gap(self):
        before_after = [picture('19:59:59'), picture('20:30:01')]
        [gap] = report(watched(), pictures_from(before_after))['gaps']
        assert gap['seconds'] == 1800.0

    def test_a_running_job_has_no_gap_at_its_open_end(self):
        record = JobRecord(JOB_ID)
        record.see(job('printing', 0.1), parse_time(at('20:03:00')))
        made = report(record, pictures_from([picture('20:01:00')]), gap_seconds=30)
        assert [g['until'][11:19] for g in made['gaps']] == ['20:01:00']

    def test_it_says_what_it_shows_and_nothing_about_how_the_print_went(self):
        made = self.made()
        text = json.dumps(made).lower()
        assert 'says nothing about how the print went' in text
        for verdict in ('success', 'failure', 'good', 'bad', 'defect', 'spaghetti'):
            assert verdict not in text

    def test_it_fits_the_hub_s_limit(self):
        assert len(json.dumps(self.made()).encode()) < BODY_MOST

    def test_a_report_too_large_is_trimmed_and_counts_what_it_dropped(self):
        many = [
            picture(f'20:{m:02d}:{s:02d}')
            for m in range(0, 30)
            for s in range(0, 60, 40)
        ]
        big = report(watched(), pictures_from(many), gap_seconds=1)
        assert big['gaps_total'] > 50 and len(big['gaps']) == 50
        small = fit(big, 2000)
        assert len(json.dumps(small).encode()) <= 2000
        assert small['gaps_total'] == big['gaps_total'] and len(small['gaps']) < 50

    def test_a_report_that_fits_is_not_changed(self):
        made = self.made()
        assert fit(made, BODY_MOST) == made


def test_the_fold_imports_no_media_library():
    """Times and metadata only: standard library, and nothing of alfred's own."""
    tree = ast.parse(Path(record_module.__file__).read_text(encoding='utf-8'))
    imported = {
        (
            (node.module or '').split('.')[0]
            if isinstance(node, ast.ImportFrom)
            else alias.name.split('.')[0]
        )
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in (node.names if isinstance(node, ast.Import) else [None])
    }
    assert imported <= {
        'json',
        'bisect',
        'dataclasses',
        'datetime',
        'itertools',
        'typing',
    }, imported


class TestTheTimelapse:
    """A timelapse is an edit: image clips naming the pictures taken in the
    job, in order. Nothing is opened or encoded."""

    def entries(self):
        return timeline(watched(), pictures_from(PICTURES))['entries']

    def made(self, each=0.5):
        return record_module.timelapse(
            self.entries(), lambda path: f'http://hub/{path}', each
        )

    def test_one_image_clip_for_each_picture_taken_during_the_job_in_order(self):
        made = self.made()
        names = [c['name'] for c in made['edl']['clips']]
        assert names == [
            'http://hub/captures/20261116T200200.000-garage--camera_1.png',
            'http://hub/captures/20261116T200500.000-garage--camera_1.png',
            'http://hub/captures/20261116T201200.000-garage--camera_1.png',
            'http://hub/uploads/bench-upload.jpg',
            'http://hub/captures/20261116T202100.000-garage--camera_1.png',
            'http://hub/captures/20261116T202930.000-garage--camera_1.png',
        ]

    def test_the_pictures_outside_the_job_and_the_one_with_no_time_are_left_out(self):
        names = ' '.join(c['name'] for c in self.made()['edl']['clips'])
        assert (
            '195500' not in names and '204000' not in names and 'no-time' not in names
        )

    def test_each_is_shown_for_so_long_after_the_one_before(self):
        clips = self.made(2)['edl']['clips']
        assert [(c['type'], c['start'], c['duration']) for c in clips] == [
            ('image', 0.0, 2),
            ('image', 2.0, 2),
            ('image', 4.0, 2),
            ('image', 6.0, 2),
            ('image', 8.0, 2),
            ('image', 10.0, 2),
        ]
        assert self.made(2)['seconds'] == 12.0 and self.made(2)['pictures'] == 6

    def test_a_clip_of_alfred_s_own_is_not_a_picture_of_the_job(self):
        clip = clip_from_file('videos/a.mp4', parse_time(at('20:10:00')), 3.0)
        lined = timeline(watched(), pictures_from(PICTURES) + [clip])['entries']
        made = record_module.timelapse(lined, lambda path: path)
        assert 'videos/a.mp4' not in [c['name'] for c in made['edl']['clips']]

    def test_a_job_with_no_picture_in_it_is_an_edit_with_no_clips(self):
        made = record_module.timelapse(
            timeline(watched(), [])['entries'], lambda path: path
        )
        assert made['edl'] == {'clips': []} and made['pictures'] == 0

    def test_it_is_the_shape_alfred_s_project_model_holds(self):
        from otto.models import Edl

        edl = Edl(**self.made()['edl'])
        assert [c.type for c in edl.clips] == ['image'] * 6


class TestRecordings:
    """A camera's recordings of the job, as the hub's `recordings` surface lists
    them: lined up by the job they name, their coverage reported, and a cut made
    of a few seconds of each stage."""

    def test_a_segment_is_read_with_its_job_its_start_and_its_length(self):
        [shown] = recordings_from([recording('20:05:00', seconds=42.5)])
        assert (shown.kind, shown.time_basis, shown.source, shown.duration) == (
            'recording',
            'recorded',
            'apothecary.recordings',
            42.5,
        )
        assert shown.job == JOB_ID and shown.camera == {
            'site': SITE,
            'name': 'camera_1',
        }
        assert shown.path.endswith('-garage--camera_1.webm')
        # What does not carry a path is not a recording.
        assert recordings_from([{'job': JOB_ID}, 'nonsense']) == []

    def test_another_job_s_segment_is_left_out_whatever_its_time(self):
        lined = timeline(watched(), recordings_from(RECORDINGS))
        assert lined['counts']['excluded_other_job'] == 1
        assert all(e['job'] == JOB_ID for e in lined['entries'])
        # A segment stands at the stage it started in.
        first = lined['entries'][0]
        assert (first['at'], first['stage'], first['position']) == (
            at('20:00:30'),
            'heating',
            'during',
        )
        assert lined['time_basis']['recorded'] == len(RECORDINGS) - 1

    def test_the_report_says_what_the_recordings_cover_and_leaves_the_pictures_as_they_were(
        self,
    ):
        alone = report(watched(), pictures_from(PICTURES))
        both = report(watched(), pictures_from(PICTURES) + recordings_from(RECORDINGS))
        assert both['pictures'] == alone['pictures']
        assert both['gaps'] == alone['gaps']
        made = both['recordings']
        assert made['segments'] == len(RECORDINGS) - 1
        # 20:00:30 to 20:10:30 and 20:20 to 20:30, of a half-hour job.
        assert (made['seconds'], made['job_seconds']) == (1200.0, 1800.0)
        assert made['cameras'] == {'camera_1': 1200.0, 'camera_2': 60.0}
        # The half minute before the first segment is under a gap; the ten minutes
        # between the two runs are not.
        assert made['unrecorded'] == [
            {'from': at('20:10:30'), 'until': at('20:20:00'), 'seconds': 570.0}
        ]
        by_stage = {s['stage']: s['recorded_seconds'] for s in both['stages']}
        assert by_stage['starting'] == 0.0
        assert by_stage['heating'] == 150.0  # 20:00:30 to 20:03:00
        assert by_stage['finishing'] == 60.0  # 20:29:00 to 20:30:00

    def test_a_job_nobody_recorded_reports_nothing_recorded(self):
        made = report(watched(), pictures_from(PICTURES))['recordings']
        assert (made['segments'], made['seconds'], made['cameras']) == (0, 0.0, {})
        assert made['unrecorded'] == [] and made['job_seconds'] is None

    def test_the_cut_shows_a_few_seconds_of_each_stage_from_where_it_was_recorded(self):
        lined = timeline(watched(), recordings_from(RECORDINGS))
        made = cut(watched(), lined['entries'], lambda path: f'hub/{path}', each=5.0)
        assert made['format'] == 'alfred.job-cut/1'
        shown = {s['stage']: s for s in made['stages']}
        # starting has no recording; heating starts half a minute in, as recorded.
        assert shown['starting']['shown_seconds'] == 0.0
        assert [s['shown_seconds'] for s in made['stages'][1:]] == [5.0, 5.0, 5.0]
        clips = made['edl']['clips']
        assert [c['type'] for c in clips] == ['video'] * 3
        heating, printing, finishing = clips
        assert heating['name'] == 'hub/' + recording('20:00:30')['path']
        assert (heating['inpoint'], heating['outpoint'], heating['start']) == (
            0.0,
            5.0,
            0.0,
        )
        # printing began at 20:03, half a minute into the segment from 20:02:30.
        assert printing['name'] == 'hub/' + recording('20:02:30')['path']
        assert (printing['inpoint'], printing['outpoint']) == (30.0, 35.0)
        assert finishing['name'] == 'hub/' + recording('20:29:00')['path']
        assert finishing['start'] == 10.0 and made['seconds'] == 15.0

    def test_the_cut_takes_one_camera_alone_and_crosses_a_segment_s_end(self):
        lined = timeline(watched(), recordings_from(RECORDINGS))
        made = cut(watched(), lined['entries'], str, each=90.0, camera='camera_2')
        # camera_2 recorded 20:05 to 20:06 alone: all of it, in printing.
        assert [(s['stage'], s['shown_seconds']) for s in made['stages']] == [
            ('starting', 0.0),
            ('heating', 0.0),
            ('printing', 60.0),
            ('finishing', 0.0),
        ]
        many = cut(watched(), lined['entries'], str, each=90.0, camera='camera_1')
        heating = [c for c in many['edl']['clips'] if c['start'] < 90.0]
        # 90 s of heating from 20:00:30 runs over two segments.
        assert [(c['inpoint'], c['outpoint']) for c in heating] == [
            (0.0, 60.0),
            (0.0, 30.0),
        ]

    def moments(self, made, starts):
        """Each clip's stretch of the job, (from, until), by its segment's start."""
        return [
            (
                starts[c['name']] + timedelta(seconds=c['inpoint']),
                starts[c['name']] + timedelta(seconds=c['outpoint']),
            )
            for c in made['edl']['clips']
        ]

    def test_two_cameras_segments_never_show_a_moment_twice_or_go_back(self):
        listed = [
            recording('20:02:01', camera='camera_2'),
            recording('20:02:30', camera='camera_1'),
            recording('20:03:01', camera='camera_2'),
            recording('20:03:30', camera='camera_1'),
        ]
        lined = timeline(watched(), recordings_from(listed))
        made = cut(watched(), lined['entries'], str, each=5.0)
        starts = {r['path']: parse_time(r['started_at']) for r in listed}
        shown = self.moments(made, starts)
        for (_, until), (later, _) in pairwise(shown):
            assert later >= until, shown
        # printing begins at 20:03: camera_2's last second of its first segment,
        # then camera_1 from where that stopped, not from 20:03 again.
        printing = [m for m in shown if m[0] >= parse_time(at('20:03:00'))]
        assert [(a.time().isoformat(), b.time().isoformat()) for a, b in printing] == [
            ('20:03:00', '20:03:01'),
            ('20:03:01', '20:03:05'),
        ]
        assert [(s['stage'], s['shown_seconds']) for s in made['stages']] == [
            ('starting', 0.0),
            ('heating', 5.0),
            ('printing', 5.0),
            ('finishing', 0.0),
        ]

    def test_an_overlap_shorter_than_a_clip_is_not_cut(self):
        # camera_2's segment runs 0.4 ms into printing, kept to the millisecond.
        sliver = {
            **recording('20:02:00', camera='camera_2'),
            'started_at': '2026-11-16T20:02:00.000400+00:00',
        }
        listed = [sliver, recording('20:02:30')]
        lined = timeline(watched(), recordings_from(listed))
        made = cut(watched(), lined['entries'], str, each=5.0)
        clips = made['edl']['clips']
        assert all(c['outpoint'] > c['inpoint'] for c in clips), clips
        assert all(c['duration'] >= CLIP_LEAST for c in clips), clips
        # printing is camera_1's, from 20:03, half a minute into its segment.
        assert (clips[-1]['name'], clips[-1]['inpoint']) == (listed[1]['path'], 30.0)

    def test_a_stretch_that_goes_on_in_the_next_segment_has_no_fade_between(self):
        lined = timeline(watched(), recordings_from(RECORDINGS))
        made = cut(watched(), lined['entries'], str, each=90.0, camera='camera_1')
        heating = [c for c in made['edl']['clips'] if c['start'] < 90.0]
        # One shot across two segments: the renderer's fades at its two ends only.
        assert [(c.get('fadeIn'), c.get('fadeOut')) for c in heating] == [
            (None, 0),
            (0, None),
        ]
        assert Edl(**made['edl']).clips[0].fadeIn == 1  # the renderer's own

    def test_segments_the_hub_dated_an_upload_apart_are_still_one_shot(self):
        # The hub dates each segment by its arrival less its length: the next of a
        # camera's segments begins 50 ms after the last one ends.
        first = recording('20:02:58')
        second = {
            **recording('20:03:58'),
            'started_at': at('20:03:58').replace('+00:00', '.050000+00:00'),
        }
        lined = timeline(watched(), recordings_from([first, second]))
        made = cut(watched(), lined['entries'], str, each=90.0)
        printing = [
            c
            for c in made['edl']['clips']
            if c['inpoint'] >= 2.0 or c['name'] == second['path']
        ]
        assert [(c['name'], c.get('fadeIn'), c.get('fadeOut')) for c in printing] == [
            (first['path'], None, 0),
            (second['path'], 0, None),
        ]
        # Further apart than JOIN_GAP, they are two shots, each with the renderer's fades.
        apart = {**second, 'started_at': at('20:04:00')}
        lined = timeline(watched(), recordings_from([first, apart]))
        made = cut(watched(), lined['entries'], str, each=90.0)
        assert all(
            'fadeIn' not in c and 'fadeOut' not in c for c in made['edl']['clips']
        )

    def test_another_camera_where_one_stopped_is_another_shot(self):
        first = recording('20:02:58')
        switched = {
            **recording('20:03:58', camera='camera_2'),
            'started_at': at('20:03:58').replace('+00:00', '.050000+00:00'),
        }
        lined = timeline(watched(), recordings_from([first, switched]))
        made = cut(watched(), lined['entries'], str, each=90.0)
        assert all(
            'fadeIn' not in c and 'fadeOut' not in c for c in made['edl']['clips']
        )

    def test_the_cut_counts_its_clips_by_media_type(self):
        listed = RECORDINGS[:3] + [
            {**recording('20:03:30', camera='camera_2'), 'type': 'video/mp4'}
        ]
        lined = timeline(watched(), recordings_from(listed))
        made = cut(watched(), lined['entries'], str, each=90.0)
        assert sum(made['types'].values()) == len(made['edl']['clips'])
        assert set(made['types']) == {'video/webm', 'video/mp4'}
        assert lined['entries'][0]['type'] == 'video/webm'

    def test_the_report_says_itself_in_one_sentence(self):
        recorded = report(
            watched(), pictures_from(PICTURES) + recordings_from(RECORDINGS)
        )
        assert recorded['said'] == (
            'camera_1, camera_2 recorded 1200 s of its 1800 s in 21 segments; '
            '6 pictures taken during it.'
        )
        assert report(watched(), pictures_from(PICTURES))['said'] == (
            'No camera recorded the job; 6 pictures taken during it.'
        )
        assert report(unwatched(), [])['said'] == (
            'alfred did not read this job while it ran, so its stages are not '
            'known; no camera recorded the job; 0 pictures taken during it.'
        )

    def test_a_job_alfred_did_not_read_still_says_what_was_recorded_of_it(self):
        made = report(unwatched(), recordings_from(RECORDINGS))
        assert made['said'] == (
            'alfred did not read this job while it ran, so its stages are not '
            'known; camera_1, camera_2 recorded 1200 s of its 1800 s in 21 '
            'segments; 0 pictures taken during it.'
        )
        assert made['recordings']['seconds'] == 1200.0

    def test_a_hub_that_keeps_no_recordings_is_not_said_to_have_none(self):
        made = report(watched(), pictures_from(PICTURES), recordings=False)
        assert made['recordings'] is None
        assert {s['recorded_seconds'] for s in made['stages']} == {None}
        assert made['said'] == (
            'The hub keeps no recordings; 6 pictures taken during it.'
        )
        # Its pictures, gaps and notes are as they were.
        kept = report(watched(), pictures_from(PICTURES))
        for key in ('pictures', 'gaps', 'notes', 'time_basis'):
            assert made[key] == kept[key]

    def test_a_running_job_is_measured_to_its_last_read_not_its_last_segment(self):
        record = JobRecord(JOB_ID)
        for clock, stage, progress in SAMPLES:
            record.see(job(stage, progress), parse_time(at(clock)))
        # camera_1 stopped at 20:10:30; the job was read running at 20:29.
        early = [recording(f'20:{m:02d}:30') for m in range(10)]
        made = report(record, recordings_from(early))
        assert made['recordings']['job_seconds'] == 1740.0
        assert made['recordings']['unrecorded'] == [
            {'from': at('20:10:30'), 'until': at('20:29:00'), 'seconds': 1110.0}
        ]
        assert made['said'] == (
            'camera_1 recorded 600 s of its 1740 s so far in 10 segments; '
            '0 pictures taken during it.'
        )

    def test_the_notes_are_the_pictures_as_the_counts_are(self):
        nowhere = {**recording('20:05:00'), 'started_at': None}
        alone = report(watched(), pictures_from(PICTURES))
        both = report(
            watched(),
            pictures_from(PICTURES) + recordings_from(RECORDINGS + [nowhere]),
        )
        assert both['notes'] == alone['notes'] and both['pictures'] == alone['pictures']
        # The recordings are counted under their own basis alone, and the others
        # add up to the pictures in the job.
        basis = both['time_basis']
        assert basis['recorded'] == len(RECORDINGS) - 1
        assert basis['captured'] + basis['filed'] + basis['file_modified'] == (
            both['pictures']['during']
        )

    def test_a_segment_with_no_length_is_counted_and_said_without_a_measure(self):
        # The hub keeps a segment's seconds to the millisecond: 0.0004 is 0.0.
        short = recording('20:05:00', seconds=0.0)
        made = report(watched(), recordings_from([short]))
        assert {k: made['recordings'][k] for k in ('segments', 'unmeasured')} == {
            'segments': 1,
            'unmeasured': 1,
        }
        assert made['recordings']['job_seconds'] is None
        assert made['recordings']['cameras'] == {'camera_1': 0.0}
        assert made['said'] == (
            'camera_1 kept 1 segment of it, which cannot be measured against the '
            'job; 0 pictures taken during it.'
        )
        among = report(watched(), recordings_from(RECORDINGS + [short]))
        assert among['said'] == (
            'camera_1, camera_2 recorded 1200 s of its 1800 s in 22 segments '
            '(1 with no length); 0 pictures taken during it.'
        )
