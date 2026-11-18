# The workshop

alfred can watch a workshop. A sibling app, apothecary, drives a 3D printer and
a CNC router and keeps what it knows as *surfaces*: its jobs, and the pictures
its cameras took. alfred reads those, lines the pictures up against the stages
of each job, and keeps the result as the record of the job: a timeline of which
picture shows which stage, from which a timelapse or a report of the print can
be made.

**alfred drives nothing.** It sends no machine command, ever. It makes two
kinds of request of the hub, and the adapter (`alfred/core/utils/workshop.py`)
refuses any other before it is sent:

- `GET /surfaces`, `GET /surfaces/<name>` and the event stream
  `GET /surfaces/events`, which read;
- `POST /surfaces/contributed`, which says what alfred found, once for each job
  that has finished.

It does no media work either: the record is times and metadata. No media
library is imported and no ffmpeg is run.

## Turning it on

Set `ALFRED_WORKSHOP_URL` to the hub's address, for apothecary on the same
machine `http://127.0.0.1:6283`. Unset, alfred watches nothing and `GET
/workshop` says so. In the dev stack's container, the host is
`host.docker.internal`, as for [the audio engine](configuration.md#docker-hosts-and-joe).

The hub must name alfred as a member of its family, or it answers 403 to what
alfred says back (alfred still reads, and the state says why it was refused).
apothecary's hub keeps its members in its `family.json`; its own
documentation says how.

| Setting | |
|---|---|
| `ALFRED_WORKSHOP_URL` | the hub's base address |
| `ALFRED_WORKSHOP_POLL` | seconds between alfred's reads of the jobs |
| `ALFRED_WORKSHOP_TIMEOUT` | seconds one request may take |

The watcher runs on a thread of each api process. What it saw of each job is
kept in the database (see [What is kept](#what-is-kept)), so more than one
process agrees and a restart loses nothing. [Configuration](configuration.md)
lists the settings.

## What alfred knows of a job

The hub's `jobs` surface says that a job began and that it ended, with their
times and how it ended. Between the two it says only where the job stands when
someone reads it: its `detail.stage` (`starting`, `heating`, `printing`,
`paused`, `finishing`) and its `progress`, 0 to 1. So alfred reads the jobs
every `ALFRED_WORKSHOP_POLL` seconds while it watches, and a *stage* is what
those reads showed: it runs from the first read that showed it to the first read
that showed another.

- A stage shorter than the poll can be missed.
- Each stage carries `unwatched_seconds`, how long after the last read that
  showed it it stays in question, rather than a guess.
- A job alfred was not reading while it ran has no stages between begin and
  end, and says `watched: false`. A stage with `stage: null` is time nobody
  read.
- Times the hub gives are the hub's; the times of reads are alfred's own clock.
  They are the same machine's by default.

The `pictures` surface gives each picture's `taken_at`, which is its file's
time. For a frame a camera took, that is when it was taken
(`time_basis: captured`). For a picture someone uploaded it is when it was put
there, which may be later than when it was taken (`filed`). A picture with no
readable time, or a time with no zone, is `unknown`: it is placed nowhere and
no time is made up for it.

## Routes

Seen by anyone signed in, as the media library is: the workshop belongs to the
server, not to one account. Each answer is computed on read from what the
watcher holds; none is stored.

| Route | Answers |
|---|---|
| `GET /workshop` | whether a hub is configured and answers, the stream, how many changes were missed, the jobs alfred has been told of (running first, then the newest) and what it said back about each finished one |
| `GET /workshop/jobs/{id}/timeline` | the job's stages and every picture in time order, with its place against the job and the stage and progress it stands at |
| `GET /workshop/jobs/{id}/report` | the stages with their durations and pictures, counts, and the gaps with no picture |

`GET /workshop/jobs/{id}/timeline` and `.../report` answer 503
`workshop_missing` with no hub, and 404 `not_found` for a job alfred was not
told of ([errors](api/errors.md)). Both take `library=true`, which adds alfred's
own library files modified while the job ran: the library knows a file's length
and its modification time and never when it was filmed, so that time is
`file_modified`. The report takes `gap_seconds` (default 60).

### The timeline

```json
{
  "format": "alfred.job-timeline/1",
  "job": {"id": "…", "kind": "print", "site": "garage", "machine": "printer_1",
          "started_at": "…T20:00:00+00:00", "finished_at": "…T20:30:00+00:00",
          "outcome": "done", "running": false, "seconds": 1800.0,
          "watched": true, "reads": 7},
  "stages": [{"stage": "printing", "from": "…", "until": "…", "seconds": 1560.0,
              "unwatched_seconds": 540.0, "reads": 3}],
  "entries": [{"kind": "picture", "name": "…png", "path": "captures/…png",
               "source": "apothecary.pictures",
               "camera": {"site": "garage", "name": "camera_1"},
               "at": "…T20:12:00+00:00", "time_basis": "captured",
               "position": "during", "offset_seconds": 720.0, "duration": null,
               "stage": "printing", "stage_index": 2,
               "progress": 0.35, "progress_as_of": "…T20:10:00+00:00"}],
  "counts": {"before": 1, "during": 6, "after": 1, "unknown": 1,
             "excluded_other_site": 1},
  "notes": ["…"]
}
```

`position` is `before`, `during`, `after` or `unknown`; only a picture
`during` has a stage and progress, which are those of the latest read at or
before it, a step and not an interpolation. A picture taken by another site's
camera is left out and counted; one no camera took (an upload) is kept and has
no camera. `notes` says what the record does not know.

### The report

The report is the timeline folded: the same `job` and `notes`; each stage with
the number of pictures during it (`pictures`); the `pictures` counts; and the
`gaps`, each `{from, until, seconds, after_picture, before_picture}`, null at
the job's start or end. `stages` is cut at 200 and `gaps` at 50, with
`stages_total` and `gaps_total` saying how many there were.

## What is kept

alfred always runs with MongoDB, so what the watcher saw is stored: one
`WorkshopRecord` document per job (`alfred/core/models/workshop.py`) holding
the job's facts, each read of it (`at`, `stage`, `progress`, and whether it was
an `event` or a `read`), and what alfred said to the hub of it. Each api process
saves what changed in a cycle, merged with what is stored, and reads the others'
back at the start of the next, so they agree to within one poll. A restart keeps
the stages. A database that is down is noted in `GET /workshop` (`store_error`)
and the watcher goes on from memory.

Not kept: the pictures, which the hub lists again each cycle; and anything
computed from the records (the timeline and the report), which is made on read.
The merge is a read, a union and a write, not one atomic step: two processes
saving one job in the same instant can lose a read that the next cycle puts
back.

## What alfred says back

When a job it saw run has ended, alfred posts one observation to the hub: `by:
"alfred"`, about the `jobs` surface, in frame `none`, `key` the job's id, `at`
the job's end, and the report as its body, under the hub's 16 KB. An
observation says what the record shows, never what it means about the print.

The hub answers 403 if it does not list alfred as a member, 404 for an unknown
surface and 422 for a body or frame it refuses. alfred does not say it again;
`GET /workshop` gives each job's `reports` entry with the status and the hub's
reason. A request that did not arrive is tried three times. What alfred said
earlier is read from the hub when the watcher starts, so a restart does not say
a job's report twice. A job alfred first met already ended has no stages it
saw, and is not reported.

## A timelapse

A timelapse is an edit alfred's project model can hold: a project whose clips
are the timeline's pictures in order, each an image shown for a few seconds,
rendered as any project is. It is not built here, for what it needs:

- Each picture must be a file alfred's renderer can open: a name in alfred's
  media library, or a URL on a host `ALFRED_REMOTE_MEDIA_HOSTS` lists. The
  pictures are in apothecary's picture folder, and alfred holds none of them. A
  copy into the library, or apothecary's picture file route (`GET
  /photos/pictures/file`) reachable by the renderer on an allowed host, has to
  come first, and the render runs in otto, in the renderer's container, which
  may not reach the hub's loopback address.
- A decision on which pictures count (those `during` the job, and from which
  cameras), and how long each is shown.
