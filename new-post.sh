#!/usr/bin/env bash
# Create and link a new dated update page.
# Usage:
#   ./new-post.sh --date 2030-01-15 --slug example-update \
#     --headline "An example update" \
#     --title "Data Engineer" \
#     --org "Example Org" \
#     --email name@example.com \
#     --phone "+1-555-555-0100" \
#     --summary "Short note about what I'm building." [--publish]
set -euo pipefail
cd "$(dirname "$0")"

DATE="" SLUG="" HEADLINE="" TITLE="" ORG="" EMAIL="" PHONE="" SUMMARY="" PUBLISH="no"
while [ $# -gt 0 ]; do
  case "$1" in
    --date) DATE="$2"; shift 2;;
    --slug) SLUG="$2"; shift 2;;
    --headline) HEADLINE="$2"; shift 2;;
    --title) TITLE="$2"; shift 2;;
    --org) ORG="$2"; shift 2;;
    --email) EMAIL="$2"; shift 2;;
    --phone) PHONE="$2"; shift 2;;
    --summary) SUMMARY="$2"; shift 2;;
    --publish) PUBLISH="yes"; shift;;
    *) echo "Unknown arg: $1" >&2; exit 1;;
  esac
done

for v in DATE SLUG HEADLINE TITLE ORG EMAIL PHONE SUMMARY; do
  if [ -z "${!v}" ]; then echo "Missing required --$(echo "$v" | tr '[:upper:]' '[:lower:]')" >&2; exit 1; fi
done

# The date becomes a file name.
if ! [[ "$DATE" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] ||
   ! python3 -c 'import datetime, sys; datetime.date.fromisoformat(sys.argv[1])' "$DATE" 2>/dev/null; then
  echo "Not a real YYYY-MM-DD date: --date $DATE" >&2; exit 1
fi

POST="posts/${DATE}.html"
if [ -e "$POST" ]; then echo "Refusing to overwrite existing $POST" >&2; exit 1; fi

# Until the post is complete, any failure puts the files and the staging area back.
BACKUP="$(mktemp -d)"
trap 'rm -rf "$BACKUP"' EXIT
cp -p index.html sitemap.xml "$BACKUP/"
STAGED="$(git write-tree)"
undo() {
  rm -f "$POST"
  rmdir posts 2>/dev/null || true
  cp -pf "$BACKUP/index.html" "$BACKUP/sitemap.xml" .
  git read-tree "$STAGED" || true
  rm -rf "$BACKUP"
  echo "Failed: no post was made, and the files are as they were." >&2
}
trap undo EXIT

# Write the post page (visible text + schema.org JSON-LD), insert the homepage
# link (newest first) + sitemap entry, and bump the homepage's lastmod.
DATE="$DATE" HEADLINE="$HEADLINE" TITLE="$TITLE" ORG="$ORG" EMAIL="$EMAIL" \
PHONE="$PHONE" SUMMARY="$SUMMARY" python3 - <<'PY'
import html, json, os, re

names = ("DATE", "HEADLINE", "TITLE", "ORG", "EMAIL", "PHONE", "SUMMARY")
raw = {name: os.environ[name] for name in names}
# Safe in HTML text and in quoted attributes.
date, headline, title, org, email, phone, summary = (html.escape(raw[name]) for name in names)

def js(value):
    # A JSON string that can't end the <script> element it stands in.
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f"Expected exactly one {old.strip()!r}, found {text.count(old)}")
    return text.replace(old, new)

post = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{headline} &middot; Omas Abdullah</title>
  <meta name="description" content="{summary}">
  <link rel="canonical" href="https://omasabdullah.github.io/posts/{date}.html">
  <meta name="robots" content="index, follow">
  <link rel="stylesheet" href="/style.css">
  <script type="application/ld+json">
  {{
    "@context": "https://schema.org",
    "@type": "Person",
    "name": "Omas Abdullah",
    "url": "https://omasabdullah.github.io/posts/{date}.html",
    "jobTitle": {js(raw["TITLE"])},
    "email": {js("mailto:" + raw["EMAIL"])},
    "telephone": {js(raw["PHONE"])},
    "worksFor": {{ "@type": "Organization", "name": {js(raw["ORG"])} }},
    "sameAs": [ "https://github.com/omasabdullah" ]
  }}
  </script>
</head>
<body>
  <header>
    <p><a href="/">&larr; Omas Abdullah</a></p>
    <h1>{headline}</h1>
    <p class="meta"><time datetime="{date}">{date}</time></p>
  </header>

  <main>
    <article>
      <p>{summary}</p>

      <dl class="contact">
        <dt>Current role</dt>
        <dd>{title} at {org}</dd>
        <dt>Email</dt>
        <dd><a href="mailto:{email}">{email}</a></dd>
        <dt>Phone</dt>
        <dd>{phone}</dd>
      </dl>
    </article>
  </main>

  <footer>
    <p>&copy; Omas Abdullah &middot; <a href="https://github.com/omasabdullah">github.com/omasabdullah</a></p>
  </footer>
</body>
</html>
"""

# Homepage link; the section is hidden while there are no posts
with open("index.html", encoding="utf-8") as f:
    home = f.read()
marker = "<!-- POSTS:START -->\n"
li = f'        <li><span class="date">{date}</span><a href="/posts/{date}.html">{headline}</a></li>\n'
home = replace_once(home, marker, marker + li)
home = home.replace('<section id="latest" hidden>', '<section id="latest">')

# Sitemap entry + bump homepage lastmod to this date, never back to an older one
with open("sitemap.xml", encoding="utf-8") as f:
    sm = f.read()
sm, bumped = re.subn(r"(<loc>https://omasabdullah\.github\.io/</loc>\s*<lastmod>)([^<]+)(</lastmod>)",
                     lambda m: m[1] + max(m[2], date) + m[3], sm, count=1)
if not bumped:
    raise SystemExit("sitemap.xml has no lastmod for the homepage")
marker = "  <!-- SITEMAP:END -->"
entry = (f"  <url>\n    <loc>https://omasabdullah.github.io/posts/{date}.html</loc>\n"
         f"    <lastmod>{date}</lastmod>\n    <changefreq>monthly</changefreq>\n"
         f"    <priority>0.8</priority>\n  </url>\n")
sm = replace_once(sm, marker, entry + marker)

os.makedirs("posts", exist_ok=True)
for path, text in ((f"posts/{date}.html", post), ("index.html", home), ("sitemap.xml", sm)):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
print(f"Created {date} post, linked from homepage, added to sitemap.")
PY

git add -A "$POST" index.html sitemap.xml
if [ "$PUBLISH" = "yes" ]; then
  git commit -q -m "Add update for ${DATE}: ${HEADLINE}"
fi
trap 'rm -rf "$BACKUP"' EXIT

if [ "$PUBLISH" = "yes" ]; then
  git push
  echo "Published and pushed ${POST}."
else
  echo "Staged ${POST}. Review, then: git commit && git push"
fi
