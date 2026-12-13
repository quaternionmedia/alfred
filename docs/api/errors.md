# Refusals
A request alfred refuses answers with an HTTP status and a JSON body. When alfred's own code refused it, the body says why twice:

``` json title="POST /project/{id}/captions/transcribe, with no audio engine"
{
  "detail": "No audio engine is configured: set ALFRED_AUDIO_ENGINE_URL to its address (docs/captions.md says how to run one).",
  "code": "audio_engine_missing"
}
```

`detail` is a sentence for a person; the editor shows it as it is. `code` is for a program: what the refusal means, in a word that stays the same when the sentence is reworded. Switch on `code`, never on the wording: the two 503s a transcription can meet differ only in it. Each code has one status, so the code says everything the status does.

| Code | Status | Means | Answered by |
|---|---|---|---|
| `invalid_id` | 422 | the id in the path is not an id -- not an ObjectId's 24 hex digits -- refused before anything is looked up | every project, captions and render route that takes an id |
| `not_found` | 404 | no such project or render, or not yours: alfred does not say which; or no such file in the media library, which a timeline playing remote media names | every project, captions and render route that takes an id; `GET /media/{name}/audio`, `GET /media/{name}/motion`, `GET /project/{id}/sound`, `GET /project/{id}/motion`, `GET /media/{name}/scenes`, `GET /project/{id}/scenes` |
| `project_too_large` | 413 | the project's document, with what was sent, would be larger than the database holds; `detail` names the size, in the database's words | `PUT /project/{id}/captions`, `PUT /project/{id}/cues` |
| `project_changed` | 409 | the project was saved since the copy being saved was read: its `revision` is no longer the one the save names. Nothing is written; the same save without `revision` overwrites | `PUT /project/{id}/timeline`, `PUT /project/{id}/captions` |
| `caption_file_unreadable` | 422 | the subtitle file cannot be read; `detail` names the line | `POST /project/{id}/captions/import` |
| `audio_engine_missing` | 503 | no audio engine alfred can ask: none is configured, or a setting or this build cannot reach one; `detail` is the reason `GET /health` gives as `audio_engine.detail`. Asked for an analysis, also an engine whose contract offers none | `POST /project/{id}/captions/transcribe`, `GET /media/{name}/audio`, `POST /project/{id}/captions/speakers` |
| `timeline_empty` | 422 | the project has no saved timeline to transcribe, hear or measure | `POST /project/{id}/captions/transcribe`, `GET /project/{id}/sound`, `GET /project/{id}/motion`, `POST /project/{id}/captions/speakers`, `GET /project/{id}/scenes` |
| `timeline_unplayable` | 422 | the saved timeline cannot be played; `detail` names the clip | `POST /project/{id}/captions/transcribe`, `POST /project/{id}/captions/speakers` |
| `timeline_silent` | 422 | nothing in the timeline can make a sound: no video or audio clips | `POST /project/{id}/captions/transcribe`, `GET /project/{id}/sound`, `POST /project/{id}/captions/speakers` |
| `transcription_running` | 409 | a transcription of this project is under way; `GET /project/{id}/captions` follows it | `POST /project/{id}/captions/transcribe` |
| `transcription_not_queued` | 503 | the broker would not take the job; the project's job is recorded `failed` with the reason | `POST /project/{id}/captions/transcribe` |
| `encoder_options_refused` | 422 | `ffmpeg_params` or `bitrate` was sent: a render chooses a `quality` instead | `POST /render` |
| `frame_size_out_of_range` | 422 | a `width` or `height` outside 16 to 7680 pixels | `POST /render` |
| `fps_out_of_range` | 422 | an `fps` outside 1 to 120 | `POST /render` |
| `unknown_quality` | 422 | a `quality` that is not one of the presets | `POST /render` |
| `edl_refused` | 422 | a clip this server will not render: media outside the library, a template it does not offer, a type it does not know; `detail` names the clip | `POST /render`, `POST /render/rerender/{id}`, `POST /preview/` |
| `render_not_queued` | 503 | the broker would not take the render; the render is recorded `failed` with the reason, which `GET /render/{id}/status` gives as `error`, and `POST /render/rerender/{id}` queues it again | `POST /render`, `POST /render/rerender/{id}` |
| `render_not_finished` | 409 | the render has no finished file yet | `POST /render/{id}/deliver`, `GET /render/{id}/download` |
| `destination_unknown` | 502 | no destination has that name; `detail` lists those that do | `POST /render/{id}/deliver` |
| `delivery_failed` | 502 | the destination would not take the render; asking again may deliver it | `POST /render/{id}/deliver` |
| `delivered_without_link` | 502 | the render was uploaded to the bucket, and recorded so, but no link to it could be signed | `POST /render/{id}/deliver` |
| `cloud_link_unavailable` | 502 | no link to the render's copy in the cloud bucket can be signed: always, on a server with no cloud account | `GET /render/{id}` |
| `unknown_feature` | 422 | a `features` name that is not one of `tempo`, `beats`, `onsets`, `loudness`, `silences` and `peaks` | `GET /media/{name}/audio` |
| `media_name_refused` | 422 | the upload's name is not one the library can hold: one file name with a media extension | `POST /media` |
| `media_exists` | 409 | a file of that name is in the library already, and `replace=true` was not sent | `POST /media` |
| `media_too_large` | 413 | the upload is larger than the limit, which `detail` names | `POST /media` |
| `media_silent` | 422 | the file is an image, or a video with no sound track: nothing to analyse | `GET /media/{name}/audio`, `GET /project/{id}/sound` |
| `unknown_operation` | 422 | a recipe's step names an operation the recipes do not have; `detail` names the step and lists the operations | `POST /recipes`, `POST /recipes/check`, `PUT /recipes/{id}` |
| `recipe_refused` | 422 | a recipe that cannot run: a parameter out of its range or of the wrong kind, a field read that is not declared, a name that is not a word; `detail` names the step and the rule | `POST /recipes`, `POST /recipes/check`, `PUT /recipes/{id}` |
| `unknown_recipe` | 404 | no recipe of that name or id, or not yours: the built-in recipes are read by name, and `detail` lists them | `GET /recipes/{id}`, `PUT /recipes/{id}`, `DELETE /recipes/{id}`, `POST /project/{id}/drafts` |
| `no_words` | 422 | the project has no words to cut by, to read, or to name: transcribe its timeline first | `POST /project/{id}/drafts`, `GET /project/{id}/conversation`, `POST /project/{id}/captions/speakers` |
| `drafts_running` | 409 | recipes are running over this project; `GET /project/{id}/drafts` follows the job | `POST /project/{id}/drafts` |
| `drafts_not_queued` | 503 | the broker would not take the run; the project's job is recorded `failed` with the reason | `POST /project/{id}/drafts` |
| `not_a_draft` | 422 | an id named is not one of this project's drafts of yours, so nothing was dropped; or is not a dropped draft this project can make again | `DELETE /project/{id}/drafts`, `POST /project/{id}/drafts/{draft}` |
| `language_engine_missing` | 503 | no language engine alfred can ask: none is configured, or the address is not one; `detail` is the reason `GET /health` gives as `language_engine.detail` | `GET /project/{id}/conversation`, `POST /project/{id}/conversation` |
| `language_engine_failed` | 502 | the language engine could not be reached, broke, or answered something that is not an answer; asking again may work | `GET /project/{id}/conversation`, `POST /project/{id}/conversation` |
| `no_picture` | 422 | the file is an image or an audio file, which has no moving picture to measure; or the saved timeline has no video clip | `GET /media/{name}/motion`, `GET /project/{id}/motion`, `GET /media/{name}/scenes`, `GET /project/{id}/scenes` |
| `picture_unreadable` | 422 | ffmpeg could not read the file's picture; `detail` ends with what it said | `GET /media/{name}/motion`, `GET /project/{id}/motion`, `GET /media/{name}/scenes`, `GET /project/{id}/scenes` |
| `audio_engine_refused` | 422 | the audio engine would not take the file -- no sound in it, a type it does not read, too large; `detail` is the engine's reason | `GET /media/{name}/audio`, `POST /project/{id}/captions/speakers` |
| `audio_engine_failed` | 502 | the audio engine could not be reached, broke, or answered something that is not an answer; asking again may work | `GET /media/{name}/audio`, `POST /project/{id}/captions/speakers` |
| `previews_busy` | 503 | the server is drawing as many previews as it will (`ALFRED_PREVIEW_CONCURRENCY`), and none came free within `ALFRED_PREVIEW_WAIT` seconds; ask again after the seconds the `Retry-After` header gives | `POST /preview/`, `GET /preview/template/{name}` |
| `mail_not_configured` | 503 | the server has no mail set up (`EMAIL_SERVER`, `EMAIL_USERNAME` and `EMAIL_SENDTO`), so nothing was made or queued | `POST /render/{id}/report`, `POST /invoice` |
| `mail_not_queued` | 503 | the broker would not take the mail; nothing will be sent, and asking again later may queue it | `POST /render/{id}/report`, `POST /invoice` |

`tests/unit/test_refusal_codes.py` holds this table to alfred's code: every code alfred has is here with its status, and a request through the API gets each one, with its sentence.

## What carries no code
- **A request FastAPI refuses** before a route runs (a body or parameter that does not fit the route's model) answers 422 with a list of `{loc, msg, type}` as its `detail`, which already says where and what.
- **No session**: 401, `{"detail": "Unauthorized"}`. **Not a superuser**, on a route only superusers may use, such as `POST /invoice`: 403, `{"detail": "Forbidden"}`.
- **Signing in and accounts** (`/auth/...`, `/users/...`): fastapi-users answers its own codes as the `detail` itself, such as `LOGIN_BAD_CREDENTIALS`.
- **A route alfred does not have**: FastAPI's 404, `{"detail": "Not Found"}`, which a client tells from `not_found` by the code it lacks. A `POST`, `PUT` or `DELETE` to such a path answers 405 instead, because the website is mounted at `/` and serves only reads.
- **The routes not covered yet** answer `detail` alone:
    - the media library (`GET /media`, `/videos`), though how a file sounds is covered;
    - a preview's own refusals (a timeline or template it cannot draw, a template it does not offer, a frame cleaned up), though a busy server's `previews_busy` and the timeline check's `edl_refused` are covered;
    - demo media;
    - a signed link's refusal on the file routes.

A client that must work with an alfred older than codes reads `detail`; one that finds a `code` switches on it.
