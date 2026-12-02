# The workshop

alfred can watch a workshop. A sibling app, apothecary, drives a 3D printer and
a CNC router and keeps what it knows as *surfaces*: its jobs, the pictures its
cameras took, and what its cameras recorded during a job. alfred reads those,
lines the pictures and the recordings up against the stages of each job, and
keeps the result as the record of the job: a timeline of which picture or
recording shows which stage, from which a report, a timelapse or a cut of the
job by its stages can be made.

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

The hub must name alfred as a member of its family and hold a token for it, or
it refuses what alfred says back (alfred still reads, and the state says why it
was refused: 403 for a name the hub's table does not hold, 401 for a missing or
wrong token). On the real hub its owner makes the token with
`apothecary family token alfred`, which shows it once; `ALFRED_WORKSHOP_TOKEN`
is that value. It is sent as `Authorization: Bearer <token>` on the one
observation and on nothing else, and alfred never shows, logs or answers it.
`apothecary serve --simulated` seeds its own table with alfred and the
published test token `simulated-alfred-token`, for trying alfred against it.

| Setting | |
|---|---|
| `ALFRED_WORKSHOP_URL` | the hub's base address |
| `ALFRED_WORKSHOP_POLL` | seconds between alfred's reads of the jobs |
| `ALFRED_WORKSHOP_TOKEN` | the secret the hub's member table gives alfred, sent as a bearer token with what alfred says back, never shown |
| `ALFRED_WORKSHOP_TIMEOUT` | seconds one request may take |

The watcher runs on a thread of each api process. What it saw of each job is
kept in the database (see [What is kept](#what-is-kept)), so more than one
process agrees and a restart loses nothing. [Configuration](configuration.md)
lists the settings.

## Trying it against the simulated hub

`apothecary serve --simulated --port 6292`, from an apothecary checkout, is a
hub with simulated machines on a state folder of its own. Point alfred at it
with `ALFRED_WORKSHOP_URL=http://127.0.0.1:6292` and
`ALFRED_WORKSHOP_TOKEN=simulated-alfred-token`, send a simulated print through
its API, and keep a picture or two during it. The trial that does this, and
checks what alfred made of it, is `tests/family/test_workshop_hub.py`; it runs
where `ALFRED_FAMILY_APOTHECARY` names that checkout (with a `.venv` of its own)
and is skipped, saying so, where it does not.

## What alfred knows of a job

The hub's `jobs` surface says that a job began and that it ended, with their
times and how it ended. Between the two it says where the job stands when
someone reads it: its `detail.stage`, the hub's own word, and its `progress`, 0
to 1. A print says `starting`, then the stage of the line in flight: `homing`
for a G28, `heating` for an M109 or M190, `probing` for a G29, `first layer`
for the lines of the first layer the slicer marks and `printing` for any other;
then `paused`, `finishing` and `cancelling`. A router's cut says `running`
throughout (apothecary's docs/surfaces.md, *A job's stages*). alfred takes
whatever word the hub says and makes no list of its own.

**Where the hub lists the job's stages** (`detail.stages`: every stage the job
has been in, with when it began), those are the job's stages, each from when
it began, by the hub's clock (`basis: hub`), whether alfred read the job while
it ran or only at its end; alfred's reads and the stream's events give its
progress alone. A job's end is not a stage. Elsewhere alfred reads the jobs
every `ALFRED_WORKSHOP_POLL` seconds while it watches, and a *stage* is what
those reads showed: it runs from the first read that showed it to the first read
that showed another.

- **Where the hub says each stage change on its stream** (a `jobs` change with
  the job as its body, on each stage change and at a bounded rate for progress),
  alfred takes the stage from the event, at the hub's own time, and needs no
  timer for it. Each stage says which it rests on: `basis` is `hub`, `events`
  or `reads`. The reads of `GET /surfaces/jobs` stay, as the fallback where the
  stream says only that a job began and ended, and fill any stage no event
  named. A change that names no stage keeps the stage last known.
- A stage shorter than the poll can be missed, where it rests on reads.
- Each stage carries `unwatched_seconds`, how long after the last read that
  showed it it stays in question, rather than a guess: 0 for a stage the hub
  listed.
- A job alfred was not reading while it ran says `watched: false`, and has no
  stages between begin and end unless the hub listed them (`stages_known`). A
  stage with `stage: null` is time nobody read, or the start of a job whose
  oldest stages the hub no longer lists (it keeps the newest 200).
- Times the hub gives are the hub's; the times of reads are alfred's own clock.
  They are the same machine's by default.

The `pictures` surface gives each picture's `taken_at`, which is its file's
time. For a frame a camera took, that is when it was taken
(`time_basis: captured`). For a picture someone uploaded it is when it was put
there, which may be later than when it was taken (`filed`). A picture with no
readable time, or a time with no zone, is `unknown`: it is placed nowhere and
no time is made up for it.

Because that time is a file's, the timeline and the report count how many of the
pictures in the job rest on each kind (`time_basis`: `captured`, `recorded`,
`filed`, `file_modified`), and a note says how many rest on a file's time, not a
camera's: that is how much to trust the line-up.

The `recordings` surface lists each segment a camera recorded while a job ran:
the job's id, the camera, when the segment started by the hub's clock, and how
long it runs (`time_basis: recorded`). A segment is lined up with the job it
names and with no other, whatever its time, so two machines' jobs at once keep
their own; another job's segment is left out and counted
(`excluded_other_job`). It stands at the stage it started in. A hub that keeps
no recordings names no such surface: alfred then reads and follows the jobs
and the pictures alone, and `GET /workshop` says `recordings_known: null`. A
read of them that fails another way (another 4xx, a 5xx, a snapshot that lists
no recordings) is said as `recordings_error`: the jobs and the pictures are
still read and followed and the ended jobs said, the recordings stand as they
were last read, and they are read again at the next cycle. Recordings that have
not read once since alfred started are not known, which is not none: a job's
report waits for them as for recordings, says `recordings: null` with
`recordings_unread` (why) and that they could not be read, and is said again
once they read and hold any of the job's.

## The page

`/#!/workshop` (signed in, as every view outside the editor) is the workshop in
the browser. It reads `GET /workshop` and lists the jobs alfred knows, running
first and then the newest, with what was said to the hub of each. Choosing one
draws its timeline as a strip: the stages along it, each marked as read from the
hub's events or from alfred's reads, time nobody read hatched; a mark for each
picture in the job, where it falls, saying the stage and progress at that moment
when it is pointed at; the stretches with no picture as hatched gaps; and each
camera's recorded segments in a track of their own, a row a camera, with the
stretches no camera recorded hatched. The pictures before the job, after it and
with no time are listed beside the strip, not drawn in it, and the segments
have a table of their own. The report is beside the strip: first `said`, the
sentence alfred said to the hub of the job; then each stage's time, pictures
and recorded seconds, the counts, what the recordings cover (or that the hub
keeps none), what the times rest on, the gaps and the notes. The page
computes nothing the server has not: it only sizes what the routes below
answer, and asks for nothing else of the workshop. It is not in the editor's
Panels menu, and the editor's layout is as it was.

## Routes

Seen by anyone signed in, as the media library is: the workshop belongs to the
server, not to one account. Each answer is computed on read from what the
watcher holds; none is stored.

| Route | Answers |
|---|---|
| `GET /workshop` | whether a hub is configured and answers, the stream, how many changes were missed, the jobs alfred has been told of (running first, then the newest) and what it said back about each finished one |
| `GET /workshop/jobs/{id}/timeline` | the job's stages and every picture in time order, with its place against the job and the stage and progress it stands at |
| `GET /workshop/jobs/{id}/report` | the stages with their durations and pictures, counts, what the pictures' times rest on, and the gaps with no picture |
| `GET /workshop/jobs/{id}/timelapse` | the job's pictures as an edit: [A timelapse](#a-timelapse) |
| `GET /workshop/jobs/{id}/cut` | the job's recordings as an edit, a few seconds of each stage: [A cut by stage](#a-cut-by-stage) |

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
the job's start or end. Each stage also says its `recorded_seconds`, and
`recordings` says what the recordings cover: how many `segments`, the
`seconds` of the job any camera recorded against its `job_seconds`, the seconds
by each of the `cameras`, and the `unrecorded` stretches longer than
`gap_seconds`, each `{from, until, seconds}`. A segment the hub keeps with no
start or no length (it keeps seconds to the millisecond, so a segment stopped
as it began has none) is counted in `segments` and in `unmeasured`, and covers
nothing; with no segment to measure, `job_seconds` is null and `said` says so.
Until a job ends, its end is the latest of its last read and its latest
segment's end, so a camera that stopped early leaves the rest unrecorded. From
a hub that keeps no recordings, `recordings` is null and each stage's
`recorded_seconds` too: not known, which is not none. The pictures' counts,
gaps and notes leave the recordings out; `time_basis` counts them under
`recorded` alone, so its other kinds add up to the pictures in the job. `said`
is the report in one sentence: that its stages are not known, where alfred did
not read the job as it ran and the hub listed none; which cameras recorded how
much of the job, that none did, or that the hub keeps no recordings; and how
many pictures were taken during it. It is for a page that lists what the
family's members said of a job. `stages` is cut at 200 and `gaps` at 50, with
`stages_total` and `gaps_total` saying how many there were.

## What is kept

alfred always runs with MongoDB, so what the watcher saw is stored: one
`WorkshopRecord` document per job (`alfred/core/models/workshop.py`) holding
the job's facts, each read of it (`at`, `stage`, `progress`, and whether it was
an `event`, a `read` or the `hub`'s list, each time to the millisecond, as
MongoDB keeps one, so a record read back matches the one in memory), and what
alfred said to the hub of it. Each api process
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

Where the hub keeps recordings, the report waits 20 seconds after the job's end
(`GRACE_SECONDS`, by alfred's clock against the hub's end): the page keeps a
camera's last segment at its next read of the board after the end, and sends it
then. A segment of the job that arrives later still makes the report said
again, as a newer observation of the job, at most twice (`REVISIONS`); the
hub keeps both and reads them newest first. `reports` says, of the latest try,
how many segments its report counted (`segments`) and how many times the report
was said again (`revisions`), and apart from it the newest report the hub holds
(`held`: its revision and segments), so a try to say it again that is refused,
fails or is given up on still shows the report the hub has, and a segment later
still says it again. A try that does not arrive is tried and given up on as any
request is. A report said before alfred started is not said again for the
restart; the store keeps what it counted, so a segment of the job that arrives
after the restart says it again as any late segment does. What was said of a
job, or tried, is kept in the store as soon as it is said, and read from it
again just before the job is said (the one further on taken: said again more
times, else posted, else tried more), so two api processes say each report
once; two that post in the same moment, before either has kept its own, can
each say it.

The hub answers 401 if it wants alfred's member token and was not given one (or
the wrong one: `ALFRED_WORKSHOP_TOKEN`), 403 if it does not list alfred as a
member, 404 for an unknown surface and 422 for a body or frame it refuses.
alfred does not say it again;
`GET /workshop` gives each job's `reports` entry with the status and the hub's
reason. A request that did not arrive is tried three times. What alfred said
earlier is read from the hub when the watcher starts, so a restart does not say
a job's report twice. A job alfred first met already ended has no stages it
saw, and is not reported. A report alfred cannot make is kept as `failed` with
why, tried at the next cycles as a request that did not arrive is, and the
other jobs are said; a fault of alfred's own anywhere in a cycle is logged,
named in `GET /workshop`'s `last_error` (`alfred's watcher failed: …`, the
hub's `reachable` as last read) with `faults`, the cycles in a row it ended,
and waited out as the hub's failures are: the watching never ends but for no
hub, and the page says it has stopped while `faults` is above 0. One job alfred
cannot take, or one stored record it cannot read, is left out and counted
(`jobs_not_taken`; a record's also in `store_error`), and the rest are taken.

## A timelapse

`GET /workshop/jobs/{id}/timelapse` answers an edit alfred's project model can
hold: an `edl` with one `image` clip for each picture taken *during* the job, in
time order, each starting `seconds_each` (default 0.5) after the one before,
naming the picture at the hub (`<hub>/photos/pictures/file?path=…`). It is a
project's `edl` to save with `POST /project`, or to render with `POST /render`
as it stands. alfred creates and renders nothing for you, and does no media work
to make it: it is names and times.

`renderable` says whether this server would take it as it is, and `problems`
why not. A render fetches each picture by URL, so the render has to be able to
reach it:

- **The hub's host must be allowed.** Set `ALFRED_REMOTE_MEDIA_HOSTS` to the
  hub's host (`127.0.0.1` for apothecary on this machine). That setting lets
  otto fetch from that host for any clip anyone sends, so set it knowing what
  else the host serves; apothecary answers its own machine only.
- **The renderer has to reach the hub.** Rendering happens in otto, in the
  renderer's process or container. A hub on this machine's loopback is not the
  container's loopback, and apothecary refuses a request that does not come
  from its own machine (`apothecary/stays_local.py`), so a containerised
  renderer is refused. The pictures would have to be copied into alfred's media
  library as `videos/<file>`, which alfred does not do: it would be a write into
  the library from another system's files, with its own rules for names and
  size. Until then, a render run on the host itself, outside a container, can take
  the edit as it is.
- **Which pictures count** is the timeline's rule: those whose time falls in
  the job, from the job's site's cameras and from no camera. A person may want
  one camera's alone, which the route does not ask for.

Clips from alfred's own library, and a timelapse that is saved or rendered by
the route itself, are not built.

## A cut by stage

`GET /workshop/jobs/{id}/cut` answers an edit alfred's project model can hold,
cut against the job: for each stage alfred knows, in order, up to `each` seconds
(default 5) of what a camera recorded in it, from the stage's first recorded
moment. Each stretch is a `video` clip naming its segment where the hub serves
it (`<hub>/photos/recordings/file?path=…`), with the point in the segment to
start from (`inpoint`) and to stop at (`outpoint`); a stretch that runs past a
segment's end goes on in the next. The stretches go forward in the job's time
and never back: where two cameras' segments overlap, each stretch starts where
the one before it stopped. A stretch shorter than a tenth of a second is not
cut (the renderer refuses a clip whose out-point is not after its in-point).
A stretch of the same camera that goes on where the one before it stopped, or within a second of
it (the hub dates a segment by its arrival less its length, so the next of a
camera's segments begins an upload's time after the last ends), is one shot: the two
have `fadeOut` and `fadeIn` 0 between them, and the renderer's own fades stay at
the shot's ends. `camera` takes one camera's recordings alone. `stages` says how
many seconds of each stage are shown, 0 for a stage no camera recorded, and
`types` how many clips name a recording of each media type. It is names and
times: alfred opens no recording and renders nothing.

`renderable` and `problems` are the timelapse's: a render fetches each segment
by URL, so the hub's host must be in `ALFRED_REMOTE_MEDIA_HOSTS` and the
renderer must reach the hub. The renderer (otto) also fetches only the media
types it knows, `video/mp4` alone among videos, by asking the hub first with a
`HEAD`: the hub's recorder writes WebM where the browser can record it, and a
cut of WebM recordings says so as a problem. apothecary's recordings and
pictures answer `HEAD` from its job-recordings stack on; an older hub answers
405, which alfred cannot see without asking. Rendering or previewing it fetches the hub's
recordings into the renderer, which apothecary's *personal data stays on the
device* record (qm#121) holds open until it is ratified: the cut is made and
named; what renders it waits on that record.
