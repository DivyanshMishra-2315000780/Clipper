"""Local-only PostgreSQL and provider fault injection. No live credentials or network."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, time
from hashlib import sha256
import json
import os
from threading import Barrier, Event, Lock
from time import monotonic, sleep
from uuid import uuid4

import pytest

if not os.getenv("CLIPPER_TEST_PG_BIN"):
    pytest.skip("Enable disposable PostgreSQL", allow_module_level=True)

from cryptography.fernet import Fernet
import httpx

from backend.delivery import ledger as db
from backend.delivery.grants import Google, SCOPES, Vault, disconnect, revoke_local
from backend.delivery.policy import Metadata, Rights, Rules, week
from backend.delivery.workers import Worker, SafeRetry, LostLease


class Crash(BaseException):
    pass


class Simulator:
    def __init__(self):
        self.accepted = {}
        self.errors = []
        self.calls = []
        self.lock = Lock()
        self.before = lambda *args: None
        self.after = lambda *args: None

    def check(self, row, token):
        if token != "test-" + row["external_id"]:
            self.errors.append("wrong credential")
            raise AssertionError()

    def upload(self, row, token, link, save):
        self.check(row, token)
        channel = row["external_id"]
        jid = row["id"]
        start = monotonic()
        stamp = datetime.now(UTC)
        if stamp < row["due_at"]:
            self.errors.append("early")
        self.calls.append((channel, jid, start, (stamp - row["due_at"]).total_seconds()))
        self.before(channel, jid)
        save("test-session-" + str(jid), 5)
        with self.lock:
            if jid in self.accepted:
                self.errors.append("duplicate")
            self.accepted[jid] = (str(jid), monotonic())
        self.after(channel, jid)
        return str(jid)

    def status(self, row, token, remote):
        self.check(row, token)
        return dict(channel=row["external_id"], id=remote, processed=True, privacy="private")

    def lookup(self, row, token, link):
        self.check(row, token)
        assert link == "test-session-" + str(row["id"])
        return self.accepted[row["id"]][0]


class Studio(Worker):
    def __init__(self, engine):
        vault = Vault(Fernet.generate_key())

        def refresh(req):
            return httpx.Response(400, json={"error": "invalid_grant"})

        super().__init__(
            engine,
            uuid4(),
            Google("https://studio.test", "local", "fixture", vault, httpx.MockTransport(refresh)),
            Simulator(),
        )
        self.accounts = {}
        self.grants = {}
        self.actor = None

    def seed(self, actor):
        self.actor = actor
        with self.tx() as c:
            db.execute(
                c, "INSERT INTO workspaces(id,name,stopped) VALUES(:w,'fixture',false)", w=self.workspace
            )
            for name in "ABC":
                tokens = dict(access="test-" + name, refresh="refresh-" + name)
                aid = self.credentials.attach(
                    c, self.workspace, actor, None, ((name, name, None), tokens, 3600, list(SCOPES))
                )
                self.accounts[name] = aid
                self.grants[name] = db.one(
                    c, "UPDATE accounts SET paused=false WHERE id=:a RETURNING grant_id", a=aid
                )["grant_id"]

    def batch(self, names="ABC", delay=0):
        result = {}
        with self.tx() as c:
            now = db.clock(c)
            for name in names:
                source = str(uuid4())
                asset = db.register_asset(
                    c,
                    self.workspace,
                    source,
                    sha256(source.encode()).hexdigest(),
                    10,
                    Metadata(
                        title="Drill",
                        description="",
                        creator="fixture",
                        seconds=30,
                        language="en",
                        style="test",
                        niche="fixture",
                        score=95,
                        made_for_kids=False,
                        synthetic=True,
                    ),
                    Rights(
                        owner="test",
                        evidence="fixture",
                        commercial=True,
                        derivatives=True,
                        territory="worldwide",
                        modifications=["test"],
                        platforms=["youtube"],
                        expires=now + timedelta(days=1),
                    ),
                    ready=True,
                    qc=True,
                )
                jid = db.schedule(
                    c, self.workspace, self.accounts[name], asset, now + timedelta(seconds=delay), source
                )
                db.change(c, jid, "approve", self.actor)
                result[name] = jid
        return result

    def state(self, jid):
        with self.tx() as c:
            return db.detail(c, jid)["status"]

    def parallel(self, count=3):
        with ThreadPoolExecutor(max_workers=count) as pool:
            return list(pool.map(lambda _: self.once(), range(count)))


@pytest.fixture
def studio(postgres, fleet):
    s = Studio(fleet)
    with postgres.begin() as c:
        actor = db.one(c, "INSERT INTO users(issuer,subject) VALUES('test',:s) RETURNING id", s=str(uuid4()))[
            "id"
        ]
    s.seed(actor)
    yield s
    assert not s.provider.errors


def simultaneous(s, delay=0):
    barrier = Barrier(3, timeout=5)
    gate = Event()

    def wait(channel, jid):
        barrier.wait()
        if channel == "A":
            if delay:
                sleep(delay)
            else:
                assert gate.wait(5)
        else:
            gate.set()

    s.provider.before = wait
    jobs = s.batch()
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = [pool.submit(s.once) for _ in range(3)]
        if delay:
            limit = monotonic() + 30
            while monotonic() < limit and not all(s.state(jobs[n]) == "confirmed" for n in "BC"):
                sleep(0.05)
            assert s.state(jobs["A"]) == "transferring"
            assert all(s.state(jobs[n]) == "confirmed" for n in "BC")
        assert {t.result(timeout=delay + 15) for t in tasks} == set(jobs.values())
    starts = [t[2] for t in s.provider.calls]
    ends = {name: s.provider.accepted[jid][1] for name, jid in jobs.items()}
    assert max(starts) < min(ends.values())
    assert max(starts) - min(starts) < 5
    assert all(s.state(j) == "confirmed" for j in jobs.values())
    assert not s.provider.errors
    return dict(
        skew_ms=(max(starts) - min(starts)) * 1000,
        overlap_ms=(min(ends.values()) - max(starts)) * 1000,
        delay_ms=max(t[3] for t in s.provider.calls) * 1000,
        elapsed={k: v - min(starts) for k, v in ends.items()},
    )


def test_parallel(studio):
    simultaneous(studio)


def test_100_trials_and_stall(fleet, postgres, tmp_path):
    if os.getenv("CLIPPER_BENCHMARK") != "1":
        pytest.skip("Set CLIPPER_BENCHMARK=1 for the measured 90 second stall and 100 trials")
    import psutil

    with postgres.begin() as c:
        actor = db.one(
            c, "INSERT INTO users(issuer,subject) VALUES('benchmark',:s) RETURNING id", s=str(uuid4())
        )["id"]

    def trial(delay):
        s = Studio(fleet)
        s.seed(actor)
        timing = simultaneous(s, delay)
        with s.tx() as c:
            stats = db.one(
                c,
                """SELECT sum(attempt-1) AS retries,count(*) AS confirmed,
                count(DISTINCT target) AS distinct_targets FROM workflow_jobs
                WHERE status='confirmed' AND kind='publish'""",
            )
            assert tuple(stats.values()) == (0, 3, 3)
        return dict(timing, **stats)

    proc = psutil.Process()
    psutil.cpu_percent()
    start = monotonic()
    trials = []
    for _ in range(100):
        sample = trial(0)
        sample.update(cpu=psutil.cpu_percent(), rss_mb=proc.memory_info().rss / 2**20)
        trials.append(sample)
    duration = monotonic() - start
    with postgres.begin() as c:
        metrics = dict(
            db.one(
                c,
                """SELECT numbackends,xact_commit,xact_rollback,blks_read,blks_hit,
            pg_database_size(current_database()) AS bytes FROM pg_stat_database WHERE datname=current_database()""",
            )
        )
    stall = trial(90)
    assert stall["elapsed"]["A"] >= 90
    evidence = dict(trials=trials, seconds=duration, stall=stall, database=metrics)
    path = tmp_path / "overlap.json"
    path.write_text(json.dumps(evidence), encoding="utf8")
    print(
        "Evidence",
        path,
        "seconds",
        duration,
        "max start skew",
        max(t["skew_ms"] for t in trials),
        "stall",
        stall,
    )


@pytest.mark.parametrize(
    "failure", ["expired", "revoked", "rate", "lost", "crash", "cancel", "rights", "stop"]
)
def test_faults(studio, failure):
    s = studio
    jobs = s.batch()
    target = "B" if failure == "rate" else "A"
    jid = jobs[target]
    if failure in {"expired", "revoked", "rights", "cancel"}:
        with s.tx() as c:
            if failure == "expired":
                db.execute(c, "UPDATE oauth_grants SET expires_at=now() WHERE id=:g", g=s.grants[target])
            elif failure == "revoked":
                revoke_local(c, s.grants[target])
            elif failure == "rights":
                db.execute(
                    c,
                    "UPDATE distribution_assets SET expires_at=now() WHERE id=:a",
                    a=db.detail(c, jid)["asset_id"],
                )
            else:
                db.change(c, jid, "cancel")
    if failure == "rate":

        def before(name, _):
            if name == "B":
                raise SafeRetry(120)

        s.provider.before = before
    if failure in {"crash", "lost"}:

        def after(name, _):
            if name == "A":
                raise Crash() if failure == "crash" else TimeoutError()

        s.provider.after = after
    if failure == "stop":
        barrier = Barrier(3, timeout=5)

        def before_stop(*_):
            barrier.wait()
            with s.tx() as c:
                db.execute(c, "UPDATE workspaces SET stopped=true")

        s.provider.before = before_stop
    if failure == "crash":
        with pytest.raises(Crash):
            s.parallel()
        with s.tx() as c:
            db.execute(c, "UPDATE workflow_jobs SET lease_until=now()-interval '1 second' WHERE id=:j", j=jid)
            start = monotonic()
            assert db.recover(c, "publish") == 1
            print("Recovery ms after lease expiry", (monotonic() - start) * 1000)
    else:
        s.parallel()
    if failure == "stop":
        assert not s.provider.accepted and not s.take()
        assert all(s.state(j) == "unknown" for j in jobs.values())
        return
    for channel in set("ABC") - {target}:
        assert s.state(jobs[channel]) == "confirmed"
    if failure in {"lost", "crash"}:
        assert s.state(jid) == "unknown"
        assert s.once() is None
        s.reconcile(jid)
        assert s.state(jid) == "confirmed" and len(s.provider.calls) == 3
    elif failure == "rate":
        with s.tx() as c:
            row = db.detail(c, jid)
            assert row["status"] == "retry_wait" and row["run_at"] - db.clock(c) > timedelta(seconds=115)
        assert not s.take()
    elif failure == "expired":
        with s.tx() as c:
            assert db.one(c, "SELECT count(*) AS n FROM accounts WHERE paused")["n"] == 1
        assert s.state(jid) == "held"
    elif failure == "cancel":
        assert s.state(jid) == "cancelled"
    elif failure == "rights":
        assert s.state(jid) == "held"
    assert jid not in s.provider.accepted or failure in {"lost", "crash"}


def test_exactly_one_claim_and_stale_fence(studio):
    s = studio
    jid = s.batch("A")["A"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        jobs = [j for j in pool.map(lambda _: s.take(), range(8)) if j]
    assert len(jobs) == 1
    with s.tx() as c:
        db.execute(c, "UPDATE workflow_jobs SET lease_until=now()-interval '1 second' WHERE id=:j", j=jid)
    fresh = s.take()
    assert fresh["fence"] > jobs[0]["fence"]
    with pytest.raises(LostLease), s.tx() as c:
        db.heartbeat(c, jobs[0])
    s.execute_job(fresh)
    assert len(s.provider.calls) == 1 and s.state(jid) == "confirmed"


def test_restart_future_cancel_and_pause(studio):
    s = studio
    jobs = s.batch(delay=180)
    with s.tx() as c:
        db.execute(c, "UPDATE accounts SET paused=true WHERE id=:a", a=s.accounts["A"])
        db.change(c, jobs["B"], "cancel")
    s.engine.dispose()
    restarted = Worker(s.engine, s.workspace, s.credentials, s.provider)
    assert restarted.once() is None
    with s.tx() as c:
        assert db.detail(c, jobs["A"])["paused"]
        assert db.detail(c, jobs["B"])["status"] == "cancelled"
        assert db.detail(c, jobs["C"])["status"] == "scheduled"
        db.change(c, jobs["C"], "reschedule", due=db.clock(c))
        db.change(c, jobs["C"], "approve", s.actor)
    claimed = restarted.take()
    with s.tx() as c:
        db.change(c, jobs["C"], "cancel")
    restarted.execute_job(claimed)
    assert not s.provider.calls


def test_quota_and_late_slots(studio):
    s = studio
    jobs = s.batch()
    with s.tx() as c:
        db.execute(c, "UPDATE provider_capacity SET ceiling=used+1")
    try:
        s.parallel()
        assert len(s.provider.accepted) == 1
    finally:
        with s.tx() as c:
            db.execute(c, "UPDATE provider_capacity SET ceiling=100000")
    with s.tx() as c:
        db.execute(c, "UPDATE workflow_jobs SET due_at=now()-interval '16 minutes' WHERE status='scheduled'")
    s.parallel()
    assert sum(s.state(j) == "held" for j in jobs.values()) == 2


def test_dst_and_quiet_windows():
    slots = Rules(slots=[time(1, 30), time(2, 30)])
    spring = list(week(datetime(2026, 3, 8, 5, tzinfo=UTC), "America/New_York", slots))
    assert len(spring) == 13 and spring[0].hour == 6
    autumn = list(week(datetime(2026, 11, 1, 4, tzinfo=UTC), "America/New_York", slots))
    assert len(autumn) == 14 and autumn[0].hour == 5
    assert not list(
        week(datetime.now(UTC), "Asia/Kolkata", Rules(slots=[time(2)], quiet=(time(22), time(6))))
    )


def test_media_parallel(studio, tmp_path):
    from backend.utils.ffmpeg_helper import run_ffmpeg

    s = studio
    with s.tx() as c:
        first = db.enqueue(c, s.workspace, "render", uuid4(), "frame", db.clock(c))
        db.enqueue(c, s.workspace, "render", uuid4(), "child", db.clock(c), parents=[first])
    ready = Event()

    def render(job, progress):
        progress(10)
        ready.set()
        run_ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=1280x720:rate=30:duration=6",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                str(tmp_path / "parallel.mp4"),
            ]
        )
        progress(95)

    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(s.once, "render", render)
        assert ready.wait(5) and not s.take("render")
        result = simultaneous(s)
        assert not task.done()
        assert task.result(timeout=90) == first
        assert (tmp_path / "parallel.mp4").stat().st_size > 0
        print("Parallel render", result)
    assert s.take("render")["idem"] == "child"


def test_resume_protocol(studio, tmp_path):
    from backend.delivery.youtube import YouTube

    data = b"a" * 262144 + b"trailer"
    s = studio
    jid = s.batch("A")["A"]
    folder = tmp_path / str(s.workspace)
    folder.mkdir()
    fingerprint = sha256(data).hexdigest()
    (folder / fingerprint).write_bytes(data)
    with s.tx() as c:
        db.execute(
            c, "UPDATE distribution_assets SET size_bytes=:n,fingerprint=:f", n=len(data), f=fingerprint
        )
        db.change(c, jid, "approve", s.actor)
    url = "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=private"
    calls = []

    def responder(req):
        assert req.headers["authorization"] == "Bearer test-A"
        calls.append(req.method)
        if req.method == "POST":
            assert json.loads(req.content)["status"]["privacyStatus"] == "private"
            return httpx.Response(200, headers={"Location": url})
        if req.method == "GET":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "0002",
                            "snippet": {"channelId": "A"},
                            "processingDetails": {"processingStatus": "succeeded"},
                            "status": {"privacyStatus": "private", "uploadStatus": "processed"},
                        }
                    ]
                },
            )
        assert str(req.url) == url
        if req.headers["Content-Range"].startswith("bytes 0-"):
            return httpx.Response(308, headers={"Range": "bytes=0-262143", "Retry-After": "22"})
        if req.headers["Content-Range"].startswith("bytes */"):
            return httpx.Response(308, headers={"Range": "bytes=0-262143"})
        assert req.content == b"trailer"
        return httpx.Response(201, json={"id": "0002"})

    s.provider_upload = YouTube(tmp_path, httpx.MockTransport(responder), 262144)
    worker = Worker(s.engine, s.workspace, s.credentials, s.provider_upload)
    worker.once()
    assert s.state(jid) == "retry_wait"
    with s.tx() as c:
        row = db.detail(c, jid)
        assert row["committed_bytes"] == 262144 and b"upload_id" not in row["session_ref"]
        db.execute(c, "UPDATE accounts SET blocked_until=NULL")
        db.execute(c, "UPDATE workflow_jobs SET run_at=now()")
    worker.once()
    assert calls == ["POST", "PUT", "PUT", "PUT", "GET"]
    assert s.state(jid) == "confirmed"


def test_shared_grant_and_policy(studio):
    s = studio
    with s.tx() as c:
        for provider in ("instagram", "facebook", "tiktok", "snapchat"):
            for i in range(3):
                db.execute(
                    c,
                    """INSERT INTO accounts(workspace_id,provider,external_id,label,timezone)
                    VALUES(:w,:p,:x,'test','Asia/Kolkata')""",
                    w=s.workspace,
                    p=provider,
                    x=str(i),
                )
        assert db.one(c, "SELECT count(*) AS total FROM accounts")["total"] == 15
        db.execute(c, "UPDATE accounts SET grant_id=:g WHERE id=:a", g=s.grants["A"], a=s.accounts["B"])
        disconnect(c, s.accounts["A"])
        assert (
            db.one(c, "SELECT revoked_at FROM oauth_grants WHERE id=:g", g=s.grants["A"])["revoked_at"]
            is None
        )
        assert db.one(c, "SELECT state FROM accounts WHERE id=:a", a=s.accounts["B"])["state"] == "connected"
    with pytest.raises(ValueError):
        Rules(mode="policy")
    jid = s.batch("C")["C"]
    with s.tx() as c:
        row = db.detail(c, jid)
        _, issues = db.route(c, s.accounts["B"], row["asset_id"], row["due_at"])
        assert "Duplicate content fingerprint across destinations" in issues
        db.execute(c, "UPDATE accounts SET rule_version=rule_version+1 WHERE id=:a", a=s.accounts["C"])
    s.once()
    assert s.state(jid) == "held" and not s.provider.calls


def test_workspace_oauth_controls(studio, postgres, identity, operator, tmp_path):
    from fastapi.testclient import TestClient
    from urllib.parse import parse_qs, urlsplit
    from backend.tenant.api import create_app
    from test_login import Provider, start, ORIGIN

    s = studio
    login = Provider(ORIGIN)
    with postgres.begin() as c:
        actor = db.one(
            c,
            "INSERT INTO users(issuer,subject) VALUES(:i,:u) RETURNING id",
            i=login.config.issuer,
            u=login.subject,
        )["id"]
        db.execute(
            c,
            "INSERT INTO memberships(workspace_id,user_id,role) VALUES(:w,:u,'owner')",
            w=s.workspace,
            u=actor,
        )
    channel = ["D"]

    def google(req):
        if req.method == "POST":
            fields = parse_qs(req.content.decode())
            assert fields["code_verifier"] and fields["redirect_uri"] == [
                ORIGIN + "/connections/youtube/callback"
            ]
            return httpx.Response(
                200,
                json=dict(
                    scope=" ".join(SCOPES),
                    access_token="opaque-access",
                    refresh_token="opaque-refresh",
                    token_type="Bearer",
                    expires_in=3600,
                ),
            )
        assert req.url.params["mine"] == "true"
        return httpx.Response(
            200, json={"items": [{"id": channel[0], "snippet": {"title": "Connected " + channel[0]}}]}
        )

    adapter = Google(ORIGIN, "web-id", "secret-fixture", s.credentials.vault, httpx.MockTransport(google))
    app = create_app(
        s.engine,
        identity=identity,
        oidc=login.config,
        transport=httpx.MockTransport(login.response),
        distribution=operator,
        google=adapter,
        archive_root=tmp_path,
    )
    url = f"/api/v1/workspaces/{s.workspace}"
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        assert client.get(url + "/operations").status_code == 401
        client.get(start(client, login, s.workspace))

        def headers():
            return {"Origin": ORIGIN, "Idempotency-Key": str(uuid4())}

        def authorize(reconnect=""):
            response = client.post(url + "/connections/youtube/start" + reconnect, headers=headers())
            query = parse_qs(urlsplit(response.headers["location"]).query)
            assert query["code_challenge_method"] == ["S256"]
            return "/connections/youtube/callback?code=abc&state=" + query["state"][0]

        for label in "DEF":
            channel[0] = label
            callback = authorize()
            assert "ready" in client.get(callback).headers["location"]
            assert "denied" in client.get(callback).headers["location"]
        s.batch(names="A")
        ops = client.get(url + "/operations")
        assert ops.status_code == 200 and "opaque" not in ops.text and "vault" not in ops.text
        folders = url + "/collections"
        item = ops.json()["assets"][0]["id"]
        from pathlib import Path

        film = (Path(__file__).parents[2] / "frontend/src/showcase/media/orbit0.mp4").read_bytes()
        folder = tmp_path / str(s.workspace)
        folder.mkdir()
        digest = sha256(film).hexdigest()
        source = folder / digest
        source.write_bytes(film)
        with s.tx() as c:
            db.execute(
                c,
                "UPDATE distribution_assets SET fingerprint=:d,size_bytes=:size WHERE id=:id",
                d=digest,
                size=len(film),
                id=item,
            )
        link = url + "/assets/" + item + "/preview"
        with TestClient(app, base_url=ORIGIN) as stranger:
            assert stranger.get(link).status_code == 401
        assert client.get(link + "?poster=true").content.startswith(b"\xff\xd8")
        playback = client.get(link, headers={"range": "bytes=0-127"})
        assert playback.status_code == 206 and playback.content == film[:128]
        assert client.get(link.replace(str(s.workspace), str(uuid4()))).status_code == 404
        source.write_bytes(b"no")
        assert client.get(link + "?poster=true").status_code == 404
        source.write_bytes(film)
        with s.tx() as c:
            db.execute(c, "UPDATE distribution_assets SET revoked_at=now() WHERE id=:id", id=item)
        assert client.get(link).status_code == 404
        first = client.post(folders, json={"name": "Review"}, headers=headers())
        assert first.status_code == 200
        parent = first.json()["id"]
        token = headers()
        body = dict(name="Approved", parent=parent, assets=[item])
        child = client.post(folders, json=body, headers=token)
        assert child.status_code == 200
        assert child.json() == client.post(folders, json=body, headers=token).json()
        assert client.post(folders, json=body, headers=headers()).status_code == 409
        assert (
            client.post(
                folders, json=dict(existing=parent, assets=[str(uuid4())]), headers=headers()
            ).status_code
            == 409
        )
        assert (
            client.post(folders, json=dict(existing=parent, assets=[item]), headers=headers()).status_code
            == 200
        )
        assert client.get(folders).json()[0]["assets"] == [item]
        assert client.get(f"/api/v1/workspaces/{uuid4()}/collections").status_code == 404
        rows = ops.json()["accounts"]
        assert len(rows) == 6
        aid = next(r["id"] for r in rows if r["external_id"] == "D")
        with postgres.begin() as conn:
            db.execute(
                conn,
                """INSERT INTO account_samples(workspace_id,account_id,remote_id,counters,observed_at)
                       VALUES(:w,:a,'sample',jsonb_build_object('viewCount',125,'likeCount',0),now())""",
                w=s.workspace,
                a=aid,
            )
            db.execute(
                conn,
                """INSERT INTO account_revenue(workspace_id,account_id,statement_key,currency,
                      amount,period,revision,kind) VALUES
                      (:w,:a,'fixture','USD',1,current_date,1,'estimate'),
                      (:w,:a,'fixture','USD',2,current_date,2,'estimate')""",
                w=s.workspace,
                a=aid,
            )
        report_url = url + "/accounts/" + aid + "/performance"
        report = client.get(report_url).json()
        sample = report["observations"][0]
        assert sample["views"] == 125 and sample["likes"] == 0 and sample["comments"] is None
        assert len(report["statements"]) == 1 and report["statements"][0]["revision"] == 2
        assert client.get(url + f"/accounts/{uuid4()}/performance").status_code == 404
        with postgres.begin() as conn:
            db.execute(conn, "UPDATE memberships SET role='analyst' WHERE user_id=:u", u=actor)
        assert client.get(report_url).json()["statements"] is None
        with postgres.begin() as conn:
            db.execute(conn, "UPDATE memberships SET role='owner' WHERE user_id=:u", u=actor)
        callback = authorize("?reconnect=" + aid)
        assert "denied" in client.get(callback).headers["location"]
        channel[0] = "D"
        assert "ready" in client.get(authorize("?reconnect=" + aid)).headers["location"]
        expired = authorize()
        with s.tx() as c:
            db.execute(c, "UPDATE oauth_flows SET expires_at=now()-interval '1 second'")
        assert "denied" in client.get(expired).headers["location"]
        assert client.get(f"/api/v1/workspaces/{uuid4()}/operations").status_code == 404
        value = dict(action="disconnect", target=aid)
        h = headers()
        assert (
            client.post(
                url + "/commands", json=value, headers=dict(h, Origin="https://other.test")
            ).status_code
            == 403
        )
        for _ in range(2):
            assert client.post(url + "/commands", json=value, headers=h).status_code == 200
        assert client.post(url + "/commands", json=dict(action="stop"), headers=h).status_code == 409
        assert client.post(url + "/commands", json=dict(action="stop"), headers=headers()).status_code == 200
        assert client.get(url + "/operations").json()["stopped"]
        assert (
            client.post(url + "/commands", json=dict(action="restart"), headers=headers()).status_code == 200
        )
        account = str(s.accounts["B"])
        patch = {"rules": {"niches": ["test"], "slots": ["10:00"]}, "timezone": "Asia/Kolkata"}
        for expected in (200, 409):
            assert (
                client.patch(
                    url + "/accounts/" + account + "/rules",
                    json=patch,
                    headers={**headers(), "If-Match": "1"},
                ).status_code
                == expected
            )
        with postgres.begin() as c:
            db.execute(c, "UPDATE memberships SET role='editor' WHERE user_id=:u", u=actor)
        assert client.post(url + "/commands", json=value, headers=headers()).status_code == 403
        assert client.post(url + "/connections/youtube/start", headers=headers()).status_code == 403


def test_concurrent_refresh(studio):
    s = studio
    started, release = Event(), Event()
    calls = []

    def provider(req):
        if req.method == "POST":
            calls.append(1)
            started.set()
            assert release.wait(5)
            return httpx.Response(
                200, json=dict(token_type="Bearer", access_token="updated", expires_in=3600)
            )
        return httpx.Response(200, json={"items": [{"id": "A", "snippet": {"title": "A"}}]})

    s.credentials.transport = httpx.MockTransport(provider)
    with s.tx() as c:
        db.execute(c, "UPDATE oauth_grants SET expires_at=now() WHERE id=:g", g=s.grants["A"])
    from backend.delivery.grants import Busy

    args = (s.engine, s.workspace, s.grants["A"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(s.credentials.refresh, *args)
        assert started.wait(5)
        try:
            with pytest.raises(Busy):
                s.credentials.refresh(*args)
        finally:
            release.set()
        assert first.result(timeout=5) == "updated"
        assert s.credentials.refresh(*args) == "updated" and len(calls) == 1


def test_account_sync_and_outbox(studio):
    from backend.delivery.runtime import dispatch, sync_handler

    s = studio
    jobs = s.batch("AB")
    s.parallel(2)

    def metrics(req):
        assert req.headers["authorization"] == "Bearer test-A"
        assert req.url.params["id"] == str(jobs["A"])
        return httpx.Response(
            200,
            json={
                "items": [
                    {"id": str(jobs["A"]), "snippet": {"channelId": "A"}, "statistics": {"viewCount": "125"}}
                ]
            },
        )

    s.credentials.transport = httpx.MockTransport(metrics)
    with s.tx() as c:
        aid = s.accounts["A"]
        db.enqueue(c, s.workspace, "sync", aid, "request", db.clock(c), aid)
    s.once("sync", sync_handler(s))
    with s.tx() as c:
        assert db.one(c, "SELECT counters FROM account_samples WHERE account_id=:a", a=aid)["counters"] == {
            "viewCount": 125
        }
        assert db.one(c, "SELECT last_sync FROM accounts WHERE id=:a", a=s.accounts["B"])["last_sync"] is None
    messages = []

    def send(kind, body):
        assert set(body) == {"workspace_id", "job_id", "event_id"}
        messages.append(body["event_id"])

    assert dispatch(s.engine, s.workspace, send) > 0
    assert dispatch(s.engine, s.workspace, send) == 0
    assert len(set(messages)) == len(messages)


def test_retry_dead_letter(studio):
    s = studio
    with s.tx() as c:
        jid = db.enqueue(c, s.workspace, "analysis", uuid4(), "analysis", db.clock(c))
    for n in range(6):
        job = s.take("analysis")
        with s.tx() as c:
            db.retry(c, job, "transient")
            row = db.one(c, "SELECT status,run_at FROM workflow_jobs WHERE id=:j", j=jid)
            if n == 5:
                assert row["status"] == "dead_letter"
            else:
                assert row["status"] == "retry_wait" and row["run_at"] > db.clock(c)
                db.execute(c, "UPDATE workflow_jobs SET run_at=now() WHERE id=:j", j=jid)
    assert not s.take("analysis")


def test_reviewed_intake_and_budget(studio, tmp_path):
    import subprocess
    from imageio_ffmpeg import get_ffmpeg_exe
    from backend.delivery.intake import admit
    from pydantic import ValidationError

    frozen = tmp_path / "review"
    frozen.mkdir()
    video = frozen / "render.mp4"
    subprocess.run(
        [
            get_ffmpeg_exe(),
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=size=320x240:rate=24",
            "-f",
            "lavfi",
            "-i",
            "anullsrc",
            "-t",
            "1",
            "-threads",
            "2",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(video),
        ],
        check=True,
    )
    license_file = frozen / "license.bin"
    license_file.write_bytes(b"isolated evidence fixture")
    review = dict(
        source="source",
        reviewer="fixture",
        workspace=str(studio.workspace),
        render_sha256=sha256(video.read_bytes()).hexdigest(),
        evidence_sha256=sha256(license_file.read_bytes()).hexdigest(),
        qc_passed=True,
        rights_confirmed=False,
        metadata=dict(
            title="Review",
            description="",
            language="en",
            niche="test",
            creator="fixture",
            style="plain",
            seconds=1,
            score=90,
            made_for_kids=False,
            synthetic=True,
            cost_micros=100,
        ),
        rights=dict(
            owner="fixture",
            evidence="test license",
            commercial=True,
            derivatives=True,
            platforms=["youtube"],
            territory="worldwide",
            modifications=["render"],
            expires=(datetime.now(UTC) + timedelta(days=1)).isoformat(),
        ),
    )

    def accept():
        (frozen / "review.json").write_text(json.dumps(review), encoding="utf-8")
        return admit(studio.engine, studio.workspace, frozen, tmp_path / "store")

    with pytest.raises(ValidationError):
        accept()
    review["rights_confirmed"] = True
    review["metadata"]["seconds"] = 10
    with pytest.raises(ValueError, match="matching"):
        accept()
    review["metadata"]["seconds"] = 1
    aid = accept()
    assert accept() == aid
    license_file.write_bytes(b"replaced")
    with pytest.raises(ValueError, match="changed"):
        accept()
    account = studio.accounts["A"]
    with studio.tx() as c:
        now = db.clock(c)
        assert "Account budget exceeded" in db.route(c, account, aid, now)[1]
        db.execute(c, """UPDATE accounts SET rules='{"daily_budget_micros": 110}' WHERE id=:a""", a=account)
        jid = db.schedule(c, studio.workspace, account, aid, now, "test")
        assert db.schedule(c, studio.workspace, account, aid, now, "test") == jid
        assert db.detail(c, jid)["cost_micros"] == 100


def _abrupt_worker(url, wid, key, receipt):
    """Spawned only by the disposable-cluster test. Exit without cleanup after fake acceptance."""
    from sqlalchemy import create_engine, event

    assert url.host == "127.0.0.1" and url.username == "test_admin"
    engine = create_engine(url, hide_parameters=True)

    @event.listens_for(engine, "connect")
    def restricted(conn, _):
        conn.execute("SET ROLE fleet")
        conn.commit()

    s = Studio(engine)
    s.workspace = wid
    s.credentials.vault = Vault(key)

    def accepted(channel, jid):
        assert channel == "A"
        with receipt.open("x", encoding="ascii") as stream:
            stream.write(str(jid))
            stream.flush()
            os.fsync(stream.fileno())
        os._exit(23)

    s.provider.after = accepted
    s.once()


def test_process_death_and_real_lease_timeout(fleet, postgres, tmp_path):
    import multiprocessing

    if os.getenv("CLIPPER_BENCHMARK") != "1":
        pytest.skip("Set CLIPPER_BENCHMARK=1 for the full 90s worker lease")
    s = Studio(fleet)
    key = Fernet.generate_key()
    s.credentials.vault = Vault(key)
    with postgres.begin() as c:
        actor = db.one(c, "INSERT INTO users(issuer,subject) VALUES('exit',:s) RETURNING id", s=str(uuid4()))[
            "id"
        ]
    s.seed(actor)
    jid = s.batch("A")["A"]
    receipt = tmp_path / "accepted"
    child = multiprocessing.get_context("spawn").Process(
        target=_abrupt_worker, args=(fleet.url, s.workspace, key, receipt)
    )
    child.start()
    child.join(30)
    if child.is_alive():
        child.terminate()
        child.join(5)
        pytest.fail("Synthetic worker did not exit")
    assert child.exitcode == 23
    start = monotonic()
    assert receipt.read_text(encoding="ascii") == str(jid)
    # The replacement reads the simulated provider's separate durable receipt.
    s.provider.accepted[jid] = (str(jid), start)
    s.engine.dispose()
    assert s.state(jid) == "transferring"
    healthy = s.batch("BC")
    s.parallel(2)
    assert all(s.state(j) == "confirmed" for j in healthy.values())
    while s.state(jid) == "transferring" and monotonic() - start < 105:
        assert s.once() is None
        sleep(0.25)
    assert s.state(jid) == "unknown"
    s.reconcile(jid)
    assert s.state(jid) == "confirmed"
    assert sorted(x[0] for x in s.provider.calls) == ["B", "C"]
    print("Process exit observed to reconciled (s)", monotonic() - start)


def test_emergency_stop_after_acceptance(studio):
    s = studio
    jid = s.batch("A")["A"]

    def stop(channel, target):
        with s.tx() as c:
            db.execute(c, "UPDATE workspaces SET stopped=true")

    s.provider.after = stop
    s.once()
    assert s.state(jid) == "unknown"
    with s.tx() as c:
        assert db.detail(c, jid)["remote_id"] == str(jid)
    s.reconcile(jid)
    assert s.state(jid) == "unknown" and not s.take()
    with s.tx() as c:
        db.execute(c, "UPDATE workspaces SET stopped=false")
    s.reconcile(jid)
    assert s.state(jid) == "confirmed" and len(s.provider.calls) == 1


def test_assembly_handoff(studio, tmp_path, monkeypatch):
    """Bind a real local version to a frozen, independently reviewed workspace intake."""
    from backend.delivery.intake import admit
    from backend.services import composition, cutting_room
    from backend.services.worker_queue import worker_queue
    from backend.main import app
    from backend.utils.ffmpeg_helper import run_ffmpeg
    from fastapi.testclient import TestClient

    monkeypatch.setattr(worker_queue, "start", lambda **kwargs: None)
    monkeypatch.setattr(worker_queue, "stop", lambda: None)
    with TestClient(app) as client:
        raw = tmp_path / "fixture.mp4"
        run_ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                "color=c=red:size=320x180:rate=24:d=2",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=450:sample_rate=48000:duration=2",
                "-shortest",
                str(raw),
            ]
        )
        created = client.post(
            "/api/videos/upload",
            files={"files": ("fixture.mp4", raw.read_bytes(), "video/mp4")},
            data={"auto_analyze": "false"},
        )
        key = created.json()["uploaded"][0]["video"]["id"]
        url = "/api/assembly/" + key
        edit = dict(
            version=2,
            ratio="16:9",
            tracks=[
                dict(
                    id="video",
                    kind="video",
                    name="Test",
                    clips=[dict(id="part", start=0, length=1000, source=key, values={"y": 50, "x": 50})],
                )
            ],
        )
        assert client.post(url + "?base=0", json=edit).is_success
        assert client.get(url + "/1/lineage").status_code == 409
        cutting_room.render_job("test", key + ":1", {}, lambda *_: None)
        lineage = client.get(url + "/1/lineage")
        assert lineage.is_success
        frozen = tmp_path / "frozen"
        (frozen / "sources").mkdir(parents=True)
        (frozen / "lineage.json").write_bytes(lineage.content)
        (frozen / "render.mp4").write_bytes(client.get(url + "/1/film").content)
        license_bytes = b"engineering permission"
        (frozen / "license.bin").write_bytes(license_bytes)
        rec = lineage.json()
        review = dict(
            source=rec["source"],
            reviewer="test",
            workspace=str(studio.workspace),
            qc_passed=True,
            rights_confirmed=True,
            render_sha256=rec["checks"]["sha256"],
            evidence_sha256=sha256(license_bytes).hexdigest(),
            metadata=dict(
                title="Assembly",
                description="",
                language="en",
                niche="test",
                creator="fixture",
                style="plain",
                seconds=1,
                score=90,
                made_for_kids=False,
                synthetic=True,
            ),
            rights=dict(
                owner="fixture",
                evidence="test",
                commercial=True,
                derivatives=True,
                platforms=["youtube"],
                territory="worldwide",
                modifications=["render"],
                expires=(datetime.now(UTC) + timedelta(days=1)).isoformat(),
            ),
        )

        def submit():
            (frozen / "review.json").write_text(json.dumps(review))
            return admit(studio.engine, studio.workspace, frozen, tmp_path / "verified")

        with pytest.raises(ValueError, match="lineage"):
            submit()
        for section, changes in (
            ("edit", {"ratio": "1:1"}),
            ("checks", {"start_delta_ms": -2}),
            ("checks", {"duration_delta_ms": 81}),
            ("checks", {"source_sha256": {}}),
        ):
            drift = lineage.json()
            drift[section].update(changes)
            changed = json.dumps(drift).encode()
            (frozen / "lineage.json").write_bytes(changed)
            review["lineage_sha256"] = sha256(changed).hexdigest()
            with pytest.raises(ValueError):
                submit()
        (frozen / "lineage.json").write_bytes(lineage.content)
        review["lineage_sha256"] = sha256(lineage.content).hexdigest()
        file = frozen / "sources" / key
        file.write_bytes(b"different source")
        with pytest.raises(ValueError, match="source changed"):
            submit()
        file.write_bytes(raw.read_bytes())
        asset = submit()
        assert asset == submit()
        with studio.tx() as c:
            assert db.one(c, "SELECT count(*) AS n FROM deliveries WHERE asset_id=:id", id=asset)["n"] == 0
        (frozen / "lineage.json").write_bytes(lineage.content + b" ")
        with pytest.raises(ValueError, match="evidence changed"):
            submit()
        original, _ = composition.source(key)

        attrs = original.stat()
        data = original.read_bytes()
        original.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        os.utime(original, ns=(attrs.st_atime_ns, attrs.st_mtime_ns))
        assert client.get(url + "/1/lineage").status_code == 409
