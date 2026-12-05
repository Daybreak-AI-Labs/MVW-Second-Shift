"""Measure MVW traffic against one local app with a Docker CPU and memory limit."""

from __future__ import annotations

import argparse
import asyncio
import cProfile
import json
import math
import os
import pstats
import statistics
import subprocess
import sys
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import httpx

from tools.load_check import OP_NAMES, expect, prepare, run_app, test_database

PAGES = tuple(zip(OP_NAMES[:3], ("/", "/external-agents", "/approvals"), strict=True))
_PAGE_TITLES = {name: f"<title>{name} · Second Shift</title>".encode() for name, _ in PAGES}
# Retire idle sockets before Uvicorn's five-second keepalive expires.
_CLIENT_IDLE_SECONDS = 3
# This driver is also copied on its own into older benchmark checkouts.
_LISTENER_MODES = ("fixture", "native-shared", "native-per-worker")
_NATIVE_READY_HEADER = "X-Second-Shift-Benchmark-Worker"
_NATIVE_READY_WAVES = 60


class _StartupPipe:
    def send(self, value):
        print(json.dumps(value), flush=True)

    def close(self):
        pass


def inside():
    """Run only inside the local benchmark container. Credentials travel over pipes."""
    (dsn, people, pool_size, profile, expected_cpu, expected_memory, workers,
     population, recorders, *listener_option) = json.loads(sys.stdin.readline())
    if len(listener_option) > 1 or (listener_option and listener_option[0] not in _LISTENER_MODES):
        raise RuntimeError("The benchmark received an invalid listener mode.")
    listener = listener_option[0] if listener_option else "fixture"
    quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
    memory = Path("/sys/fs/cgroup/memory.max").read_text().strip()
    if quota == "max" or int(quota) / int(period) != expected_cpu or memory != str(expected_memory):
        raise RuntimeError("The Docker daemon did not enforce the requested CPU and memory limits.")
    recorder = cProfile.Profile()
    try:
        with TemporaryDirectory(prefix="second-shift-mvw-") as directory:
            if profile:
                recorder.enable()
            launch = (_StartupPipe(), directory, dsn, people, pool_size, workers, population, recorders)
            if listener == "fixture":
                run_app(*launch)
            else:
                run_app(*launch, listener_mode=listener)
    finally:
        if profile:
            recorder.disable()
            pstats.Stats(recorder).dump_stats("/benchmark/request-profile.pstats")


def summary(timings, errors, threshold):
    results = {}
    for name, samples in timings.items():
        times = sorted(elapsed for elapsed, _ in samples)
        results[name] = {
            "count": len(times),
            "median_ms": round(statistics.median(times), 2),
            "p95_ms": round(times[math.ceil(0.95 * len(times)) - 1], 2),
            "max_ms": round(times[-1], 2),
            "under_target": sum(succeeded and elapsed < threshold for elapsed, succeeded in samples),
            "errors": dict(errors[name]),
        }
    return results


def _run_receipt_id(reply):
    if not isinstance(reply, dict) or reply.get("ok") is not True:
        return None
    goal_id = reply.get("goal_id")
    return goal_id if type(goal_id) is int and goal_id > 0 else None


def _screen_allowed(reply):
    return (isinstance(reply, dict) and reply.get("allowed") is True
            and reply.get("requires_approval", False) is False)


class Workload:
    """One measured request tracker used by the serial, burst and steady scenarios."""

    def __init__(self, client, team_token):
        self.client = client
        self.team_token = team_token
        self.timings = defaultdict(list)
        self.errors = defaultdict(Counter)
        self.retries = Counter()

    def report(self, target):
        result = summary(self.timings, self.errors, target)
        for name, item in result.items():
            if self.retries[name]:
                item["retried"] = self.retries[name]
        return result

    async def request(self, name, method, path, headers, payload=None, *, retry_busy=False,
                      expected=200, check=None):
        began = time.perf_counter()
        succeeded = False
        try:
            for attempt in range(3):
                reply = await self.client.request(method, path, headers=headers, json=payload)
                marked_busy = (reply.status_code == 503
                               and reply.headers.get("X-Second-Shift-Admission") == "busy"
                               and reply.headers.get("Retry-After") == "1")
                if not retry_busy or not marked_busy or attempt == 2:
                    break
                self.retries[name] += 1
                await asyncio.sleep(1)
            if reply.status_code != expected:
                code = str(reply.status_code)
                if code == "503" and b"external request capacity is busy" in reply.content:
                    code = "503 gateway busy"
                self.errors[name][code] += 1
            elif name in _PAGE_TITLES and _PAGE_TITLES[name] not in reply.content:
                self.errors[name]["wrong page"] += 1
            elif name == "Screen" and not _screen_allowed(reply.json()):
                self.errors[name]["screen refused"] += 1
            elif name == "Teams card" and "Rejected by" not in reply.text:
                self.errors[name]["decision not recorded"] += 1
            elif name == "Recorder instructions" and reply.json().get("record") is not True:
                self.errors[name]["recording not active"] += 1
            elif name == "Recorder hand-over" and reply.json().get("accepted") != 1:
                self.errors[name]["activity not accepted"] += 1
            elif check is not None and not check(reply.json()):
                self.errors[name]["unexpected reply"] += 1
            else:
                succeeded = True
                return True
        except asyncio.CancelledError:
            self.errors[name]["measurement deadline"] += 1
            raise
        except (ValueError, httpx.HTTPError) as error:
            self.errors[name][type(error).__name__] += 1
        finally:
            self.timings[name].append(((time.perf_counter() - began) * 1000, succeeded))
        return False

    async def page(self, cookie, page_index):
        name, path = PAGES[page_index % len(PAGES)]
        await self.request(name, "GET", path, {"Cookie": f"ss_session={cookie}"})

    async def agent(self, headers, key):
        screened = await self.request("Screen", "POST", "/api/v1/external/screen", headers,
                                      {"tool": "load_read", "risk": "low"}, retry_busy=True)
        if not screened:
            return
        await self.request("Report run", "POST", "/api/v1/external/runs", headers, {
            "title": "Local MVW load check", "outcome": "success", "tools": ["load_read"],
            "tool_calls": 1, "idempotency_key": key,
        }, retry_busy=True, expected=201, check=lambda reply: _run_receipt_id(reply) is not None)

    async def teams(self, card):
        await self.request("Teams card", "POST", "/webhook/teams", {"Authorization": f"Bearer {self.team_token}"}, card)

    async def live_agent(self, headers, card):
        goal_id = None

        def remember_goal(reply):
            nonlocal goal_id
            goal_id = _run_receipt_id(reply)
            return goal_id is not None

        started = await self.request("Start live run", "POST", "/api/v1/external/runs/start", headers,
                                     {"title": "Local MVW live run"}, retry_busy=True, expected=201,
                                     check=remember_goal)
        if not started:
            return False
        screened = await self.request("Screen", "POST", "/api/v1/external/screen", headers,
                                      {"tool": "load_read", "risk": "low"}, retry_busy=True)
        data = card["value"]["action"]["data"]
        approval = f"/api/v1/external/approvals/{data['approval_id']}?binding_sha256={data['binding']}"
        pending = await self.request("Approval poll", "GET", approval, headers, retry_busy=True,
                                     check=lambda reply: isinstance(reply, dict) and reply.get("status") == "pending"
                                     and reply.get("approval_binding_sha256") == data["binding"])
        run = f"/api/v1/external/runs/{goal_id}"
        continued = await self.request("Heartbeat", "POST", run + "/heartbeat", headers, retry_busy=True,
                                       check=lambda reply: isinstance(reply, dict) and reply.get("continue") is True)
        succeeded = screened and pending and continued
        finished = await self.request("Finish live run", "POST", run + "/finish", headers, {
            "outcome": "success" if succeeded else "failure",
            "tools": ["load_read"] if succeeded else [],
        }, retry_busy=True, check=lambda reply: _run_receipt_id(reply) == goal_id)
        return succeeded and finished


async def wait_for_ready(client):
    for _ in range(150):
        try:
            if (await client.get("/readyz")).status_code == 200:
                return
        except httpx.TransportError:
            pass
        await asyncio.sleep(0.2)
    raise RuntimeError("The local benchmark app did not become ready.")


async def wait_for_native_workers(origin, workers):
    """Check each native worker over fresh loopback connections before the workload."""
    try:
        address = httpx.URL(origin)
    except (TypeError, httpx.InvalidURL):
        raise RuntimeError("Native readiness requires the benchmark's loopback address.") from None
    if (address.scheme != "http" or address.host != "127.0.0.1" or not address.port
            or address.userinfo or address.path != "/" or address.query or address.fragment):
        raise RuntimeError("Native readiness requires the benchmark's loopback address.")

    async def probe(client):
        try:
            return await client.get("/readyz")
        except httpx.TransportError:
            return None

    ready = set()
    width = min(32, 4 * workers)
    try:
        async with asyncio.timeout(30), httpx.AsyncClient(
            base_url=address, trust_env=False, timeout=2, headers={"Connection": "close"},
            limits=httpx.Limits(max_connections=width, max_keepalive_connections=0),
        ) as client:
            for _ in range(_NATIVE_READY_WAVES):
                replies = await asyncio.gather(*(probe(client) for _ in range(width)))
                for response in replies:
                    if response is None or response.status_code != 200:
                        continue
                    pid = response.headers.get(_NATIVE_READY_HEADER, "")
                    if not (1 <= len(pid) <= 10 and pid.isascii() and pid.isdecimal() and pid[0] != "0"):
                        raise RuntimeError("Native benchmark readiness did not report a valid worker PID.")
                    ready.add(int(pid))
                if len(ready) > workers:
                    raise RuntimeError(f"Native readiness reported more than {workers} configured workers.")
                if len(ready) == workers:
                    return ready
                await asyncio.sleep(.5)
    except TimeoutError:
        pass
    raise RuntimeError(f"Native readiness confirmed only {len(ready)} of {workers} configured workers.")


async def serial(client, token, person, key, cards):
    work = Workload(client, token)
    for sequence, card in enumerate(cards):
        for index in range(len(PAGES)):
            await work.page(person, index)
        await work.agent(key, f"serial-{sequence}")
        await work.teams(card)
    return work.report(200)


async def burst(client, token, people, size):
    work = Workload(client, token)
    await asyncio.gather(*(work.page(person, index) for index, person in enumerate(people[:size])))
    return work.report(2000)


async def mixed_live(client, token, people, keys, cards):
    """Arriving employees share the app with live agents and a Teams decision."""
    work = Workload(client, token)
    flows = asyncio.gather(*(work.live_agent(key, card) for key, card in zip(keys, cards[:-1], strict=True)))
    await asyncio.gather(
        *(work.page(person, index) for index, person in enumerate(people)),
        work.teams(cards[-1]), flows,
    )
    return work.report(2000), {"attempted": len(keys), "completed": sum(flows.result())}


async def steady(client, token, people, keys, cards, seconds):
    work = Workload(client, token)
    period = 30
    run_id = uuid.uuid4().hex
    loop = asyncio.get_running_loop()
    starts = loop.time()

    async def every(index, count, action):
        offset = index * period / count
        for sequence in range(math.ceil(seconds / period)):
            when = offset + sequence * period
            if when >= seconds:
                break
            await asyncio.sleep(max(0, starts + when - loop.time()))
            await action(sequence)

    async def card_request(index, card):
        await asyncio.sleep(max(0, starts + (index + 1) * seconds / (len(cards) + 1) - loop.time()))
        await work.teams(card)

    await asyncio.gather(
        *(every(index, len(people), lambda turn, p=person, i=index: work.page(p, i + turn))
          for index, person in enumerate(people)),
        *(every(index, len(keys), lambda turn, h=key, i=index: work.agent(h, f"steady-{run_id}-{i}-{turn}"))
          for index, key in enumerate(keys)),
        *(card_request(index, card) for index, card in enumerate(cards)),
    )
    return work.report(1000)


async def recorder_hour(client, token, recorders, seconds):
    """Replay the recorder's five-second poll and its 30-second flush."""
    from recorder.second_shift_recorder import FLUSH_SECONDS

    work = Workload(client, token)
    poll = 5.0  # docs/ekko.md default recorder poll
    loop = asyncio.get_running_loop()
    starts = loop.time()
    wall_start = time.time()
    flush_turns = round(FLUSH_SECONDS / poll)
    instructed, handed_over = set(), set()

    async def recorder(index, key, session):
        offset = index * poll / len(recorders)
        first_flush = flush_turns + index % flush_turns
        headers = {"Authorization": f"Bearer {key}"}
        for turn in range(math.ceil(seconds / poll)):
            when = offset + turn * poll
            if when >= seconds:
                break
            await asyncio.sleep(max(0, starts + when - loop.time()))
            if await work.request("Recorder instructions", "GET", "/api/v1/external/ekko/instructions", headers):
                instructed.add(index)
            if turn >= first_flush and (turn - first_flush) % flush_turns == 0:
                batch = {
                    "session_id": session, "batch_id": f"batch-{turn:04d}", "account": f"{index:064x}",
                    "activities": [{"app": "excel" if turn % 12 else "word", "action": "switch",
                                    "duration_seconds": FLUSH_SECONDS, "occurred_at": wall_start + when}],
                }
                if await work.request("Recorder hand-over", "POST", "/api/v1/external/ekko/handover", headers, batch):
                    handed_over.add(index)

    try:
        async with asyncio.timeout(seconds + 30):
            await asyncio.gather(*(recorder(index, *item) for index, item in enumerate(recorders)))
    except TimeoutError:
        pass
    planned = {"Recorder instructions": 0, "Recorder hand-over": 0}
    for index in range(len(recorders)):
        scheduled = math.ceil((seconds - index * poll / len(recorders)) / poll)
        planned["Recorder instructions"] += scheduled
        planned["Recorder hand-over"] += max(0, (scheduled - 1 - index % flush_turns) // flush_turns)
    result = work.report(1000)
    for name, expected in planned.items():
        item = result.get(name)
        if item is None:
            result[name] = {"count": 0, "scheduled": expected, "errors": {"not sent": expected}}
        else:
            item["scheduled"] = expected
            if expected > item["count"]:
                item["errors"]["not sent"] = expected - item["count"]
    result["Recorder instructions"]["devices"] = len(instructed)
    result["Recorder hand-over"]["devices"] = len(handed_over)
    return result


class _TrafficClient:
    """A lightweight load driver that does not scan the idle sockets each time."""

    def __init__(self, origin, connections):
        import aiohttp

        self.aiohttp = aiohttp
        self.session = aiohttp.ClientSession(
            base_url=origin, connector=aiohttp.TCPConnector(limit=connections, keepalive_timeout=_CLIENT_IDLE_SECONDS),
            trust_env=False,
            timeout=aiohttp.ClientTimeout(total=60), cookie_jar=aiohttp.DummyCookieJar(),
            auto_decompress=False,
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.session.close()

    async def request(self, method, path, *, headers=None, json=None):
        try:
            async with self.session.request(method, path, headers=headers, json=json, allow_redirects=False) as reply:
                return httpx.Response(reply.status, headers=dict(reply.headers), content=await reply.read())
        except TimeoutError as exc:
            raise httpx.TimeoutException("The local benchmark request timed out.") from exc
        except self.aiohttp.ClientConnectorError as exc:
            raise httpx.ConnectError("The local benchmark could not connect.") from exc
        except self.aiohttp.ServerDisconnectedError as exc:
            raise httpx.RemoteProtocolError("The local benchmark connection closed before a reply.") from exc
        except self.aiohttp.ClientPayloadError as exc:
            raise httpx.ReadError("The local benchmark reply was incomplete or unreadable.") from exc
        except self.aiohttp.ClientError as exc:
            raise httpx.TransportError("The local benchmark request did not complete.") from exc

    async def get(self, path, **kwargs):
        return await self.request("GET", path, **kwargs)

    async def post(self, path, **kwargs):
        return await self.request("POST", path, **kwargs)


def client_for(origin, *, connections=800):
    try:
        return _TrafficClient(origin, connections)
    except ImportError:
        return httpx.AsyncClient(base_url=origin, trust_env=False, timeout=60,
                                 limits=httpx.Limits(max_connections=connections, max_keepalive_connections=connections,
                                                     keepalive_expiry=_CLIENT_IDLE_SECONDS))


async def measure_steady(payload, args):
    origin, administrator, people, token = payload[:4]
    async with client_for(origin) as client:
        await wait_for_ready(client)
        if args.recorders:
            return {"recorder": await recorder_hour(client, token, payload[4], args.seconds)}
        keys, cards = await prepare(client, origin, administrator, args.agents, args.cards)
        return {"steady": await steady(client, token, people, keys, cards, args.seconds)}


async def measure(payload, args):
    origin, administrator, people, token = payload[:4]
    async with client_for(origin) as client:
        await wait_for_ready(client)
        if args.recorders:
            return {"recorder": await recorder_hour(client, token, payload[4], args.seconds)}
        if args.mixed_live:
            keys, cards = await prepare(client, origin, administrator, args.agents, args.agents + 1)
            for _, path in PAGES:
                expect(await client.get(path, headers={"Cookie": f"ss_session={people[0]}"}), 200, "Page warm-up")
            results, flows = await mixed_live(client, token, people[:args.burst], keys, cards)
            return {"mixed_live": results, "live_flows": flows}
        agents = 1 if args.profile else args.agents
        card_count = 4 if args.profile else 24 if args.mvw else 14
        keys, cards = await prepare(client, origin, administrator, agents, card_count)
        for _, path in PAGES:
            expect(await client.get(path, headers={"Cookie": f"ss_session={people[0]}"}), 200, "Page warm-up")
        result = {"serial": await serial(client, token, people[0], keys[0], cards[:4])}
        if not args.profile:
            result["burst"] = await burst(client, token, people, args.burst)
            if args.quick:
                return result
            result["steady"] = await steady(client, token, people, keys, cards[4:14], args.seconds)
            if args.mvw:
                result["burst500"] = await burst(client, token, people, 500)
                result["steady25"] = await steady(client, token, people, keys[:25], cards[14:], args.seconds)
                overload = Workload(client, token)
                await asyncio.gather(*(overload.agent(headers, f"overload-{index}") for index, headers in enumerate(keys)))
                result["overload"] = overload.report(2000)
    return result


async def measure_resources(payload, args, monitor_connection, database_name):
    """Sample database contention alongside the measured workload."""
    listener = getattr(args, "listener", "fixture")
    ready_workers = None if listener == "fixture" else await wait_for_native_workers(payload[0], args.workers)
    complete = asyncio.Event()
    samples = []

    def snapshot():
        return monitor_connection.execute(
            "SELECT count(*), count(*) FILTER (WHERE state = 'active'), "
            "count(*) FILTER (WHERE wait_event_type = 'Lock') "
            "FROM pg_stat_activity WHERE datname = %s", (database_name,),
        ).fetchone()

    async def monitor():
        while not complete.is_set():
            samples.append(await asyncio.to_thread(snapshot))
            try:
                await asyncio.wait_for(complete.wait(), timeout=1)
            except TimeoutError:
                continue

    task = asyncio.create_task(monitor())
    try:
        result = await measure(payload, args)
    finally:
        complete.set()
        await task
    totals = tuple(map(max, zip(*samples, strict=True)))
    result["database"] = dict(zip(("peak_connections", "peak_active", "peak_lock_waits"), totals, strict=True))
    if ready_workers is not None:
        result["benchmark"] = {"listener": listener, "configured_workers": args.workers,
                               "ready_workers_observed": len(ready_workers)}
    return result


def target_failures(report, *, seconds=120):
    """Apply the round's strict latency and availability limits."""
    failures = []
    serial_results = report.get("serial", {})
    if any(name not in serial_results or serial_results[name]["count"] != 4
           or serial_results[name]["max_ms"] >= 200 or serial_results[name]["errors"] for name in OP_NAMES):
        failures.append("A serial operation took 200 ms or more, or failed.")
    pages = OP_NAMES[:3]
    intervals = seconds // 30
    for name, page_count, agent_count, teams_count in (
        ("burst", 100, 0, 0),
        ("steady", 500 * intervals, 100 * intervals, 10),
        ("burst500", 500, 0, 0),
        ("steady25", 500 * intervals, 25 * intervals, 10),
        ("overload", 0, 100, 0),
    ):
        case = report.get(name, {})
        if (sum(case.get(page, {}).get("count", 0) for page in pages) != page_count
                or (page_count and not all(case.get(page, {}).get("count") for page in pages))
                or any(case.get(operation, {}).get("count", 0) != count for operation, count in (
                    ("Screen", agent_count), ("Report run", agent_count), ("Teams card", teams_count),
                ))):
            failures.append(f"The {name} workload did not record every scheduled request.")
        if agent_count and any(item["errors"] for item in case.values()):
            failures.append(f"A request failed during the {name} workload.")
    for name, threshold in (("steady", "one second"), ("burst", "two seconds")):
        case = report.get(name, {})
        total = sum(case.get(page, {}).get("count", 0) for page in pages)
        under = sum(case.get(page, {}).get("under_target", 0) for page in pages)
        if not total or under * 100 < total * 95:
            failures.append(f"Fewer than 95% of {name} page requests finished under {threshold}.")
    return failures


def _discard_worker_output(stream):
    # Native access logging must not fill the startup pipe during the timed run.
    while stream.read(8192):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="second-shift:benchmark")
    parser.add_argument("--cpus", type=float, required=True)
    parser.add_argument("--memory-gib", type=int, required=True)
    parser.add_argument("--pool-size", type=int, default=8)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--listener", choices=_LISTENER_MODES, default="fixture",
                        help="start the application through the fixture or its native listener")
    parser.add_argument("--people", type=int, default=500)
    parser.add_argument("--agents", type=int, default=100)
    parser.add_argument("--burst", type=int, default=100)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--mvw", action="store_true", help="also measure 500 arrivals and 25 agents")
    parser.add_argument("--mixed-live", action="store_true", help="run a browser burst with concurrent live agent work")
    parser.add_argument("--quick", action="store_true", help="measure only the serial and 100-arrival cases")
    parser.add_argument("--require-targets", action="store_true", help="fail when a measured workload misses an MVW target")
    parser.add_argument("--population", type=int, default=0)
    parser.add_argument("--recorders", type=int, default=0)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.burst <= args.people or min(args.agents, args.pool_size, args.seconds, args.workers) < 1:
        parser.error("Choose positive workload counts and a burst no larger than the number of people.")
    if args.listener == "native-per-worker" and args.workers < 2:
        parser.error("The native per-worker listener requires at least two workers.")
    if args.listener != "fixture" and args.workers > 8:
        parser.error("The native listener supports at most eight workers.")
    if (not 0 <= args.population <= 50_000 or not 0 <= args.recorders <= 2_500 or args.seconds > 3600
            or (args.mvw and (args.people < 500 or args.agents < 25))
            or (args.profile and (args.mvw or args.recorders))
            or (args.mixed_live and (args.mvw or args.quick or args.profile or args.recorders))):
        parser.error("Use realistic workload counts and run the profiler and recorder load separately.")
    if args.require_targets and (not args.mvw or args.quick or args.recorders
                                 or (args.people, args.agents, args.burst) != (500, 100, 100)
                                 or args.population < 20000 or args.seconds < 120 or args.seconds % 30):
        parser.error("Release targets need 20,000 accounts, 500 people, 100 agents, a 100-person burst, "
                     "and at least 120 seconds in 30-second increments.")
    dsn = os.environ.get("SECOND_SHIFT_LOAD_DSN")
    if not dsn:
        parser.error("Set SECOND_SHIFT_LOAD_DSN for the disposable loopback PostgreSQL service.")
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    name = "second-shift-mvw-" + uuid.uuid4().hex[:12]
    with test_database(dsn) as (monitor_connection, database_name, isolated_dsn):
        command = [
            "docker", "run", "--rm", "-i", "--name", name, "--network", "host",
            "--cpus", str(args.cpus), "--memory", f"{args.memory_gib}g", "--memory-swap", f"{args.memory_gib}g",
            "--volume", f"{Path.cwd()}:/checkout:ro",
            "--volume", f"{output.parent}:/benchmark",
            "--workdir", "/checkout", *(("--user", "0:0") if args.profile else ()), "--entrypoint", "python", args.image,
            "-c", "from tools.mvw_benchmark import inside; inside()",
        ]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
            output_reader = None
            try:
                startup_options = [
                    isolated_dsn, 1 if args.profile else args.people, args.pool_size, args.profile,
                    args.cpus, args.memory_gib * 1024 ** 3, args.workers, args.population, args.recorders,
                ]
                if args.listener != "fixture":
                    startup_options.append(args.listener)
                process.stdin.write(json.dumps(startup_options) + "\n")
                process.stdin.close()
                startup = process.stdout.readline()
                if not startup:
                    raise RuntimeError("The local benchmark app could not start. Read the container error.")
                startup_payload = json.loads(startup)
                if args.listener != "fixture":
                    output_reader = Thread(target=_discard_worker_output, args=(process.stdout,), daemon=True)
                    output_reader.start()
                report = asyncio.run(measure_resources(startup_payload, args, monitor_connection, database_name))
                output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
                print(output)
            finally:
                subprocess.run(["docker", "stop", "--time", "10", name], check=False, stdout=subprocess.DEVNULL)
                if output_reader is not None:
                    output_reader.join(timeout=2)
    failures = target_failures(report, seconds=args.seconds) if args.require_targets else []
    for message in failures:
        print(message, file=sys.stderr)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
