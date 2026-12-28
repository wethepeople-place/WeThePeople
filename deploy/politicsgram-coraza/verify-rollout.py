"""Prove log privacy, API compatibility and failover with synthetic traffic."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
from pathlib import Path
from shutil import copyfile


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "staging/politicsgram-coraza"))
from verify import ApiFixture, check_body, request, verify_requests, wait_for_stage  # noqa: E402


class ForwardingFixture(ApiFixture):
    def do_HEAD(self):
        self.reply(200)

    do_PUT = do_PATCH = do_DELETE = ApiFixture.do_POST

    def do_BREW(self):
        self.reply(405, {"Allow": "GET"})

    def do_GET(self):
        if self.path == "/fixture/forwarding":
            data = json.dumps({
                "client": self.headers.get("X-Forwarded-For"),
                "scheme": self.headers.get("X-Forwarded-Proto"),
                "host": self.headers.get("Host"),
            }).encode()
            self.reply(200, {"Content-Type": "application/json"}, data)
        else:
            super().do_GET()


def free_ports():
    with socket.socket() as first, socket.socket() as second:
        first.bind(("127.0.0.1", 0))
        second.bind(("127.0.0.1", 0))
        return first.getsockname()[1], second.getsockname()[1]


def stop(process):
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=10)


def start(resources, binary, config, env, logfile):
    stream = resources.enter_context(logfile.open("wb"))
    process = subprocess.Popen(
        [binary, "run", "--config", str(config), "--adapter", "caddyfile"],
        env=env, stdout=stream, stderr=subprocess.STDOUT,
    )
    resources.callback(stop, process)
    return process


def verify_telemetry(logfile, offset, secrets):
    for _ in range(95):
        raw = logfile.read_text(encoding="utf-8")
        assert all(secret not in raw for secret in secrets), "Synthetic private data reached the log"
        # A fatal startup exit may emit a plain-text error before Caddy configures logging.
        events = [json.loads(line) for line in raw[offset:].splitlines() if line.startswith("{")]
        detection_matches = 0
        guard_matches = 0
        for event in events:
            assert event.get("logger") == "http.handlers.waf.rule_ids", "Unexpected logger output"
            assert event.get("msg") == "coraza_rule_counts"
            assert set(event) == {"logger", "level", "ts", "msg", "counts"}
            counts = event["counts"]
            assert counts and all(key.isdecimal() and isinstance(val, int) and val > 0
                                  for key, val in counts.items())
            assert "911100" not in counts, "CRS rejected the method allowlist for a normal fixture request"
            detection_matches += counts.get("105001", 0)
            guard_matches += counts.get("105002", 0)
        if detection_matches == 3 and guard_matches == 1:
            return
        assert detection_matches <= 3 and guard_matches <= 1, (
            f"Unexpected rule counts: detection={detection_matches}, guard={guard_matches}"
        )
        time.sleep(0.25)
    raise AssertionError("No complete rule-count window was emitted")


def main():
    binary = str(Path(sys.argv[1]).resolve())
    with ExitStack() as stack:
        work = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        fixture = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), ForwardingFixture))
        threading.Thread(target=fixture.serve_forever, daemon=True).start()
        stack.callback(fixture.shutdown)
        sidecar_port, edge_port = free_ports()
        env = {
            **os.environ,
            "XDG_CONFIG_HOME": str(work),
            "XDG_DATA_HOME": str(work),
            "PG_WAF_PORT": str(sidecar_port),
            "PG_WAF_UPSTREAM_PORT": str(fixture.server_port),
            "PG_WAF_EDGE_TARGET": f"127.0.0.1:{sidecar_port}",
            "PG_WAF_FALLBACK": f"127.0.0.1:{fixture.server_port}",
        }
        app = work / "politicsgram-coraza"
        app.mkdir()
        limits = copyfile(HERE.parent / "politicsgram-api-request-limits.caddy",
                          work / "politicsgram-api-request-limits.caddy")
        config = (HERE / "Caddyfile").read_text(encoding="utf-8")
        canary = (
            '\n\t\t\tSecRule REQUEST_HEADERS:X-PoliticsGram-WAF-Probe "@beginsWith staging-check" '
            '"id:105001,phase:1,deny,status:403,log,noauditlog,'
            "msg:'Synthetic verification',logdata:'%{MATCHED_VAR}'\""
        )
        anchor = "SecRequestBodyLimitAction ProcessPartial"
        assert config.count(anchor) == 1
        (app / "Caddyfile").write_text(config.replace(anchor, anchor + canary), encoding="utf-8")
        proxy = copyfile(HERE / "edge-proxy.caddy", work / "edge-proxy.caddy")
        (work / "Edgefile").write_text(
            "{\n\tadmin off\n}\n"
            f"http://:{edge_port} {{\n\tbind 127.0.0.1\n\troute {{\n"
            f"\t\timport {limits}\n\t\timport {proxy}\n\t}}\n}}\n", encoding="utf-8")

        waf_log = work / "coraza.log"
        diagnostic = app / "Validatefile"
        diagnostic.write_text((app / "Caddyfile").read_text(encoding="utf-8").replace(
            "output discard", "output stderr",
        ), encoding="utf-8")
        validation = subprocess.run(
            [binary, "validate", "--config", str(diagnostic), "--adapter", "caddyfile"],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        if validation.returncode:
            raise RuntimeError(f"Fixture configuration validation failed:\n{validation.stdout}")
        sidecar = start(stack, binary, app / "Caddyfile", env, waf_log)
        try:
            wait_for_stage(sidecar, sidecar_port)
        except RuntimeError as exc:
            raise RuntimeError(f"{exc}\n{waf_log.read_text(encoding='utf-8')}") from exc
        log_offset = len(waf_log.read_text(encoding="utf-8"))
        edge_log = work / "edge.log"
        edge = start(stack, "/usr/bin/caddy", work / "Edgefile", env, edge_log)
        try:
            wait_for_stage(edge, edge_port)
        except RuntimeError as exc:
            raise RuntimeError(f"{exc}\n{edge_log.read_text(encoding='utf-8')}") from exc
        verify_requests(edge_port)
        for method in ("HEAD", "PUT", "PATCH", "DELETE"):
            assert request(edge_port, method, "/health")[0] == 200, f"{method} failed"
        status, headers, _ = request(edge_port, "BREW", "/health")
        assert status == 405 and headers.get("allow") == "GET, HEAD, POST, PUT, PATCH, DELETE, OPTIONS"
        assert headers.get("cache-control") == "no-store"

        status, _, body = request(edge_port, "GET", "/fixture/forwarding", headers={
            "Host": "api.politicsgram.com",
            "X-Forwarded-For": "192.0.2.10",
        })
        assert status == 200 and json.loads(body) == {
            "client": "127.0.0.1", "scheme": "http", "host": "api.politicsgram.com",
        }
        status, _, body = request(sidecar_port, "GET", "/fixture/forwarding", headers={
            "Host": "api.politicsgram.com",
            "X-Forwarded-For": "192.0.2.11",
            "X-Forwarded-Proto": "https",
        })
        assert status == 200 and json.loads(body) == {
            "client": "192.0.2.11", "scheme": "https", "host": "api.politicsgram.com",
        }

        secrets = ["STAGE_COOKIE_ONLY", "STAGE_BEARER_ONLY", "STAGE_QUERY_ONLY",
                   "STAGE_BODY_ONLY", "STAGE_HEADER_ONLY"]
        check_body(edge_port, "/auth/login?token=" + secrets[2], "application/json",
                   json.dumps({"credential": secrets[3]}).encode(), headers={
                       "Cookie": "fixture=" + secrets[0],
                       "Authorization": "Bearer " + secrets[1],
                       "X-PoliticsGram-WAF-Probe": "staging-check-" + secrets[4],
                   })
        verify_telemetry(waf_log, log_offset, secrets)
        stop(sidecar)
        assert request(edge_port, "GET", "/health")[0] == 200, "Primary failure did not fall back"
        status, headers, _ = request(edge_port, "BREW", "/health")
        assert status == 405 and headers.get("allow") == "GET", "Fallback API method handling changed"
        check_body(edge_port, "/auth/login", "application/json", b'{"fixture":"fallback"}')

    print("Rule counts only: three detections, one method denial, no synthetic secret values.")
    print("Proxy fixture, trusted client IP, body limits, and direct fallback passed.")


if __name__ == "__main__":
    main()
