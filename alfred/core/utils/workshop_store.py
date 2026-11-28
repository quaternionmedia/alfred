"""Where the watcher keeps what it has seen: the `WorkshopRecord` collection.

The watcher runs on a thread of the api, so it writes through the synchronous
MongoDB client (`utils.db.get_sync_db`), as the Celery tasks do, to the
collection `models.workshop.WorkshopRecord` describes. A store is the two
things the watcher asks of one:

- `load()` -- every stored record, as dicts;
- `save(record, said)` -- this process's record of a job, *merged* with what is
  stored, so that two api processes watching one hub add to each other's reads
  and neither takes the other's away (`merged`).

alfred has no mode without MongoDB: the api initialises Beanie at startup
and `/health` reports the database, so the watcher always has somewhere to
keep what it sees. A failed read or write does not stop the watcher; it is
noted in its state and tried again at the next cycle.

Merging is a read, a union and a write, not one atomic operation: two
processes saving one job in the same instant can lose a read that the next
cycle's save puts back. A unique index on `job_id` keeps one document a job.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .db import get_sync_db
from .workshop_record import JobRecord

COLLECTION = 'WorkshopRecord'


def merged(
    stored: Optional[Dict[str, Any]],
    record: JobRecord,
    said: Optional[Dict[str, Any]] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """The document to write: `record` with every read the stored one holds,
    and what was said of the job, a stored `posted` kept over anything else
    (it is said once, whichever process said it) but a `posted` said again
    more times than it (`revisions`)."""
    mine = JobRecord.from_dict(record.to_dict())
    theirs = JobRecord.from_dict(stored) if stored else None
    if theirs is not None:
        mine.merge(theirs)
    doc = mine.to_dict()
    old = (stored or {}).get('said')
    kept = isinstance(old, dict) and old.get('state') == 'posted'
    newer = (
        isinstance(said, dict)
        and said.get('state') == 'posted'
        and said.get('revisions', 0) > (old or {}).get('revisions', 0)
    )
    doc['said'] = old if kept and not newer else said
    doc['updated_at'] = now or datetime.now(timezone.utc)
    return doc


class RecordStore:
    """The collection, as the watcher uses it."""

    def collection(self):
        return get_sync_db()[COLLECTION]

    def load(self) -> List[Dict[str, Any]]:
        return list(self.collection().find({}, {'_id': 0}))

    def save(self, record: JobRecord, said: Optional[Dict[str, Any]] = None) -> None:
        collection = self.collection()
        stored = collection.find_one({'job_id': record.id}, {'_id': 0})
        collection.replace_one(
            {'job_id': record.id}, merged(stored, record, said), upsert=True
        )
