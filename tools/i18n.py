#!/usr/bin/env python3
"""Generate the static French and German pages (fr/index.html, de/index.html) from index.html.

index.html is the single source: English in the HTML, French and German strings in the
META and T objects of its inline script. Each language gets its own URL with its own
<html lang>, title, description, canonical and Open Graph tags, so search engines index all
three (hreflang needs one canonical URL per language; ?lang= in the query string did not
give that). The inline script is copied byte for byte, so one CSP hash covers every page.

    python3 tools/csp.py && python3 tools/i18n.py   # after any edit to index.html
    python3 tools/i18n.py --check                   # exit 1 if fr/ or de/ is stale (CI)
"""
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BASE = "https://ostertagmatthieu-dev.github.io/"

# Strings that live in <head> only. Body strings come from T in index.html.
HEAD = {
    "fr": {
        "title": "Matthieu Ostertag — World models pour machines industrielles",
        "og_desc": "World models pour machines industrielles : dynamique latente conditionnée par les commandes et transfert entre machines.",
        "locale": "fr_FR",
        "skip": "Aller au contenu",
    },
    "de": {
        "title": "Matthieu Ostertag — World Models für Industriemaschinen",
        "og_desc": "World Models für Industriemaschinen: befehlskonditionierte latente Dynamik und Transfer zwischen Maschinen.",
        "locale": "de_DE",
        "skip": "Zum Inhalt springen",
    },
}
LOCALES = {"en": "en_GB", "fr": "fr_FR", "de": "de_DE"}


def js_object(src, name):
    """Evaluate `var NAME = {...};` from the inline script with Node and return it as a dict."""
    m = re.search(r"\n  var " + name + r" = (\{.*?\n  \});", src, re.S)
    if not m:
        sys.exit(f"var {name} not found in index.html")
    out = subprocess.run(["node", "-e", "process.stdout.write(JSON.stringify(" + m.group(1) + "))"],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def sub1(pattern, repl, text):
    new, n = re.subn(pattern, repl, text, count=1, flags=re.S)
    if n != 1:
        sys.exit(f"pattern not found: {pattern[:70]}")
    return new


def attr(value):
    return value.replace("&", "&amp;").replace('"', "&quot;")


def translate_body(html, dict_):
    """Replace the inner HTML of every element carrying data-i18n="key" (balanced tags)."""
    out, pos = [], 0
    opener = re.compile(r'<([a-zA-Z][a-zA-Z0-9]*)\b[^>]*\sdata-i18n="([A-Za-z0-9]+)"[^>]*>')
    while True:
        m = opener.search(html, pos)
        if not m:
            out.append(html[pos:])
            break
        tag, key = m.group(1), m.group(2)
        start = m.end()
        depth, i = 1, start
        tag_re = re.compile(r"<(/?)" + tag + r"\b[^>]*>", re.I)
        while depth:
            t = tag_re.search(html, i)
            if not t:
                sys.exit(f"unbalanced <{tag} data-i18n={key}>")
            depth += -1 if t.group(1) else 1
            i = t.end()
        end = t.start()
        out.append(html[pos:start])
        out.append(dict_[key] if key in dict_ else html[start:end])
        out.append(html[end:i])
        pos = i
    html = "".join(out)
    for kind, name in (("alt", "alt"), ("aria", "aria-label")):
        def fix(m):
            key = m.group(2)
            if key not in dict_:
                return m.group(0)
            return re.sub(r'\s' + name + r'="[^"]*"', " " + name + '="' + attr(dict_[key]) + '"', m.group(0), count=1)
        html = re.sub(r'<([a-zA-Z]+)\b[^>]*\sdata-i18n-' + kind + r'="([A-Za-z0-9]+)"[^>]*>', fix, html)
    return html


def build(src, lang, meta, T):
    h = HEAD[lang]
    url = BASE + lang + "/"
    head, rest = src.split("</head>", 1)
    body, script = rest.split("\n<script>", 1)

    head = sub1(r'<html lang="en">', f'<html lang="{lang}">', head)
    head = sub1(r"<title>.*?</title>", f"<title>{h['title']}</title>", head)
    head = sub1(r'<meta name="description" content="[^"]*">', f'<meta name="description" content="{attr(meta[lang])}">', head)
    head = sub1(r'<link rel="canonical" href="[^"]*">', f'<link rel="canonical" href="{url}">', head)
    head = sub1(r'<meta property="og:title" content="[^"]*">', f'<meta property="og:title" content="{attr(h["title"])}">', head)
    head = sub1(r'<meta property="og:description" content="[^"]*">', f'<meta property="og:description" content="{attr(h["og_desc"])}">', head)
    head = sub1(r'<meta property="og:url" content="[^"]*">', f'<meta property="og:url" content="{url}">', head)
    locs = [f'<meta property="og:locale" content="{LOCALES[lang]}">'] + [
        f'<meta property="og:locale:alternate" content="{LOCALES[l]}">' for l in ("en", "fr", "de") if l != lang]
    head = sub1(r'<meta property="og:locale" content="[^"]*">\n<meta property="og:locale:alternate" content="[^"]*">\n<meta property="og:locale:alternate" content="[^"]*">',
                "\n".join(locs), head)
    head = sub1(r'<meta name="twitter:title" content="[^"]*">', f'<meta name="twitter:title" content="{attr(h["title"])}">', head)
    head = sub1(r'<meta name="twitter:description" content="[^"]*">', f'<meta name="twitter:description" content="{attr(h["og_desc"])}">', head)
    # JSON-LD: this page's ProfilePage node.
    head = sub1(r'("@type": "ProfilePage",\s*"@id": ")' + re.escape(BASE) + r'#page(",\s*"url": ")' + re.escape(BASE) + r'(",\s*"name": ")[^"]*(",\s*"inLanguage": ")en(")',
                r"\g<1>" + url + r"#page\g<2>" + url + r"\g<3>" + h["title"] + r"\g<4>" + lang + r"\g<5>", head)

    body = sub1(r'<a class="skip" id="skip" href="#main">[^<]*</a>', f'<a class="skip" id="skip" href="#main">{h["skip"]}</a>', body)
    body = body.replace(' aria-current="true">EN</a>', ">EN</a>", 1)
    body = sub1(r'(<a href="/' + lang + r'/" hreflang="' + lang + r'" lang="' + lang + r'")>', r'\1 aria-current="true">', body)
    body = translate_body(body, T[lang])
    return head + "</head>" + body + "\n<script>" + script


def main():
    src = (ROOT / "index.html").read_text(encoding="utf-8")
    script = re.search(r"\n<script>(.*?)</script>", src, re.S).group(1)
    meta, T = js_object(script, "META"), js_object(script, "T")
    stale = []
    for lang in ("fr", "de"):
        page = build(src, lang, meta, T)
        target = ROOT / lang / "index.html"
        if "--check" in sys.argv:
            if not target.exists() or target.read_text(encoding="utf-8") != page:
                stale.append(lang)
        else:
            target.parent.mkdir(exist_ok=True)
            target.write_text(page, encoding="utf-8")
            print("wrote", target.relative_to(ROOT))
    if stale:
        print("stale: " + ", ".join(stale) + " — run `python3 tools/i18n.py` and commit", file=sys.stderr)
        sys.exit(1)
    if "--check" in sys.argv:
        print("fr/ and de/ are up to date")


if __name__ == "__main__":
    main()
