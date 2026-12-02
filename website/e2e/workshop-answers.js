/**
 * What alfred's own routes answer for the recorded job of
 * tests/unit/workshop_world.py (a print of half an hour; pictures before it, in
 * it, after it, with no time and from another site's camera; two cameras'
 * recordings of it and one of another job), taken from `GET /workshop`,
 * `GET /workshop/jobs/{id}/timeline` and `.../report?gap_seconds=120`.
 * workshop.spec.js answers the page's reads with it, as no hub runs in this stack.
 * tests/unit/test_workshop_routes.py makes it, and fails when it is not what
 * the routes answer: ALFRED_WRITE_PAGE_ANSWERS=1 writes it again.
 */
module.exports = {
  "report": {
    "format": "alfred.job-report/1",
    "gap_seconds": 120.0,
    "gaps": [
      {
        "after_picture": "20261116T200200.000-garage--camera_1.png",
        "before_picture": "20261116T200500.000-garage--camera_1.png",
        "from": "2026-11-16T20:02:00+00:00",
        "seconds": 180.0,
        "until": "2026-11-16T20:05:00+00:00"
      },
      {
        "after_picture": "20261116T200500.000-garage--camera_1.png",
        "before_picture": "20261116T201200.000-garage--camera_1.png",
        "from": "2026-11-16T20:05:00+00:00",
        "seconds": 420.0,
        "until": "2026-11-16T20:12:00+00:00"
      },
      {
        "after_picture": "20261116T201200.000-garage--camera_1.png",
        "before_picture": "bench-upload.jpg",
        "from": "2026-11-16T20:12:00+00:00",
        "seconds": 180.0,
        "until": "2026-11-16T20:15:00+00:00"
      },
      {
        "after_picture": "bench-upload.jpg",
        "before_picture": "20261116T202100.000-garage--camera_1.png",
        "from": "2026-11-16T20:15:00+00:00",
        "seconds": 360.0,
        "until": "2026-11-16T20:21:00+00:00"
      },
      {
        "after_picture": "20261116T202100.000-garage--camera_1.png",
        "before_picture": "20261116T202930.000-garage--camera_1.png",
        "from": "2026-11-16T20:21:00+00:00",
        "seconds": 510.0,
        "until": "2026-11-16T20:29:30+00:00"
      }
    ],
    "gaps_total": 5,
    "job": {
      "events": 0,
      "finished_at": "2026-11-16T20:30:00+00:00",
      "hub_stages": 0,
      "id": "20261116T200000.000-dev_ttyUSB0",
      "kind": "print",
      "machine": "printer_1",
      "outcome": "done",
      "part": "bracket",
      "reads": 7,
      "reason": null,
      "running": false,
      "seconds": 1800.0,
      "site": "garage",
      "stages_known": true,
      "started_at": "2026-11-16T20:00:00+00:00",
      "watched": true
    },
    "notes": [
      "What the record shows of what the hub and its cameras gave alfred: stages as alfred's reads of the hub saw them, pictures by their file times. It says nothing about how the print went.",
      "1 had no time and are placed nowhere.",
      "1 fall before the job and 1 after it, and are not counted in it.",
      "1 of the 6 in the job rest on a file's time, not on when a camera took them."
    ],
    "pictures": {
      "after": 1,
      "before": 1,
      "during": 6,
      "excluded_other_site": 1,
      "unknown": 1
    },
    "recordings": {
      "cameras": {
        "camera_1": 1200.0,
        "camera_2": 60.0
      },
      "job_seconds": 1800.0,
      "seconds": 1200.0,
      "segments": 21,
      "unmeasured": 0,
      "unrecorded": [
        {
          "from": "2026-11-16T20:10:30+00:00",
          "seconds": 570.0,
          "until": "2026-11-16T20:20:00+00:00"
        }
      ],
      "unrecorded_total": 1
    },
    "recordings_unread": null,
    "said": "camera_1, camera_2 recorded 1200 s of its 1800 s in 21 segments; 6 pictures taken during it.",
    "stages": [
      {
        "basis": "reads",
        "from": "2026-11-16T20:00:00+00:00",
        "pictures": 0,
        "reads": 1,
        "recorded_seconds": 0.0,
        "seconds": 10.0,
        "stage": "starting",
        "until": "2026-11-16T20:00:10+00:00",
        "unwatched_seconds": 10.0
      },
      {
        "basis": "reads",
        "from": "2026-11-16T20:00:10+00:00",
        "pictures": 1,
        "reads": 1,
        "recorded_seconds": 150.0,
        "seconds": 170.0,
        "stage": "heating",
        "until": "2026-11-16T20:03:00+00:00",
        "unwatched_seconds": 170.0
      },
      {
        "basis": "reads",
        "from": "2026-11-16T20:03:00+00:00",
        "pictures": 4,
        "reads": 3,
        "recorded_seconds": 990.0,
        "seconds": 1560.0,
        "stage": "printing",
        "until": "2026-11-16T20:29:00+00:00",
        "unwatched_seconds": 540.0
      },
      {
        "basis": "reads",
        "from": "2026-11-16T20:29:00+00:00",
        "pictures": 1,
        "reads": 1,
        "recorded_seconds": 60.0,
        "seconds": 60.0,
        "stage": "finishing",
        "until": "2026-11-16T20:30:00+00:00",
        "unwatched_seconds": 60.0
      }
    ],
    "stages_total": 4,
    "time_basis": {
      "captured": 5,
      "file_modified": 0,
      "filed": 1,
      "recorded": 21
    }
  },
  "state": {
    "configured": true,
    "faults": 0,
    "following": false,
    "hub": "http://127.0.0.1:6283",
    "jobs": [
      {
        "events": 0,
        "finished_at": "2026-11-16T20:30:00+00:00",
        "hub_stages": 0,
        "id": "20261116T200000.000-dev_ttyUSB0",
        "kind": "print",
        "machine": "printer_1",
        "outcome": "done",
        "part": "bracket",
        "reads": 7,
        "reason": null,
        "running": false,
        "seconds": 1800.0,
        "site": "garage",
        "stages_known": true,
        "started_at": "2026-11-16T20:00:00+00:00",
        "watched": true
      }
    ],
    "jobs_not_taken": 0,
    "last_error": null,
    "last_event_at": null,
    "last_read_at": null,
    "missed_events": 0,
    "pictures_known": 10,
    "poll_seconds": 10,
    "problem": null,
    "reachable": null,
    "recordings_error": null,
    "recordings_known": 22,
    "reports": {
      "20261116T200000.000-dev_ttyUSB0": {
        "at": "2026-11-16T20:30:25+00:00",
        "attempts": 1,
        "segments": 21,
        "state": "posted"
      }
    },
    "started": false,
    "store_error": null,
    "stored": false,
    "unreadable_events": 0
  },
  "timeline": {
    "counts": {
      "after": 1,
      "before": 1,
      "during": 27,
      "excluded_other_job": 1,
      "excluded_other_site": 1,
      "unknown": 1
    },
    "entries": [
      {
        "at": "2026-11-16T19:55:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
        "job": null,
        "kind": "picture",
        "name": "20261116T195500.000-garage--camera_1.png",
        "offset_seconds": -300.0,
        "path": "captures/20261116T195500.000-garage--camera_1.png",
        "position": "before",
        "progress": null,
        "progress_as_of": null,
        "source": "apothecary.pictures",
        "stage": null,
        "stage_index": null,
        "time_basis": "captured",
        "type": null
      },
      {
        "at": "2026-11-16T20:00:30+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T200030.000-garage--camera_1.webm",
        "offset_seconds": 30.0,
        "path": "captures/20261116T200030.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.0,
        "progress_as_of": "2026-11-16T20:00:10+00:00",
        "source": "apothecary.recordings",
        "stage": "heating",
        "stage_index": 1,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:01:30+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T200130.000-garage--camera_1.webm",
        "offset_seconds": 90.0,
        "path": "captures/20261116T200130.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.0,
        "progress_as_of": "2026-11-16T20:00:10+00:00",
        "source": "apothecary.recordings",
        "stage": "heating",
        "stage_index": 1,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:02:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
        "job": null,
        "kind": "picture",
        "name": "20261116T200200.000-garage--camera_1.png",
        "offset_seconds": 120.0,
        "path": "captures/20261116T200200.000-garage--camera_1.png",
        "position": "during",
        "progress": 0.0,
        "progress_as_of": "2026-11-16T20:00:10+00:00",
        "source": "apothecary.pictures",
        "stage": "heating",
        "stage_index": 1,
        "time_basis": "captured",
        "type": null
      },
      {
        "at": "2026-11-16T20:02:30+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T200230.000-garage--camera_1.webm",
        "offset_seconds": 150.0,
        "path": "captures/20261116T200230.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.0,
        "progress_as_of": "2026-11-16T20:00:10+00:00",
        "source": "apothecary.recordings",
        "stage": "heating",
        "stage_index": 1,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:03:30+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T200330.000-garage--camera_1.webm",
        "offset_seconds": 210.0,
        "path": "captures/20261116T200330.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.05,
        "progress_as_of": "2026-11-16T20:03:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:04:30+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T200430.000-garage--camera_1.webm",
        "offset_seconds": 270.0,
        "path": "captures/20261116T200430.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.05,
        "progress_as_of": "2026-11-16T20:03:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:05:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
        "job": null,
        "kind": "picture",
        "name": "20261116T200500.000-garage--camera_1.png",
        "offset_seconds": 300.0,
        "path": "captures/20261116T200500.000-garage--camera_1.png",
        "position": "during",
        "progress": 0.05,
        "progress_as_of": "2026-11-16T20:03:00+00:00",
        "source": "apothecary.pictures",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "captured",
        "type": null
      },
      {
        "at": "2026-11-16T20:05:00+00:00",
        "camera": {
          "name": "camera_2",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T200500.000-garage--camera_2.webm",
        "offset_seconds": 300.0,
        "path": "captures/20261116T200500.000-garage--camera_2.webm",
        "position": "during",
        "progress": 0.05,
        "progress_as_of": "2026-11-16T20:03:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:05:30+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T200530.000-garage--camera_1.webm",
        "offset_seconds": 330.0,
        "path": "captures/20261116T200530.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.05,
        "progress_as_of": "2026-11-16T20:03:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:06:30+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T200630.000-garage--camera_1.webm",
        "offset_seconds": 390.0,
        "path": "captures/20261116T200630.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.05,
        "progress_as_of": "2026-11-16T20:03:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:07:30+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T200730.000-garage--camera_1.webm",
        "offset_seconds": 450.0,
        "path": "captures/20261116T200730.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.05,
        "progress_as_of": "2026-11-16T20:03:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:08:30+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T200830.000-garage--camera_1.webm",
        "offset_seconds": 510.0,
        "path": "captures/20261116T200830.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.05,
        "progress_as_of": "2026-11-16T20:03:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:09:30+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T200930.000-garage--camera_1.webm",
        "offset_seconds": 570.0,
        "path": "captures/20261116T200930.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.05,
        "progress_as_of": "2026-11-16T20:03:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:12:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
        "job": null,
        "kind": "picture",
        "name": "20261116T201200.000-garage--camera_1.png",
        "offset_seconds": 720.0,
        "path": "captures/20261116T201200.000-garage--camera_1.png",
        "position": "during",
        "progress": 0.35,
        "progress_as_of": "2026-11-16T20:10:00+00:00",
        "source": "apothecary.pictures",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "captured",
        "type": null
      },
      {
        "at": "2026-11-16T20:15:00+00:00",
        "camera": null,
        "duration": null,
        "job": null,
        "kind": "picture",
        "name": "bench-upload.jpg",
        "offset_seconds": 900.0,
        "path": "uploads/bench-upload.jpg",
        "position": "during",
        "progress": 0.35,
        "progress_as_of": "2026-11-16T20:10:00+00:00",
        "source": "apothecary.pictures",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "filed",
        "type": null
      },
      {
        "at": "2026-11-16T20:20:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T202000.000-garage--camera_1.webm",
        "offset_seconds": 1200.0,
        "path": "captures/20261116T202000.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.7,
        "progress_as_of": "2026-11-16T20:20:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:21:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
        "job": null,
        "kind": "picture",
        "name": "20261116T202100.000-garage--camera_1.png",
        "offset_seconds": 1260.0,
        "path": "captures/20261116T202100.000-garage--camera_1.png",
        "position": "during",
        "progress": 0.7,
        "progress_as_of": "2026-11-16T20:20:00+00:00",
        "source": "apothecary.pictures",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "captured",
        "type": null
      },
      {
        "at": "2026-11-16T20:21:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T202100.000-garage--camera_1.webm",
        "offset_seconds": 1260.0,
        "path": "captures/20261116T202100.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.7,
        "progress_as_of": "2026-11-16T20:20:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:22:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T202200.000-garage--camera_1.webm",
        "offset_seconds": 1320.0,
        "path": "captures/20261116T202200.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.7,
        "progress_as_of": "2026-11-16T20:20:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:23:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T202300.000-garage--camera_1.webm",
        "offset_seconds": 1380.0,
        "path": "captures/20261116T202300.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.7,
        "progress_as_of": "2026-11-16T20:20:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:24:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T202400.000-garage--camera_1.webm",
        "offset_seconds": 1440.0,
        "path": "captures/20261116T202400.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.7,
        "progress_as_of": "2026-11-16T20:20:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:25:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T202500.000-garage--camera_1.webm",
        "offset_seconds": 1500.0,
        "path": "captures/20261116T202500.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.7,
        "progress_as_of": "2026-11-16T20:20:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:26:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T202600.000-garage--camera_1.webm",
        "offset_seconds": 1560.0,
        "path": "captures/20261116T202600.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.7,
        "progress_as_of": "2026-11-16T20:20:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:27:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T202700.000-garage--camera_1.webm",
        "offset_seconds": 1620.0,
        "path": "captures/20261116T202700.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.7,
        "progress_as_of": "2026-11-16T20:20:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:28:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T202800.000-garage--camera_1.webm",
        "offset_seconds": 1680.0,
        "path": "captures/20261116T202800.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.7,
        "progress_as_of": "2026-11-16T20:20:00+00:00",
        "source": "apothecary.recordings",
        "stage": "printing",
        "stage_index": 2,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:29:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": 60.0,
        "job": "20261116T200000.000-dev_ttyUSB0",
        "kind": "recording",
        "name": "20261116T202900.000-garage--camera_1.webm",
        "offset_seconds": 1740.0,
        "path": "captures/20261116T202900.000-garage--camera_1.webm",
        "position": "during",
        "progress": 0.99,
        "progress_as_of": "2026-11-16T20:29:00+00:00",
        "source": "apothecary.recordings",
        "stage": "finishing",
        "stage_index": 3,
        "time_basis": "recorded",
        "type": "video/webm"
      },
      {
        "at": "2026-11-16T20:29:30+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
        "job": null,
        "kind": "picture",
        "name": "20261116T202930.000-garage--camera_1.png",
        "offset_seconds": 1770.0,
        "path": "captures/20261116T202930.000-garage--camera_1.png",
        "position": "during",
        "progress": 0.99,
        "progress_as_of": "2026-11-16T20:29:00+00:00",
        "source": "apothecary.pictures",
        "stage": "finishing",
        "stage_index": 3,
        "time_basis": "captured",
        "type": null
      },
      {
        "at": "2026-11-16T20:40:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
        "job": null,
        "kind": "picture",
        "name": "20261116T204000.000-garage--camera_1.png",
        "offset_seconds": 2400.0,
        "path": "captures/20261116T204000.000-garage--camera_1.png",
        "position": "after",
        "progress": null,
        "progress_as_of": null,
        "source": "apothecary.pictures",
        "stage": null,
        "stage_index": null,
        "time_basis": "captured",
        "type": null
      },
      {
        "at": null,
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
        "job": null,
        "kind": "picture",
        "name": "no-time.png",
        "offset_seconds": null,
        "path": "captures/no-time.png",
        "position": "unknown",
        "progress": null,
        "progress_as_of": null,
        "source": "apothecary.pictures",
        "stage": null,
        "stage_index": null,
        "time_basis": null,
        "type": null
      }
    ],
    "format": "alfred.job-timeline/1",
    "job": {
      "events": 0,
      "finished_at": "2026-11-16T20:30:00+00:00",
      "hub_stages": 0,
      "id": "20261116T200000.000-dev_ttyUSB0",
      "kind": "print",
      "machine": "printer_1",
      "outcome": "done",
      "part": "bracket",
      "reads": 7,
      "reason": null,
      "running": false,
      "seconds": 1800.0,
      "site": "garage",
      "stages_known": true,
      "started_at": "2026-11-16T20:00:00+00:00",
      "watched": true
    },
    "notes": [
      "What the record shows of what the hub and its cameras gave alfred: stages as alfred's reads of the hub saw them, pictures by their file times. It says nothing about how the print went.",
      "1 had no time and are placed nowhere.",
      "1 fall before the job and 1 after it, and are not counted in it.",
      "1 of the 27 in the job rest on a file's time, not on when a camera took them."
    ],
    "stages": [
      {
        "basis": "reads",
        "from": "2026-11-16T20:00:00+00:00",
        "reads": 1,
        "seconds": 10.0,
        "stage": "starting",
        "until": "2026-11-16T20:00:10+00:00",
        "unwatched_seconds": 10.0
      },
      {
        "basis": "reads",
        "from": "2026-11-16T20:00:10+00:00",
        "reads": 1,
        "seconds": 170.0,
        "stage": "heating",
        "until": "2026-11-16T20:03:00+00:00",
        "unwatched_seconds": 170.0
      },
      {
        "basis": "reads",
        "from": "2026-11-16T20:03:00+00:00",
        "reads": 3,
        "seconds": 1560.0,
        "stage": "printing",
        "until": "2026-11-16T20:29:00+00:00",
        "unwatched_seconds": 540.0
      },
      {
        "basis": "reads",
        "from": "2026-11-16T20:29:00+00:00",
        "reads": 1,
        "seconds": 60.0,
        "stage": "finishing",
        "until": "2026-11-16T20:30:00+00:00",
        "unwatched_seconds": 60.0
      }
    ],
    "time_basis": {
      "captured": 5,
      "file_modified": 0,
      "filed": 1,
      "recorded": 21
    }
  }
}
