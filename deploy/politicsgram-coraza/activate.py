"""Activate only the PoliticsGram API sidecar and roll back on failed checks."""

import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path("/opt/politicsgram-coraza")
DOMAIN = "api.politicsgram.com"
ORIGIN = "https://politicsgram.com"
UNIT = "politicsgram-coraza.service"
UNIT_PATH = Path("/etc/systemd/system") / UNIT
CONFIG = Path("/etc/caddy/Caddyfile")
PROXY_SNIPPET = CONFIG.with_name("politicsgram-coraza-proxy.caddy")


def run(*args):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE).stdout


def headers(url, *options):
    output = run("curl", "-sS", "--max-time", "15", "-D", "-", "-o", "/dev/null",
                 *options, url)
    lines = output.splitlines()
    status = int(lines[0].split()[1])
    fields = dict((name.lower(), value.strip()) for name, value in
                  (line.split(":", 1) for line in lines[1:] if ":" in line))
    return status, fields


def check_api(base, *options):
    assert headers(base + "/health", *options)[0] == 200, "API health check failed"
    status, fields = headers(base + "/health", *options, "-X", "BREW")
    assert status == 405 and fields.get("allow") == "GET, HEAD, POST, PUT, PATCH, DELETE, OPTIONS", (
        "Method guard check failed"
    )
    assert fields.get("cache-control") == "no-store", "Method guard cache control failed"
    status, fields = headers(base + "/messages/conversations", *options)
    assert status == 401 and fields.get("cache-control", "").startswith("no-store"), "Private-route check failed"
    status, fields = headers(base + "/auth/refresh", *options, "-X", "OPTIONS",
                             "-H", f"Origin: {ORIGIN}",
                             "-H", "Access-Control-Request-Method: POST",
                             "-H", "Access-Control-Request-Headers: content-type,x-wtp-browser-session")
    assert status == 200 and fields.get("access-control-allow-origin") == ORIGIN, "CORS origin check failed"
    assert "x-wtp-browser-session" in fields.get("access-control-allow-headers", "").lower(), "CORS preflight header check failed"
    status, fields = headers(base + "/auth/oauth/google/start", *options)
    assert status == 302 and urlsplit(fields.get("location", "")).hostname == "accounts.google.com", "OAuth redirect check failed"


def candidate(data, original_stat):
    with tempfile.NamedTemporaryFile(prefix=".Caddyfile-coraza-", dir=CONFIG.parent, delete=False) as file:
        file.write(data)
    os.chown(file.name, original_stat.st_uid, original_stat.st_gid)
    os.chmod(file.name, stat.S_IMODE(original_stat.st_mode))
    return Path(file.name)


def install_file(path, data, mode=0o644):
    with path.open("xb") as file:
        os.fchmod(file.fileno(), mode)
        file.write(data)


def change_api_site(original):
    sites = list(re.finditer(rb"(?m)^api\.politicsgram\.com[ \t]*\{[\s\S]*?^\}", original))
    if len(sites) != 1:
        raise RuntimeError("Expected exactly one PoliticsGram API site block")
    site = sites[0]
    replacement, count = re.subn(
        rb"(?m)^([ \t]*)reverse_proxy 127\.0\.0\.1:8014[ \t]*$",
        lambda match: match[1] + b"import " + os.fsencode(PROXY_SNIPPET.as_posix()),
        site[0],
    )
    if count != 1:
        raise RuntimeError("The PoliticsGram proxy block differs from the tested baseline")
    return original[:site.start()] + replacement + original[site.end():]


def activate(release):
    current = ROOT / "current"
    required_free = (current, UNIT_PATH, PROXY_SNIPPET)
    assert all(not os.path.lexists(path) for path in required_free), "A sidecar is already installed"
    source = release / "deploy/politicsgram-coraza"
    baseline = CONFIG.read_bytes()
    baseline_stat = CONFIG.stat()
    changed = change_api_site(baseline)
    backup = Path("/root/wtp-api-releases") / f"Caddyfile.before-coraza-{release.name[:12]}"
    install_file(backup, baseline, 0o600)
    draft = candidate(changed, baseline_stat)
    edge_changed = False
    try:
        install_file(PROXY_SNIPPET, (source / "edge-proxy.caddy").read_bytes())
        run("runuser", "-u", "caddy", "--", "caddy", "validate", "--config", str(draft), "--adapter", "caddyfile")
        current.symlink_to(release, target_is_directory=True)
        install_file(UNIT_PATH, (source / UNIT).read_bytes())
        run("systemctl", "daemon-reload")
        run("systemctl", "start", UNIT)
        check_api("http://127.0.0.1:18241", "-H", f"Host: {DOMAIN}",
                  "-H", "X-Forwarded-For: 127.0.0.1", "-H", "X-Forwarded-Proto: https")
        print("Isolated sidecar passed health, auth, OAuth and CORS checks.", flush=True)

        os.replace(draft, CONFIG)
        edge_changed = True
        run("systemctl", "reload", "caddy")
        sockets = ("ss", "-Htn", "state", "time-wait", "( sport = :18241 or dport = :18241 )")
        before = len(run(*sockets).splitlines())
        check_api(f"https://{DOMAIN}", "--resolve", f"{DOMAIN}:443:127.0.0.1")
        after = len(run(*sockets).splitlines())
        assert after > before, "The live gateway did not establish a new connection to Coraza"
        run("systemctl", "enable", UNIT)
        print("Live gateway is using the verified Coraza policy; direct fallback remains configured.", flush=True)
    except BaseException:
        if edge_changed:
            os.replace(candidate(baseline, baseline_stat), CONFIG)
            run("systemctl", "reload", "caddy")
        if UNIT_PATH.exists():
            run("systemctl", "disable", "--now", UNIT)
            UNIT_PATH.unlink()
            run("systemctl", "daemon-reload")
        current.unlink(missing_ok=True)
        PROXY_SNIPPET.unlink(missing_ok=True)
        raise
    finally:
        draft.unlink(missing_ok=True)


def update(release):
    current = ROOT / "current"
    previous = current.resolve(strict=True)
    assert current.is_symlink() and previous.parent == release.parent and previous != release
    assert UNIT_PATH.read_bytes() == (release / "deploy/politicsgram-coraza" / UNIT).read_bytes()
    assert os.fspath(PROXY_SNIPPET).encode() in CONFIG.read_bytes()
    original = PROXY_SNIPPET.read_bytes()
    original_stat = PROXY_SNIPPET.stat()

    def select(target):
        with tempfile.TemporaryDirectory(prefix=".switch-", dir=ROOT) as work:
            link = Path(work) / "current"
            link.symlink_to(target, target_is_directory=True)
            os.replace(link, current)

    new_snippet = (release / "deploy/politicsgram-coraza/edge-proxy.caddy").read_bytes()
    draft = candidate(new_snippet, original_stat)
    switched = False
    reloaded = False
    try:
        os.replace(draft, PROXY_SNIPPET)
        run("runuser", "-u", "caddy", "--", "caddy", "validate", "--config", str(CONFIG), "--adapter", "caddyfile")
        select(release)
        switched = True
        run("systemctl", "restart", UNIT)
        check_api("http://127.0.0.1:18241", "-H", f"Host: {DOMAIN}",
                  "-H", "X-Forwarded-For: 127.0.0.1", "-H", "X-Forwarded-Proto: https")
        run("systemctl", "reload", "caddy")
        reloaded = True
        check_api(f"https://{DOMAIN}", "--resolve", f"{DOMAIN}:443:127.0.0.1")
        print("Updated Coraza policy passed gateway and API checks.", flush=True)
    except BaseException:
        os.replace(candidate(original, original_stat), PROXY_SNIPPET)
        if switched:
            select(previous)
            run("systemctl", "restart", UNIT)
        if reloaded:
            run("systemctl", "reload", "caddy")
        raise
    finally:
        draft.unlink(missing_ok=True)


def main():
    release = Path(sys.argv[1]).resolve()
    assert release.parent == ROOT / "releases" and re.fullmatch(r"[0-9a-f]{64}", release.name)
    if sys.argv[2:] == ["--update"]:
        update(release)
    elif not sys.argv[2:]:
        activate(release)
    else:
        raise SystemExit("Usage: activate.py /opt/politicsgram-coraza/releases/<sha256> [--update]")


if __name__ == "__main__":
    main()
