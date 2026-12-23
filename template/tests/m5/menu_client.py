#!/usr/bin/env python3
"""menu_client.py ACTION [ARGS]   Press the menu's buttons the way the page does (tests only).

  drives                         the copy targets the menu offers (path, refused)
  copy TARGET [--shareable]      "Copy this drive" to TARGET, everything that fits; waits for the job
  updater [--take-over]          "Set up an updating computer"; waits for the job
  state                          this computer's updater state as the menu sees it
Talks to http://127.0.0.1:8080 with the page's own token. Prints the job's end state and its last lines.
"""
import json, re, sys, time, urllib.request

U = "http://127.0.0.1:8080"


def get(path):
    return urllib.request.urlopen(U + path, timeout=120).read().decode()


def post(path, body, token):
    r = urllib.request.Request(U + path, json.dumps(body).encode(),
                               {"Content-Type": "application/json", "X-SD-Token": token})
    return json.load(urllib.request.urlopen(r, timeout=120))


def token(page):
    return json.loads(re.search(r"const TOKEN=(\"[^\"]+\")", get(page))[1])


def wait(kind, secs):
    for _ in range(secs // 5):
        j = json.loads(get("/api/drive/state"))["job"]
        if j.get("kind") == kind and j.get("state") != "running":
            break
        time.sleep(5)
    print("JOB", j.get("kind"), j.get("state"), j.get("rc"))
    print("\n".join("  " + l for l in j.get("log", [])[-12:]))
    return j.get("state") == "done"


def main():
    a = sys.argv[1:]
    if a[0] == "drives":
        for d in json.loads(get("/api/drive/state"))["drives"]:
            print("DRIVE", d["path"], "refused:", d.get("refused"))
        return 0
    if a[0] == "state":
        print(json.dumps(json.loads(get("/api/drive/state"))["updater"]))
        return 0
    if a[0] == "copy":
        t = token("/copy")
        opts = json.loads(get("/api/drive/options?target=" + urllib.parse.quote(a[1])))
        sh = "--shareable" in a
        fits = [o for o in opts.get("options", []) if o["shareable"] == sh and o["fits"]]
        if not fits:
            print("NO OPTION", opts); return 1
        o = fits[-1]                                       # the largest that fits
        print("OPTION", o["profile"], o["name"], "items", o["items"], "left out", o["left"])
        r = post("/api/drive/copy", {"target": a[1], "shareable": sh, "profile": o["profile"]}, t)
        if r.get("error"):
            print("ERROR", r); return 1
        return 0 if wait("copy", 1800) else 1
    if a[0] == "updater":
        t = token("/updater")
        r = post("/api/drive/updater", {"take_over": "--take-over" in a}, t)
        if r.get("error"):
            print("ERROR", r); return 1
        return 0 if wait("updater", 2400) else 1


if __name__ == "__main__":
    import urllib.parse
    sys.exit(main())
