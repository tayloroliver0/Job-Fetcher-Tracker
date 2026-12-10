# Job Fetcher and Application Tracker

A command-line tool that pulls remote job listings into a local database, lets you search them, and keeps track of the ones you apply to.

Oliver Taylor · [GitHub](https://github.com/tayloroliver0) · edX: tayloroliver0
Started as my CS50P final project (submitted 26 September 2026) and extended afterwards. [Video demo](https://youtu.be/uDvNYVL4EAU) of the original version.

## What it does

- Fetches listings from two sources, Remotive and RemoteOK, and stores them in SQLite. Fetching again only adds listings you don't already have.
- Strips the HTML out of job descriptions so they read as plain text in the terminal.
- Searches by category and keyword, and exports any result set to CSV.
- Tracks the jobs you care about: add one to the tracker, set its status, attach notes.

## Run it

Python 3.9 or newer.

```
pip install -r requirements.txt
python project.py
```

The database (`jt.db`) and any CSV exports are created in the folder you run it from. Run the tests with `pytest`.

The menu:

1. **Fetch new listings.** Pulls from both sources, reports how many were new, and offers a retry if a source failed.
2. **Browse jobs.** Asks for a category and a keyword; leave either blank to skip it. The keyword is matched against every text column. Results can be saved to CSV.
3. **Application tracker.** Enter a job ID, then add it to the tracker, set a status, or add a note. Status is free text, so use whatever words you like.
4. **Exit.**

## How it's put together

Everything lives in `project.py`.

| Part | Job |
|---|---|
| `fetch_jobs`, `fetch_remoteok_jobs` | One function per source. They fetch and nothing else. |
| `normfetch_jobs` | Maps both sources onto one shared shape and returns the jobs plus a list of any sources that failed, so one source being down doesn't lose the other. |
| `clean_description` | Turns HTML descriptions into plain text. |
| `Pipeline` | The database layer: `store_jobs`, `list_jobs`, `add_application`, `adj_status`, `add_note`. |
| `Job` | A listing, with a readable `__str__` and a tuple form for CSV export. |
| `export_shortlist` | Writes a list of jobs to CSV. |

Two tables: `Jobs` holds listings, and `Applications` holds status and notes, linked to a job by its ID. Foreign keys are on, so you can't track a job that isn't in `Jobs`.

## Decisions

**SQLite instead of a flat file.** I needed the data to persist, but also to filter it and update single rows later. A flat file would have meant reading everything and writing my own logic for each operation. SQLite does that already.

**Two tables instead of one.** I first considered putting status and notes on the jobs table. Every job you never apply to would then carry empty columns that mean nothing for it, so tracking got its own table.

**`clean_description` takes the jobs as an argument.** It originally called `fetch_jobs()` itself, which meant every test made a real network request. Passing the jobs in means a test controls exactly what the function sees.

**One normalising step for all sources.** RemoteOK and Remotive describe jobs differently. Mapping both onto one shape in `normfetch_jobs` keeps the database and the menu from caring where a listing came from, and adding a third source means writing one fetcher and one mapping.

**What I cut.** My first design had a scorer for job fit and a log of every status change. I dropped both: overwriting a status is fine for this, and scoring wasn't needed for a first version.

## What changed after the course

- **A bug I found while writing tests.** Remotive and RemoteOK number their jobs separately, so the same ID can belong to two different jobs, and the second was silently thrown away by the duplicate check. RemoteOK jobs are now stored with a negative ID, so the two sources can't collide. `test_same_id_from_both_sources_keeps_both_jobs` fails on the old code.
- Fetching now prints how many listings were new.
- Updating the status of a job that isn't in your tracker used to say the job didn't exist at all. It now says it isn't in your tracker.
- RemoteOK listings with missing optional fields (salary, location, description) no longer crash the fetch.
- The `Pipeline` methods, the RemoteOK mapping and the menu loop now have tests. There are 39 in total, run against throwaway databases so your own data is never touched.
- The requirements file is spelled correctly, so the install command above works.

## Known limits

- RemoteOK listings have no category or job type, so a category filter only returns Remotive jobs. A keyword search covers both.
- Listings are never removed. A job that has closed stays in your database until you delete `jt.db`.
- If you used the earlier version, RemoteOK jobs you stored before the fix have positive IDs and will appear again with negative ones on the next fetch. Delete `jt.db` for a clean start if you haven't tracked anything yet.
- No way to delete a tracked job or clear a status.
- Tested against mocked responses, not live in CI, so a change to either site's API will show up as a failed fetch rather than a failed test.

## Data sources

Listings come from [Remotive](https://remotive.com) and [RemoteOK](https://remoteok.com). Both ask for attribution and fair use, and Remotive asks that its jobs not be passed on to other job sites and not be requested more often than needed. This is a personal tool: fetch once or twice a day, not on a loop, and read each site's terms before building on it.
