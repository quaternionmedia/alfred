"""What alfred saw of a workshop job: the stored record of it.

One document per job the hub has told alfred of. `samples` are the reads of the
job that make its stages (`utils.workshop_record.Sample`): when, which stage,
how far, and whether the hub said it on its stream (`events`) or alfred read it
(`reads`). Storing them is what lets a timeline outlive a restart of the api
and be the same in every api process; without them a restart keeps only the
hub's own begin, end and outcome.

`said` is what alfred told the hub of the job (`utils.workshop_watch`), kept so
that a process that did not say it knows it was said.

The watcher runs on a thread and writes through the synchronous client, as the
Celery tasks do (`utils.workshop_store`); this class is the collection's schema,
its one-per-job index, and the registration `init_beanie` makes at startup.
Times are stored as BSON dates, so MongoDB reads them back in UTC.
"""

from datetime import datetime
from typing import List, Literal, Optional

from beanie import Document
from pydantic import BaseModel
from pymongo import IndexModel


class StoredRead(BaseModel):
    at: datetime
    stage: Optional[str] = None
    progress: Optional[float] = None
    source: Literal['reads', 'events', 'hub'] = 'reads'


class WorkshopRecord(Document):
    job_id: str
    kind: Optional[str] = None
    site: Optional[str] = None
    machine: Optional[str] = None
    part: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    outcome: str = 'running'
    reason: Optional[str] = None
    samples: List[StoredRead] = []
    # What alfred said to the hub of this job: {state, status, why, attempts, at}.
    said: Optional[dict] = None
    updated_at: Optional[datetime] = None

    class Settings:
        name = 'WorkshopRecord'
        indexes = [IndexModel('job_id', unique=True, name='one_record_per_job')]
