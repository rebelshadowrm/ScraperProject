# Independent acquisition and outputs

Pipeline: UI -> provider acquisition -> durable event storage -> output adapters.
Sport and output channel are independent. Baseball supports Excel and a website
outbox; softball currently supports the website adapter. Future sports require
explicit identity, validation, source evidence and destination registration.

`events.json` stores source data and legacy Excel state. Scheduled softball uses
`Delivery/softball/events.json` to avoid adopting old baseball state. Website
revisions and per-destination acknowledgements live in SQLite. Do not infer
website success from legacy `processed` or `export_status` flags. Excel commits
record `excel_delivered_revision`; expired/filtered legacy entries may also have
`processed=true` without an exported row.

Website stores use WAL and synchronous FULL. Back up through SQLite's backup API,
or stop all writers before copying database/WAL/SHM together. Payload revisions,
increasing sequences and idempotency keys survive retries. `event_revisions`
retains canonical versions observed by the website store. Existing stores can
backfill their latest version only; older overwritten history is unavailable.
Restoring older source content creates a new sequence, not a reused old receipt.
The acquisition JSON ledger still uses atomic replacement and rolling backups;
it is not a complete temporal source database.

POST one schema-version-1 envelope to `/api/acquisition/events` with a dedicated
environment-held bearer and matching `Idempotency-Key`. Only HTTP 200 with
`status=committed` and exact destination, event_id, revision, integer sequence and
idempotency_key acknowledges delivery. Native batch HTTP 202 is another protocol.
Timeouts/malformed receipts remain unknown; 4xx/5xx fail. Replay retains the same
key. A content update gets a new sequence even if its digest appeared previously.

Acquisition success is not website delivery or public publication. Receiver
staging and moderation retain their own statuses. Source absence is not deletion.
Explicit deletion/expiry can withdraw previously staged records. Keep one stable
outbox for one receiver target. Before migrating from a test outbox, preserve its
sequences, desired/delivered versions and receipt history through a SQLite backup;
never start sequence 1 over an already-populated receiver.
