#!/usr/bin/env python3
"""Checks the site. Works offline, from any folder, and changes nothing here.

Run it with ./check.py; it exits with 1 and names each fault it finds.
"""
import json, os, shutil, subprocess, sys, tempfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

SITE = "https://omasabdullah.github.io/"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
# A Git hook sets GIT_DIR and the like, which would point the temporary copy at the real repository.
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
ENV |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def run(*command, cwd):
    return subprocess.run(command, cwd=cwd, env=ENV, capture_output=True, text=True)


class Page(HTMLParser):
    """The elements of a page, each with its attributes and the text inside it."""

    def __init__(self, path):
        super().__init__()
        self.elements, self.open = [], []
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        element = {"tag": tag, "attrs": dict(attrs), "text": ""}
        self.elements.append(element)
        if tag not in VOID:
            self.open.append(element)

    def handle_endtag(self, tag):
        while any(e["tag"] == tag for e in self.open):
            if self.open.pop()["tag"] == tag:
                break

    def handle_data(self, data):
        for element in self.open:
            element["text"] += data

    def find(self, tag, **attrs):
        return [e for e in self.elements
                if e["tag"] == tag and all(e["attrs"].get(k) == v for k, v in attrs.items())]

    def json_ld(self):
        return [json.loads(e["text"]) for e in self.find("script", type="application/ld+json")]


def site_file(address, files):
    """The repository file that an address of this site serves, or None."""
    path = unquote(urlsplit(address).path).lstrip("/")
    return next((f for f in (path, f"{path.rstrip('/')}/index.html".lstrip("/")) if f in files), None)


def check_syntax(root, files):
    faults = []
    for name in files:
        if name.endswith((".js", ".mjs", ".cjs")):
            command = ("node", "--check", name)
        elif name.endswith((".sh", ".bash")):
            command = ("bash", "-n", name)
        else:
            continue
        result = run(*command, cwd=root)
        if result.returncode:
            faults.append(f"{name}: syntax error\n{result.stderr.strip()}")
    return faults


def check_site(root, files):
    faults = []
    linked = {}
    for name in files:
        if not name.endswith(".html"):
            continue
        page = Page(root / name)
        linked[name] = set()
        for element in page.elements:
            for attr in ("href", "src"):
                value = element["attrs"].get(attr)
                if value is None:
                    continue
                address = urljoin(SITE + name, value.strip())
                if urlsplit(address).netloc != urlsplit(SITE).netloc:
                    continue
                target = site_file(address, files)
                if target:
                    linked[name].add(target)
                else:
                    faults.append(f'{name}: {attr}="{value}" leads to no file')
        try:
            page.json_ld()
        except ValueError as error:
            faults.append(f"{name}: JSON-LD doesn't parse: {error}")

    listed = set()
    try:
        tree = ET.parse(root / "sitemap.xml")
        for loc in tree.iterfind(".//{*}loc"):
            address = (loc.text or "").strip()
            target = site_file(address, files) if address.startswith(SITE) else None
            if target:
                listed.add(target)
            else:
                faults.append(f"sitemap.xml: {address} has no file")
    except (OSError, ET.ParseError) as error:
        faults.append(f"sitemap.xml doesn't parse: {error}")

    posts = [name for name in files if name.startswith("posts/") and name.endswith(".html")]
    for name in posts:
        if name not in linked.get("index.html", ()):
            faults.append(f"{name}: not linked from index.html")
        if name not in listed:
            faults.append(f"{name}: not in sitemap.xml")
    if "index.html" not in files:
        return faults + ["index.html is missing"]
    latest = Page(root / "index.html").find("section", id="latest")
    if len(latest) != 1:
        faults.append('index.html: no single <section id="latest">')
    elif ("hidden" in latest[0]["attrs"]) == bool(posts):
        faults.append('index.html: <section id="latest"> must be hidden exactly while there are no posts')
    return faults


def check_new_post(root, files):
    """Runs new-post.sh in a temporary repository that has no remote."""
    nasty = "\"q\" 'q' & &amp; <b> </script> <!-- $HOME $(id) `id` \\n \\ é\nend"
    fields = ("headline", "title", "org", "email", "phone", "summary")
    values = {field: f"{field} {nasty}" for field in fields}
    date = "9999-12-31"
    faults = []

    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder)
        for name in files:
            (copy / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(root / name, copy / name)
        for command in (("git", "init", "-q"), ("git", "add", "-A")):
            result = run(*command, cwd=copy)
            if result.returncode:
                return [f"{' '.join(command)} failed in the temporary copy: {result.stderr.strip()}"]

        def new_post(day, *more):
            arguments = [part for field in fields for part in (f"--{field}", values[field])]
            return run("bash", "new-post.sh", "--date", day, "--slug", "check", *arguments, *more, cwd=copy)

        def state():
            return (run("git", "ls-files", "-s", cwd=copy).stdout,
                    {p: p.read_bytes() for p in copy.rglob("*") if p.is_file() and ".git" not in p.parts})

        before = state()
        for day in ("2026-02-30", "20260601", "../2026-06-01"):
            if new_post(day).returncode == 0 or state() != before:
                faults.append(f"new-post.sh: --date {day} isn't refused cleanly")

        # The last step that can fail before the post is complete: the commit.
        hook = copy / ".git/hooks/pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        if new_post(date, "--publish").returncode == 0 or state() != before:
            faults.append("new-post.sh: a failure midway leaves changes behind")

        result = new_post(date)
        if result.returncode:
            return faults + [f"new-post.sh failed:\n{result.stderr.strip()}"]
        copied = run("git", "ls-files", cwd=copy).stdout.splitlines()
        faults += [f"after new-post.sh: {fault}" for fault in check_site(copy, copied)]

        page, home = Page(copy / f"posts/{date}.html"), Page(copy / "index.html")
        try:
            data = page.json_ld()[0]
        except (ValueError, IndexError):
            data = {}
        dd = [e["text"] for e in page.find("dd")]
        read = {
            "title": ([e["text"] for e in page.find("title")], [values["headline"] + " · Omas Abdullah"]),
            "h1": ([e["text"] for e in page.find("h1")], [values["headline"]]),
            "description": ([e["attrs"].get("content") for e in page.find("meta", name="description")],
                            [values["summary"]]),
            "summary": ([e["text"] for e in page.find("p") if e["text"].startswith("summary ")],
                        [values["summary"]]),
            "contact details": (dd, [f"{values['title']} at {values['org']}", values["email"], values["phone"]]),
            "mail link": ([e["attrs"]["href"] for e in page.find("a") if e["text"] == values["email"]],
                          ["mailto:" + values["email"]]),
            "JSON-LD": ([data.get("jobTitle"), data.get("email"), data.get("telephone"),
                         data.get("worksFor", {}).get("name")],
                        [values["title"], "mailto:" + values["email"], values["phone"], values["org"]]),
            "homepage link": ([e["text"] for e in home.find("a", href=f"/posts/{date}.html")],
                              [values["headline"]]),
            "homepage lastmod": ([url.findtext("{*}lastmod") for url in ET.parse(copy / "sitemap.xml").iterfind("{*}url")
                                  if url.findtext("{*}loc") == SITE], [date]),
        }
        for place, (got, wanted) in read.items():
            if got != wanted:
                faults.append(f"new-post.sh: {place} reads back as {got!r}, not {wanted!r}")
    return faults


def main():
    root = Path(__file__).resolve().parent
    result = run("git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", cwd=root)
    if result.returncode:
        sys.exit(f"Can't list the repository's files: {result.stderr.strip()}")
    files = sorted({name for name in result.stdout.split("\0") if name and (root / name).is_file()})

    failed = False
    for title, check in (("Script syntax", check_syntax), ("Links, JSON-LD and sitemap", check_site),
                         ("new-post.sh", check_new_post)):
        faults = check(root, files)
        failed |= bool(faults)
        print(f"{'FAILED' if faults else 'ok'}: {title}", flush=True)
        for fault in faults:
            print(f"  {fault}", file=sys.stderr)
    sys.exit(failed)


if __name__ == "__main__":
    main()
