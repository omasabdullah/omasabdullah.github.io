# omasabdullah.github.io

Personal website for Omas Abdullah, served at <https://omasabdullah.github.io/>.

Static HTML, no build step. Pages are deployed from the `master` branch root by GitHub Pages.

## Projects

- `/` — personal page and dated updates (see below).

## Adding an update

Use the helper script to publish a new dated update. It creates the post page,
links it from the homepage, and adds it to `sitemap.xml`:

```bash
./new-post.sh \
  --date 2030-01-15 \
  --slug example-update \
  --headline "An example update" \
  --title "Data Engineer" \
  --org "Example Org" \
  --email name@example.com \
  --phone "+1-555-555-0100" \
  --summary "A short note about what I'm building."
```

Add `--publish` to commit and push automatically. Otherwise the script just
stages the changes for you to review.

## Checking a change

Run `./check.py` before you publish. It checks script syntax, links, the sitemap
and `new-post.sh`, needs only git, bash, Node.js and Python 3, and changes nothing.
