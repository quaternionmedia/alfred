"""Where the watcher keeps what it has seen: the `WorkshopRecord` collection.

The watcher runs on a thread of the api, so it writes through the synchronous
MongoDB client (`utils.db.get_sync_db`), as the Celery tasks do, to the
collection `models.workshop.WorkshopRecord` describes. A store is the two
things the watcher asks of one:

- `load()` -- every stored record, as dicts;
- `save(record, said)` -- this process's record of a job, *merged* with what is
  stored, so that two api processes watching one hub add to each other's reads
  and neither takes the other's away (`merged`);
- `said(job_id)` -- what is stored as said of one job, read just before the
  watcher says it.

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


def _rank(said: Dict[str, Any]) -> tuple:
    return (
        said.get('revisions') or 0,
        said.get('state') == 'posted',
        said.get('attempts') or 0,
    )


def later(said: Optional[Dict[str, Any]], than: Optional[Dict[str, Any]]) -> bool:
    """Whether `said`, what was said of a job, is further on than `than`: said
    again more times (`revisions`, an attempt to say it again counting as one);
    else posted where the other is not; else tried more times. What one process
    said is kept over what another tried and failed to, and an attempt to say a
    report again counts its tries wherever it was made."""
    if not isinstance(said, dict) or not said.get('state'):
        return False
    if not isinstance(than, dict) or not than.get('state'):
        return True
    return _rank(said) > _rank(than)


def merged(
    stored: Optional[Dict[str, Any]],
    record: JobRecord,
    said: Optional[Dict[str, Any]] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """The document to write: `record` with every read the stored one holds,
    and what was said of the job: whichever is further on (`later`), so a
    `posted` is kept over another process's failure to say the same, and an
    attempt to say it again, posted or not, over the one it follows."""
    mine = JobRecord.from_dict(record.to_dict())
    theirs = JobRecord.from_dict(stored) if stored else None
    if theirs is not None:
        mine.merge(theirs)
    doc = mine.to_dict()
    old = (stored or {}).get('said')
    doc['said'] = said if later(said, old) else old
    doc['updated_at'] = now or datetime.now(timezone.utc)
    return doc


class RecordStore:
    """The collection, as the watcher uses it."""

    def collection(self):
        return get_sync_db()[COLLECTION]

    def load(self) -> List[Dict[str, Any]]:
        return list(self.collection().find({}, {'_id': 0}))

    def said(self, job_id: str) -> Optional[Dict[str, Any]]:
        """What is stored as said of one job, or None."""
        doc = self.collection().find_one({'job_id': job_id}, {'_id': 0, 'said': 1})
        said = (doc or {}).get('said')
        return said if isinstance(said, dict) else None

    def save(self, record: JobRecord, said: Optional[Dict[str, Any]] = None) -> None:
        collection = self.collection()
        stored = collection.find_one({'job_id': record.id}, {'_id': 0})
        collection.replace_one(
            {'job_id': record.id}, merged(stored, record, said), upsert=True
        )
