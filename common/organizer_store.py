"""Independent organizer queue, observations, and target-bound delivery receipts."""
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from common.organizer_contract import canonical, digest, envelope, key, timestamp, utcnow, validate_plan, validate_receipt


class OrganizerStore:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS organizer_work (
                identity TEXT PRIMARY KEY, plan TEXT NOT NULL, next_check REAL NOT NULL DEFAULT 0,
                checked_at TEXT, changed_at TEXT, failures INTEGER NOT NULL DEFAULT 0,
                error TEXT, sequence INTEGER NOT NULL DEFAULT 0, digest TEXT);
            CREATE INDEX IF NOT EXISTS organizer_due ON organizer_work(next_check);
            CREATE TABLE IF NOT EXISTS organizer_observations (
                identity TEXT NOT NULL, sequence INTEGER NOT NULL, envelope TEXT NOT NULL,
                PRIMARY KEY(identity,sequence));
            CREATE TABLE IF NOT EXISTS organizer_outbox (
                identity TEXT NOT NULL, sequence INTEGER NOT NULL, status TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0, retry_at REAL NOT NULL DEFAULT 0,
                receipt TEXT, error TEXT, PRIMARY KEY(identity,sequence));
            CREATE TABLE IF NOT EXISTS organizer_targets (destination TEXT PRIMARY KEY, endpoint TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS organizer_cache (
                url TEXT PRIMARY KEY, body TEXT NOT NULL, etag TEXT, modified TEXT, checked_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS organizer_extraction_cache (
                cache_key TEXT PRIMARY KEY, facts TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS organizer_review_proposals (
                identity TEXT NOT NULL, proposal_id TEXT NOT NULL, kind TEXT NOT NULL,
                first_seen_at TEXT NOT NULL, last_checked_at TEXT NOT NULL, body TEXT NOT NULL,
                PRIMARY KEY(identity,proposal_id));
            CREATE TABLE IF NOT EXISTS organizer_review_holds (
                identity TEXT NOT NULL, kind TEXT NOT NULL, source_url TEXT NOT NULL,
                body TEXT NOT NULL, PRIMARY KEY(identity,kind,source_url));
            CREATE TABLE IF NOT EXISTS organizer_leases (name TEXT PRIMARY KEY, token TEXT, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS organizer_domain_backoff (host TEXT PRIMARY KEY, until_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS organizer_refresh_requests (
                identity TEXT NOT NULL, field_key TEXT NOT NULL, requested_at TEXT NOT NULL,
                requested_epoch REAL NOT NULL, attempted_sequence INTEGER, PRIMARY KEY(identity,field_key));
            CREATE TABLE IF NOT EXISTS organizer_poll_cursors (destination TEXT PRIMARY KEY, cursor TEXT);
            CREATE TABLE IF NOT EXISTS organizer_poll_backoff (destination TEXT PRIMARY KEY, retry_at REAL NOT NULL, error TEXT);
        ''')
        columns = {row[1] for row in self.db.execute('PRAGMA table_info(organizer_refresh_requests)')}
        if 'attempted_sequence' not in columns:
            self.db.execute('ALTER TABLE organizer_refresh_requests ADD COLUMN attempted_sequence INTEGER')
        if 'entry_requests' not in columns:
            self.db.execute("ALTER TABLE organizer_refresh_requests ADD COLUMN entry_requests TEXT NOT NULL DEFAULT '[]'")
        self.db.commit()

    def close(self):
        self.db.close()

    @contextmanager
    def lease(self, seconds=180):
        token = str(uuid.uuid4())
        self.db.execute('BEGIN IMMEDIATE')
        try:
            row = self.db.execute("SELECT expires FROM organizer_leases WHERE name='refresh'").fetchone()
            if row and row['expires'] > time.time():
                raise RuntimeError('Organizer run already holds the lease')
            self.db.execute("INSERT OR REPLACE INTO organizer_leases VALUES ('refresh',?,?)", (token, time.time() + seconds))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
        try:
            yield token
        finally:
            with self.db:
                self.db.execute("DELETE FROM organizer_leases WHERE name='refresh' AND token=?", (token,))

    def register(self, plans):
        identities = set()
        for plan in plans:
            validate_plan(plan, allow_disabled=True)
            if key(plan) in identities:
                raise ValueError('Duplicate destination organizer/source identity')
            identities.add(key(plan))
        with self.db:
            for plan in plans:
                old = self.db.execute('SELECT plan FROM organizer_work WHERE identity=?', (key(plan),)).fetchone()
                # A recipe/source/permission change is due immediately. Never reset
                # sequences, receipts, or successful change timestamps.
                changed = old and old['plan'] != canonical(plan)
                self.db.execute('''INSERT INTO organizer_work(identity,plan) VALUES (?,?)
                    ON CONFLICT(identity) DO UPDATE SET plan=excluded.plan,
                    next_check=CASE WHEN ? THEN 0 ELSE organizer_work.next_check END''',
                    (key(plan), canonical(plan), bool(changed)))

    def due(self, *, sport=None, source=None, organizer=None, limit=10, all_items=False):
        # Filter in SQL before LIMIT; sport inventories share one indexed queue.
        clauses, args = [], []
        if not all_items:
            clauses.append('next_check<=?'); args.append(time.time())
        for field, value in (('sport', sport), ('source_id', source), ('organizer_id', organizer)):
            if value:
                clauses.append("json_extract(plan,'$." + field + "')=?"); args.append(value)
        where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
        return list(self.db.execute('SELECT * FROM organizer_work' + where + ' ORDER BY next_check,identity LIMIT ?', (*args, limit)))

    def cache_get(self, url):
        return self.db.execute('SELECT * FROM organizer_cache WHERE url=?', (url,)).fetchone()

    def cache_put(self, url, body, etag=None, modified=None):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO organizer_cache VALUES (?,?,?,?,?)',
                            (url, body, etag, modified, utcnow()))

    def extracted_get(self, cache_key):
        row = self.db.execute('SELECT facts FROM organizer_extraction_cache WHERE cache_key=?', (cache_key,)).fetchone()
        return json.loads(row['facts']) if row else None

    def extracted_put(self, cache_key, facts):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO organizer_extraction_cache VALUES (?,?)', (cache_key, canonical(facts)))

    def retain_proposals(self, plan, proposals, holds=()):
        with self.db:
            for item in proposals:
                self.db.execute('''INSERT INTO organizer_review_proposals VALUES (?,?,?,?,?,?)
                    ON CONFLICT(identity,proposal_id) DO UPDATE SET last_checked_at=excluded.last_checked_at,body=excluded.body''',
                    (key(plan), item['proposal_id'], item['kind'], item['observed_at'], item['observed_at'], canonical(item)))
                self.db.execute('DELETE FROM organizer_review_holds WHERE identity=? AND kind=? AND source_url=?',
                                (key(plan), item['kind'], item['source_url']))
            for item in holds:
                self.db.execute('INSERT OR REPLACE INTO organizer_review_holds VALUES (?,?,?,?)',
                                (key(plan), item['kind'], item['source_url'], canonical(item)))

    def review_proposals(self, *, sport=None, source=None, organizer=None, limit=10):
        if not 1 <= limit <= 200:
            raise ValueError('Review result limit must be between 1 and 200')
        terms, values = [], []
        for column, value in (('sport', sport), ('source_id', source), ('organizer_id', organizer)):
            if value is not None:
                terms.append('json_extract(w.plan,?)=?')
                values.extend(['$.' + column, value])
        where = ' WHERE ' + ' AND '.join(terms) if terms else ''
        rows = self.db.execute('''SELECT p.identity,p.first_seen_at,p.last_checked_at,p.body
            FROM organizer_review_proposals p JOIN organizer_work w ON w.identity=p.identity'''
            + where + ' ORDER BY p.last_checked_at DESC,p.identity,p.proposal_id LIMIT ?', [*values, limit + 1]).fetchall()
        holds = self.db.execute('''SELECT p.identity,p.body FROM organizer_review_holds p
            JOIN organizer_work w ON w.identity=p.identity''' + where
            + ' ORDER BY p.identity,p.kind,p.source_url LIMIT ?', [*values, limit + 1]).fetchall()
        return dict(proposals=[dict(identity=row['identity'], first_seen_at=row['first_seen_at'],
                    last_checked_at=row['last_checked_at'], **json.loads(row['body'])) for row in rows[:limit]],
                    has_more=len(rows) > limit, holds=[dict(identity=row['identity'], **json.loads(row['body'])) for row in holds[:limit]],
                    has_more_holds=len(holds) > limit)

    def checked_without_delivery(self, plan):
        with self.db:
            self.db.execute('UPDATE organizer_work SET checked_at=?,next_check=?,failures=0,error=NULL WHERE identity=?',
                            (utcnow(), time.time() + plan.get('refresh_seconds',365 * 86400), key(plan)))

    def observed(self, plan, facts, *, force=False, observed_at=None):
        identity, now = key(plan), observed_at or utcnow()
        timestamp(now)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            row = self.db.execute('SELECT * FROM organizer_work WHERE identity=?', (identity,)).fetchone()
            changed = row['digest'] != digest(facts)
            requested = any(request['field_key'] in facts for request in self.db.execute(
                'SELECT field_key FROM organizer_refresh_requests WHERE identity=? AND attempted_sequence IS NULL', (identity,)))
            if changed or force or requested:
                sequence = row['sequence'] + 1
                item = envelope(plan, facts, sequence, now)
                self.db.execute('INSERT INTO organizer_observations VALUES (?,?,?)', (identity, sequence, canonical(item)))
                self.db.execute("INSERT INTO organizer_outbox(identity,sequence,status) VALUES (?,?,'pending')", (identity, sequence))
                for field in facts:
                    self.db.execute('UPDATE organizer_refresh_requests SET attempted_sequence=? WHERE identity=? AND field_key=? AND requested_epoch<=?',
                                    (sequence, identity, field, timestamp(now).timestamp()))
            else:
                sequence, item = row['sequence'], None
            self.db.execute('''UPDATE organizer_work SET checked_at=?,changed_at=CASE WHEN ? THEN ? ELSE changed_at END,
                sequence=?,digest=?,next_check=?,failures=0,error=NULL WHERE identity=?''',
                (now, changed, now, sequence, digest(facts), time.time() + plan.get('refresh_seconds', 365 * 86400), identity))
            self.db.commit()
            return item
        except BaseException:
            self.db.rollback()
            raise

    def failed(self, plan, error, delay=0):
        identity = key(plan)
        with self.db:
            row = self.db.execute('SELECT failures FROM organizer_work WHERE identity=?', (identity,)).fetchone()
            failures = row['failures'] + 1
            self.db.execute('UPDATE organizer_work SET failures=?,error=?,next_check=? WHERE identity=?',
                            (failures, str(error)[:400], time.time() + max(delay, min(86400, 60 * 2 ** min(failures, 10))), identity))

    def pending(self, limit=10):
        # Preserve revision order within a source, then source chronology across
        # page mappings. Hash identity order can otherwise deliver a newer About
        # page before an already-queued Contact page for the same organizer.
        # Retained unknown results still block that source's newer revisions;
        # receiver authority and stale checks remain the final decision.
        return list(self.db.execute('''SELECT o.*,r.envelope FROM organizer_outbox o JOIN organizer_observations r
            USING(identity,sequence) WHERE o.status='pending' AND o.retry_at<=?
            AND NOT EXISTS (SELECT 1 FROM organizer_outbox p WHERE p.identity=o.identity
                AND p.sequence<o.sequence AND p.status='pending')
            ORDER BY julianday(json_extract(r.envelope,'$.observed_at')),o.identity,o.sequence LIMIT ?''', (time.time(), limit)))

    def bind(self, destination, endpoint):
        with self.db:
            old = self.db.execute('SELECT endpoint FROM organizer_targets WHERE destination=?', (destination,)).fetchone()
            if old and old['endpoint'] != endpoint:
                raise ValueError('Organizer outbox belongs to another receiver target')
            self.db.execute('INSERT OR IGNORE INTO organizer_targets VALUES (?,?)', (destination, endpoint))

    def receipt(self, row, receipt):
        item = json.loads(row['envelope'])
        validate_receipt(item, receipt)
        requests={request['field_key']:request for request in self.db.execute('SELECT * FROM organizer_refresh_requests WHERE identity=?',(row['identity'],))}
        for field,result in receipt['fields'].items():
            if (field in requests and json.loads(requests[field]['entry_requests']) and result['outcome'] in ('applied','unchanged')
                    and not isinstance(result.get('entries'),dict)):
                raise ValueError('Receipt does not prove pending entry outcomes')
        with self.db:
            self.db.execute("UPDATE organizer_outbox SET status='received',receipt=?,attempts=attempts+1,error=NULL WHERE identity=? AND sequence=?",
                            (canonical(receipt), row['identity'], row['sequence']))
            for field, result in receipt['fields'].items():
                pending=json.loads(requests[field]['entry_requests']) if field in requests else []
                if pending:
                    observed=timestamp(item['observed_at'])
                    outcomes=result.get('entries',{})
                    remaining=[entry for entry in pending if not (outcomes.get(entry['entry_key'],{}).get('outcome') in ('applied','unchanged') and observed>=timestamp(entry['requested_at']))]
                    if remaining:
                        self.db.execute('UPDATE organizer_refresh_requests SET entry_requests=? WHERE identity=? AND field_key=?',
                                        (canonical(remaining),row['identity'],field))
                        continue
                if result['outcome'] in ('applied', 'unchanged'):
                    self.db.execute('DELETE FROM organizer_refresh_requests WHERE identity=? AND field_key=? AND requested_epoch<=?',
                                    (row['identity'], field, timestamp(item['observed_at']).timestamp()))

    def request_refresh(self, destination, sport, request):
        identity = canonical([destination, sport, request['organizer_id'], request['source_id']])
        when = timestamp(request['requested_at']).timestamp()
        row = self.db.execute('SELECT plan FROM organizer_work WHERE identity=?', (identity,)).fetchone()
        if not row:
            return 'review_unknown_plan'
        plan = json.loads(row['plan'])
        supported = {field for page in plan['pages'] for field in page['rules']}
        if plan.get('observation_version') == 2 and any(set(page.get('review_rules', {})) - {'organization_name'} for page in plan['pages']):
            supported.add('profileDetails')
        if request['field_key'] not in supported:
            return 'review_missing_recipe'
        if request['field_key']=='profileDetails' and request.get('entry_requests'):
            kinds={'contacts':'contacts','social_links':'socialLinks','contact_url':'sourceLinks'}
            capabilities={kinds[kind] for page in plan['pages'] for kind in page.get('review_rules',{}) if kind in kinds}
            # The receiver can refresh only an EXISTING unique unnamed Office
            # from two independently authorized methods on the same group page.
            # This does not make scalar recipes capable of refreshing staff.
            office=plan.get('observation_version')==2 and plan['permission'].get('public_contacts') is True and any(
                {'contactEmail','contactPhone'} <= set(page['rules']) and set(page.get('review_rules',{})) - {'organization_name'}
                for page in plan['pages'])
            entries=[entry for entry in request['entry_requests'] if entry['entry_key'].split(':',1)[0] in capabilities
                     or office and entry['entry_key']=='contacts:role:organization%20contact']
            if not entries:
                return 'review_missing_recipe'
            # One organization can map About/social and staff pages separately.
            # Never force a source to acknowledge an entry it cannot extract.
            request={**request,'entry_requests':entries}
        with self.db:
            old = self.db.execute('SELECT requested_epoch,entry_requests FROM organizer_refresh_requests WHERE identity=? AND field_key=?', (identity, request['field_key'])).fetchone()
            if old and old['requested_epoch'] >= when:
                known={(entry['entry_key'],entry['requested_at']) for entry in json.loads(old['entry_requests'])}
                added=[entry for entry in request.get('entry_requests',[]) if (entry['entry_key'],entry['requested_at']) not in known]
                if old['requested_epoch']==when and added:
                    combined=json.loads(old['entry_requests'])+added
                    if len(combined)>500: raise ValueError('Entry requests exceed their bound')
                    self.db.execute('UPDATE organizer_refresh_requests SET entry_requests=?,attempted_sequence=NULL WHERE identity=? AND field_key=?', (canonical(combined),identity,request['field_key']))
                    self.db.execute('UPDATE organizer_work SET next_check=0 WHERE identity=?',(identity,))
                    return 'queued'
                return 'retained'
            self.db.execute('INSERT OR REPLACE INTO organizer_refresh_requests(identity,field_key,requested_at,requested_epoch,entry_requests) VALUES (?,?,?,?,?)',
                            (identity, request['field_key'], request['requested_at'], when, canonical(request.get('entry_requests',[]))))
            self.db.execute('UPDATE organizer_work SET next_check=0 WHERE identity=?', (identity,))
        return 'queued'

    def delivery_failed(self, row, error, delay=60):
        with self.db:
            self.db.execute('UPDATE organizer_outbox SET attempts=attempts+1,error=?,retry_at=? WHERE identity=? AND sequence=?',
                            (str(error)[:400], time.time() + max(60, delay), row['identity'], row['sequence']))

    def policy_hold(self, row, reason):
        with self.db:
            self.db.execute("UPDATE organizer_outbox SET status='policy_hold',error=?,retry_at=? WHERE identity=? AND sequence=?",
                            (reason, time.time() + 300, row['identity'], row['sequence']))

    def policy_holds_due(self, limit=10):
        return list(self.db.execute('''SELECT o.*,r.envelope FROM organizer_outbox o JOIN organizer_observations r
            USING(identity,sequence) WHERE o.status='policy_hold' AND o.retry_at<=? ORDER BY o.retry_at,o.identity,o.sequence LIMIT ?''', (time.time(), limit)))

    def release_policy_hold(self, row):
        with self.db:
            self.db.execute("UPDATE organizer_outbox SET status='pending',retry_at=0,error=NULL WHERE identity=? AND sequence=? AND status='policy_hold'",
                            (row['identity'], row['sequence']))

    def diagnostics(self):
        return dict(organizers=self.db.execute('SELECT count(*) FROM organizer_work').fetchone()[0],
                    failed_checks=self.db.execute('SELECT count(*) FROM organizer_work WHERE error IS NOT NULL').fetchone()[0],
                    observations=self.db.execute('SELECT count(*) FROM organizer_observations').fetchone()[0],
                    refresh_requests=self.db.execute('SELECT count(*) FROM organizer_refresh_requests').fetchone()[0],
                    review_proposals=self.db.execute('SELECT count(*) FROM organizer_review_proposals').fetchone()[0],
                    review_holds=self.db.execute('SELECT count(*) FROM organizer_review_holds').fetchone()[0],
                    field_outcomes=[dict(r) for r in self.db.execute("""SELECT json_extract(f.value,'$.outcome') AS outcome,count(*) AS count
                        FROM organizer_outbox o,json_each(o.receipt,'$.fields') f WHERE o.receipt IS NOT NULL GROUP BY outcome""")],
                    poll_backoff=[dict(r) for r in self.db.execute('SELECT * FROM organizer_poll_backoff')],
                    delivery_states=[dict(r) for r in self.db.execute('SELECT status,count(*) AS count FROM organizer_outbox GROUP BY status')])
