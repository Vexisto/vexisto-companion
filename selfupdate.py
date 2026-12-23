"""Program update from the public repository, installed only after the player's yes. Data and settings are never touched."""
import hashlib, json, os, re, shutil, urllib.request

BUILD = 5  # raised by make_release.py at every published version
BASE = "https://raw.githubusercontent.com/Vexisto/vexisto-companion/main/"
ALLOWED = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_ ]*\.(py|pyw|bat)")  # code only, plain names: no data, icon or folders
KEPT = ("COPY", "EDITION")  # lines of overlay.pyw that say whose copy this is

def fetch(name, base=BASE):
    request = urllib.request.Request(base + urllib.request.quote(name), headers={"User-Agent": "VexistoCompanion", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(request, timeout=20) as answer:
        return answer.read(5_000_000)

def check(base=BASE):
    """(build, notes, files) of a newer published version, or None."""
    info = json.loads(fetch("version.json", base).decode("utf-8"))
    build = int(info["build"])
    return (build, str(info.get("notes", "")), dict(info["files"])) if build > BUILD else None

def look(box, base=BASE):
    """For a background thread: puts a newer version in the queue; no network or a broken answer is not news."""
    try:
        found = check(base)
        if found:
            box.put(found)
    except Exception:
        pass

def keep_identity(old, new):
    for key in KEPT:
        line = re.compile(rb"^" + key.encode() + rb" = [^\r\n]*", re.M)
        mine = line.search(old)
        if mine:
            new, found = line.subn(lambda m: mine.group(0), new, 1)
            if not found:
                raise ValueError(f"the new overlay.pyw has no {key} line")
    return new

def install(files, here, backup, base=BASE):
    """All or nothing: download and verify everything, save the old files, then replace."""
    ready = {}
    for name, digest in files.items():
        if not ALLOWED.fullmatch(name):
            raise ValueError(f"unexpected file name: {name}")
        data = fetch(name, base)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"{name} does not match the version list (try again in a few minutes)")
        path = os.path.join(here, name)
        if name == "overlay.pyw":
            with open(path, "rb") as f:
                data = keep_identity(f.read(), data)
        if not name.endswith(".bat"):
            compile(data, name, "exec")
        ready[name] = data
    shutil.rmtree(backup, ignore_errors=True)
    os.makedirs(backup)
    done = []
    for name in ready:
        if os.path.exists(os.path.join(here, name)):
            shutil.copy2(os.path.join(here, name), os.path.join(backup, name))
    try:
        for name, data in ready.items():
            path = os.path.join(here, name)
            with open(path + ".new", "wb") as f:
                f.write(data)
            os.replace(path + ".new", path)
            done.append(name)
    except OSError:
        for name in done:  # put the old version back
            old = os.path.join(backup, name)
            shutil.copy2(old, os.path.join(here, name)) if os.path.exists(old) else os.remove(os.path.join(here, name))
        raise
    finally:
        for name in ready:
            if os.path.exists(os.path.join(here, name + ".new")):
                os.remove(os.path.join(here, name + ".new"))
