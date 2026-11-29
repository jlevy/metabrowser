"""Single-host cold-request decomposition and browser attribution, outside release ledgers."""
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

repo = Path(os.environ["GITHUB_WORKSPACE"])
work = Path(os.environ["RUNNER_TEMP"]) / "mb-release-comparison"
out = work / "evidence"
clock = lambda: time.monotonic_ns() / 1e6


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run(side, case, trial, browser):
    label = f"{'browser' if browser else 'backend'}-{trial}-{side}-{case}"
    print(label, flush=True)
    output = out / label
    port = free_port()
    origin = f"http://127.0.0.1:{port}"
    env = {
        **os.environ,
        "METABROWSER_RECORD_RECENT": "0",
        "ATTR_CASE": case,
    }
    if browser:
        env["METABROWSER_DEBUG"] = "1"
        env["METABROWSER_INVENTORY_PROVIDER"] = "python"
    if case == "noorigin":
        env["METABROWSER_ORIGIN_STORE"] = "0"
    cmd = [str(work / f"{side}-env/bin/metab"), str(work / "project-10"), "--port", str(port), "--no-open"]
    serving_start = clock()
    with output.with_suffix(".log").open("w") as log:
        proc = subprocess.Popen(cmd, cwd=work / "project-10" if browser else work, stdout=log, stderr=log, env=env, start_new_session=True)
        rows = []

        def get(path, timeout=7):
            start = clock()
            with urlopen(origin + path, timeout=timeout) as response:
                received = clock()
                body = response.read()
                finish = clock()
                rows.append(dict(path=path, start=start, header_ms=received-start,
                                 total_ms=finish-start, server=response.headers.get("server-timing"),
                                 length=len(body)))
                return body
        try:
            path = "/api/routes" if browser else "/api/tree?depth=0"
            deadline = time.monotonic() + 25
            while True:
                try:
                    get(path)
                    break
                except (URLError, TimeoutError, ConnectionError):
                    if proc.poll() is not None or time.monotonic() >= deadline:
                        raise
                    time.sleep(.01)
            ready = clock()
            if browser:
                cmd = [
                    "xvfb-run", "-a", "-s", "-screen 0 1920x1200x24", "node",
                    str(repo / "explorations/performance-loop/capture-browser.js"),
                    "--headed", "--chrome", "/usr/bin/google-chrome", "--width", "1600",
                    "--height", "1040", "--probe", str(work / "candidate/explorations/performance-loop/probe.js"),
                    "--url", origin + "/view/?measurement_run_id=" + secrets.token_hex(16),
                    "--output", str(output.with_suffix(".profile.json")),
                ]
                subprocess.run(cmd, check=True, env={**os.environ, "ATTR_CASE":case, "ATTR_COVERAGE":str(int(case=="default" and trial==1))}, stdout=log, stderr=log)
                profile = json.loads(output.with_suffix(".profile.json").read_text())
                print(label, "ttfb", profile["ttfb_ms"], "p95", profile["interaction_p95_ms"], "max", profile["interaction_max_ms"], "map", profile["attribution"]["firstMap"], flush=True)
                if case == "default" and trial == 1:
                    import gzip
                    for nodes in (1200, 2400, 4000):
                        body = get(f"/api/rollup?path=&depth=max&top=max&ext_rank=dual&encoding=compact&nodes={nodes}", timeout=60)
                        (out / f"project10-nodes-{nodes}.json.gz").write_bytes(gzip.compress(body))
            else:
                if path.endswith("depth=0"):
                    first = get("/api/tree")
                    before_ps = clock()
                    subprocess.run(["ps","-o","rss=","-p",str(proc.pid)], check=True, stdout=subprocess.PIPE)
                    rows.append(dict(path="ps", start=before_ps, total_ms=clock()-before_ps))
                    second = get("/api/tree")
                    first_row = clock()-ready
                    if not json.loads(first)["tree"] or not json.loads(second)["tree"]:
                        raise ValueError("missing root rows")
                # Benchmark Chrome navigated about 830 ms after HTTP readiness.
                time.sleep(max(0, (ready + 830 - clock()) / 1000))
                get("/view/")
                get("/view/")
            record = dict(side=side, case=case, trial=trial, mode="browser" if browser else "backend",
                          ready_ms=ready-serving_start, ready=ready, requests=rows)
            if not browser and path.endswith("depth=0"):
                record["first_row_ms"]=first_row
            output.with_suffix(".requests.json").write_text(json.dumps(record))
        finally:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
        if "ATTR_SPANS" in env and not Path(env["ATTR_SPANS"]).stat().st_size:
            raise ValueError("instrumented run did not capture spans")


def browser_trial(case, trial):
    label = f"browser-{trial}-candidate-{case}"
    for attempt in range(1, 3):
        try:
            run("candidate", case, trial, True)
            return True
        except subprocess.CalledProcessError:
            if "trusted input count differs from the controlled CDP pulse count" not in (out / (label + ".log")).read_text():
                raise
            for artifact in out.glob(label + ".*"):
                artifact.rename(out / f"rejected-{attempt}-{artifact.name}")
            print(f"{label}: retained rejected controlled-input capture {attempt}", flush=True)
    return False


if __name__ == "__main__":
    if sys.argv[1] == "backend":
        for trial in range(1, 4):
            cases = [("control","default"),("candidate","default"),("control","trace"),("candidate","trace"),
                     ("candidate","nohistory"),("candidate","noorigin"),("candidate","nohead")]
            # nohead's requests must match candidate trace before its shell request.
            if trial % 2 == 0:
                cases.reverse()
            for side, case in cases:
                run(side,case,trial,False)
    else:
        browser_trial("default",0)
        incomplete = []
        cases = [
            ("default", "nomap", "pendingflat", "staticpending"),
            ("nomap", "staticpending", "default", "pendingflat"),
            ("staticpending", "pendingflat", "nomap", "default"),
            ("pendingflat", "default", "staticpending", "nomap"),
        ]
        for trial, order in enumerate(cases, 1):
            for case in order:
                if not browser_trial(case, trial):
                    incomplete.append((case, trial))
        if incomplete:
            raise RuntimeError(f"missing complete diagnostic captures: {incomplete}")
