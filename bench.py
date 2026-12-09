"""Run the three local HTTP servers against the same oha scenarios."""

import argparse
from collections import defaultdict
from datetime import datetime, timezone
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import platform
import resource
import socket
from statistics import median
import subprocess
import time


ROOT = Path(__file__).resolve().parent
BUILD = ROOT / ".build"
HOST = "127.0.0.1"
BODY = b'{"message":"hello"}'


def server_commands(port):
    return {
        "Python": [
            BUILD / "venv/bin/python", "-m", "uvicorn", "app:app",
            "--app-dir", ROOT / "python",
            "--host", HOST, "--port", str(port),
            "--workers", "1",
            "--interface", "asgi3", "--loop", "uvloop", "--http", "httptools",
            "--lifespan", "off", "--ws", "none", "--log-level", "error",
            "--no-access-log", "--no-server-header", "--no-proxy-headers",
        ],
        "Rust": [BUILD / "rust/release/compet-api-rust", str(port)],
        "C++": [BUILD / "compet-api-cpp", str(port)],
    }


def distinct_cores():
    groups = {}
    for cpu in sorted(os.sched_getaffinity(0)):
        topology = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list")
        group = topology.read_text().strip() if topology.exists() else str(cpu)
        groups.setdefault(group, cpu)
    cores = list(groups.values())
    if len(cores) < 2:
        raise RuntimeError("The benchmark needs separate CPU cores for server and client")
    return cores[0], cores[1:5]


def check_endpoint(server, port):
    connection = HTTPConnection(HOST, port, timeout=1)
    deadline = time.monotonic() + 5
    try:
        while True:
            if server.poll() is not None:
                raise RuntimeError(f"Server exited during startup ({server.returncode})")
            try:
                connection.connect()
                break
            except ConnectionRefusedError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)

        original_socket = connection.sock
        for _ in range(2):
            connection.request("GET", "/json")
            response = connection.getresponse()
            body = response.read()
            if (response.status, response.getheader("Content-Type"), body) != (
                200, "application/json", BODY
            ):
                raise RuntimeError(f"Unexpected response from server: {response.status}, {body!r}")
            if connection.sock is not original_socket:
                raise RuntimeError("Server closed the HTTP keep-alive connection")
    finally:
        connection.close()


def launch_load(port, cpus, seconds, connections, rate):
    command = [
        "taskset", "-c", ",".join(map(str, cpus)),
        BUILD / "oha", "--no-tui", "--output-format", "json",
        "--http-version", "1.1", "--disable-compression", "-r", "0",
        "-z", f"{seconds}s", "-w", "-t", "2s", "-c", str(connections),
    ]
    if rate is not None:
        command.extend(["-q", str(rate), "--latency-correction"])
    result = subprocess.run(
        [*command, f"http://{HOST}:{port}/json"],
        env={**os.environ, "TOKIO_WORKER_THREADS": str(len(cpus))},
        check=True, capture_output=True, text=True, timeout=seconds + 10,
    )
    return json.loads(result.stdout)


def process_cpu(pid):
    stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(stat[11]) + int(stat[12])) / os.sysconf("SC_CLK_TCK")


def child_cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def measure(command, port, server_cpu, client_cpus, seconds, warmup, connections, rate):
    server = subprocess.Popen(["taskset", "-c", str(server_cpu), *command], cwd=ROOT)
    try:
        check_endpoint(server, port)
        if warmup:
            launch_load(port, client_cpus, warmup, connections, rate)
        before_server = process_cpu(server.pid)
        before_client = child_cpu()
        start = time.monotonic()
        raw = launch_load(port, client_cpus, seconds, connections, rate)
        elapsed = time.monotonic() - start
        server_cpu_pct = 100 * (process_cpu(server.pid) - before_server) / elapsed
        client_cpu_pct = 100 * (child_cpu() - before_client) / elapsed
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()

    statuses = raw["statusCodeDistribution"]
    successful = statuses.get("200", 0)
    if set(statuses) == {"200"} and raw["summary"]["totalData"] != successful * len(BODY):
        raise RuntimeError("Load test response bytes do not match the expected body size")
    return {
        "http_200": successful,
        "http_errors": sum(statuses.values()) - successful,
        "transport_errors": sum(raw["errorDistribution"].values()),
        "successful_rps": successful / raw["summary"]["total"],
        "latency_ms": {key: value * 1000 for key, value in raw["latencyPercentiles"].items()},
        "server_cpu_pct": round(server_cpu_pct, 1),
        "client_cpu_pct": round(client_cpu_pct, 1),
        "oha": raw,
    }


def summarize(samples):
    groups = defaultdict(list)
    for run in samples:
        groups[run["language"], run["connections"], run["target_rps"]].append(run)

    summary = []
    for (language, connections, rate), runs in groups.items():
        rps = [run["successful_rps"] for run in runs]
        summary.append({
            "language": language,
            "connections": connections,
            "target_rps": rate,
            "successful_rps_median": round(median(rps), 1),
            "successful_rps_range": [round(min(rps), 1), round(max(rps), 1)],
            "latency_ms_median": {
                key: round(median(run["latency_ms"][key] for run in runs), 4)
                for key in ("p50", "p95", "p99")
            },
            "http_200": sum(run["http_200"] for run in runs),
            "http_errors": sum(run["http_errors"] for run in runs),
            "transport_errors": sum(run["transport_errors"] for run in runs),
            "server_cpu_pct_median": round(median(run["server_cpu_pct"] for run in runs), 1),
            "client_cpu_pct_median": round(median(run["client_cpu_pct"] for run in runs), 1),
        })
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=4)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--connections", type=int, nargs="*", default=[1, 32, 128])
    parser.add_argument("--rates", type=int, nargs="*", default=[5000, 25000, 75000])
    parser.add_argument("--rate-connections", type=int, default=128)
    parser.add_argument("--output", type=Path, default=ROOT / "results/loopback.json")
    args = parser.parse_args()
    positive_values = [args.seconds, args.rounds, args.rate_connections, *args.connections, *args.rates]
    if min(positive_values) < 1 or args.warmup < 0 or not (args.connections or args.rates):
        parser.error("Use positive scenario, duration and round values and a nonnegative warmup")

    server_cpu, client_cpus = distinct_cores()
    cpu_info = Path("/proc/cpuinfo").read_text().splitlines()
    model = next(line.split(":", 1)[1].strip() for line in cpu_info if line.startswith("model name"))
    with socket.socket() as temporary_socket:
        temporary_socket.bind((HOST, 0))
        port = temporary_socket.getsockname()[1]

    scenarios = [(connections, None) for connections in args.connections]
    scenarios.extend((args.rate_connections, rate) for rate in args.rates)
    samples = []
    report = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(),
        "cpu_model": model,
        "server_cpu": server_cpu,
        "client_cpus": client_cpus,
        "duration_seconds": args.seconds,
        "warmup_seconds": args.warmup,
        "rounds": args.rounds,
        "python": subprocess.check_output([BUILD / "venv/bin/python", "--version"], text=True).strip(),
        "oha": subprocess.check_output([BUILD / "oha", "--version"], text=True).strip(),
        "samples": samples,
    }
    commands = server_commands(port)
    languages = list(commands)
    args.output.parent.mkdir(parents=True, exist_ok=True)

    for round_index in range(args.rounds):
        for connections, rate in scenarios:
            order = round_index % len(languages)
            for language in languages[order:] + languages[:order]:
                sample = measure(
                    commands[language], port, server_cpu, client_cpus,
                    args.seconds, args.warmup, connections, rate,
                )
                samples.append({
                    "round": round_index + 1,
                    "language": language,
                    "connections": connections,
                    "target_rps": rate,
                    **sample,
                })
                args.output.write_text(json.dumps(report, indent=2) + "\n")
                scenario = f"{rate} req/s" if rate else f"{connections} connections"
                errors = sample["http_errors"] + sample["transport_errors"]
                print(
                    f'Round {round_index + 1} | {scenario} | {language} | '
                    f'{sample["successful_rps"]:.0f} req/s | '
                    f'p99 {sample["latency_ms"]["p99"]:.3f} ms | {errors} errors',
                    flush=True,
                )

    report["summary"] = summarize(samples)
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
