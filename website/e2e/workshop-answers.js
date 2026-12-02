/**
 * What alfred's own routes answer for the recorded job of
 * tests/unit/workshop_world.py (a print of half an hour; pictures before it, in
 * it, after it, with no time and from another site's camera), taken from
 * `GET /workshop`, `GET /workshop/jobs/{id}/timeline` and `.../report?gap_seconds=120`.
 * workshop.spec.js answers the page's reads with it, as no hub runs in this stack.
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
    "stages": [
      {
        "basis": "reads",
        "from": "2026-11-16T20:00:00+00:00",
        "pictures": 0,
        "reads": 1,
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
      "filed": 1
    }
  },
  "state": {
    "configured": true,
    "following": false,
    "hub": "http://127.0.0.1:6283",
    "jobs": [
      {
        "events": 0,
        "finished_at": "2026-11-16T20:30:00+00:00",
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
        "started_at": "2026-11-16T20:00:00+00:00",
        "watched": true
      }
    ],
    "last_error": null,
    "last_event_at": null,
    "last_read_at": null,
    "missed_events": 0,
    "pictures_known": 10,
    "poll_seconds": 10,
    "problem": null,
    "reachable": null,
    "reports": {
      "20261116T200000.000-dev_ttyUSB0": {
        "at": "2026-11-16T20:30:05+00:00",
        "attempts": 1,
        "state": "posted"
      }
    },
    "store_error": null,
    "stored": false,
    "unreadable_events": 0
  },
  "timeline": {
    "counts": {
      "after": 1,
      "before": 1,
      "during": 6,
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
        "time_basis": "captured"
      },
      {
        "at": "2026-11-16T20:02:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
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
        "time_basis": "captured"
      },
      {
        "at": "2026-11-16T20:05:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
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
        "time_basis": "captured"
      },
      {
        "at": "2026-11-16T20:12:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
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
        "time_basis": "captured"
      },
      {
        "at": "2026-11-16T20:15:00+00:00",
        "camera": null,
        "duration": null,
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
        "time_basis": "filed"
      },
      {
        "at": "2026-11-16T20:21:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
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
        "time_basis": "captured"
      },
      {
        "at": "2026-11-16T20:29:30+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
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
        "time_basis": "captured"
      },
      {
        "at": "2026-11-16T20:40:00+00:00",
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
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
        "time_basis": "captured"
      },
      {
        "at": null,
        "camera": {
          "name": "camera_1",
          "site": "garage"
        },
        "duration": null,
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
        "time_basis": null
      }
    ],
    "format": "alfred.job-timeline/1",
    "job": {
      "events": 0,
      "finished_at": "2026-11-16T20:30:00+00:00",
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
      "started_at": "2026-11-16T20:00:00+00:00",
      "watched": true
    },
    "notes": [
      "What the record shows of what the hub and its cameras gave alfred: stages as alfred's reads of the hub saw them, pictures by their file times. It says nothing about how the print went.",
      "1 had no time and are placed nowhere.",
      "1 fall before the job and 1 after it, and are not counted in it.",
      "1 of the 6 in the job rest on a file's time, not on when a camera took them."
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
      "filed": 1
    }
  }
}
