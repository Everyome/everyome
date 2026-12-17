"""Rich text for the lab book: clean what the editor (or an AI, or a pasted page) sends, and convert Markdown <-> HTML.

Entries are HTML so the editor can keep fonts, colours, highlights, tables and plate maps. Everything that goes into
an entry passes through sanitize(), which keeps an allow-list of tags, attributes and styles; scripts, event handlers
and javascript: links can't get in, so an entry is safe to show inside Everyome's page.

Markdown is still how AI assistants write (md_to_html) and how they read entries back (to_md); to_md is also what
Benchling's API receives. Standard library only.
"""
from __future__ import annotations

import html as _html
import re
from html.parser import HTMLParser

# ------------------------------------------------------------------ what an entry may contain
TAGS = {"p", "br", "div", "span", "b", "strong", "i", "em", "u", "s", "strike", "sub", "sup", "small", "mark",
        "h1", "h2", "h3", "h4", "ul", "ol", "li", "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption",
        "colgroup", "col", "a", "img", "blockquote", "pre", "code", "hr", "details", "summary", "section",
        "figure", "figcaption"}
VOID = {"br", "hr", "img", "col"}
# Intent: these are dropped with everything inside them; any other unknown tag is dropped but its text kept.
DROP = {"script", "style", "iframe", "object", "embed", "noscript", "template", "svg", "math", "head", "title",
        "textarea", "select", "button", "form", "frame", "frameset", "applet", "link", "meta", "base"}
ATTRS = {"a": {"href", "title"}, "img": {"src", "alt", "width", "height", "title"}, "td": {"colspan", "rowspan"},
         "th": {"colspan", "rowspan"}, "col": {"span"}, "colgroup": {"span"}, "details": {"open"}, "ol": {"start"}}
STYLES = {"color", "background-color", "font-size", "font-weight", "font-style", "font-family", "text-decoration",
          "text-decoration-line", "text-align", "vertical-align", "width", "margin-left", "padding-left"}
STYLE_VALUE = re.compile(r"^[#A-Za-z0-9 .,%()'\"-]{1,120}$")
CLASS_TOKEN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,40}$")
DATA_ATTR = re.compile(r"^data-[a-z][a-z0-9-]{0,30}$")


def _safe_url(u: str, *, image: bool = False) -> str | None:
    u = (u or "").strip()
    low = re.sub(r"[\s\x00-\x1f]+", "", u).lower()
    if low.startswith(("http://", "https://")):
        return u
    if not image and low.startswith("mailto:"):
        return u
    if image and re.match(r"^data:image/(png|jpe?g|gif|webp);base64,", low):
        return u
    # Intent: relative links (an entry's own attachments, "<stem>_files/gel.png") but no other scheme.
    if u and ":" not in u.split("/")[0] and not u.startswith("//"):
        return u
    return None


def _clean_style(s: str) -> str:
    keep = []
    for part in (s or "").split(";"):
        if ":" not in part:
            continue
        k, v = (x.strip() for x in part.split(":", 1))
        k = k.lower()
        if k in STYLES and STYLE_VALUE.match(v) and not re.search(r"(url|expression|javascript)", v, re.I):
            keep.append(f"{k}: {v}")
    return "; ".join(keep)


class _Sanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.open: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if self.skip or tag in DROP:
            if tag in DROP and tag not in VOID and tag not in {"link", "meta", "base"}:
                self.skip += 1
            return
        if tag == "font":  # Intent: old-style <font color> from pasted Word text becomes a span with that colour.
            col = dict(attrs).get("color")
            tag, attrs = "span", ([("style", f"color: {col}")] if col else [])
        if tag not in TAGS:
            return
        keep = []
        for k, v in attrs:
            k, v = k.lower(), v if v is not None else ""
            if k == "class":
                v = " ".join(t for t in v.split() if CLASS_TOKEN.match(t))
            elif k == "style":
                v = _clean_style(v)
            elif k in ("href", "src"):
                if k not in ATTRS.get(tag, ()):
                    continue
                v = _safe_url(v, image=(k == "src"))
                if v is None:
                    continue
            elif DATA_ATTR.match(k):
                v = v[:60000]  # Intent: a 384-well plate map with labels fits.
            elif k not in ATTRS.get(tag, ()) and k != "title":
                continue
            if v or k == "open":
                keep.append(f' {k}="{_html.escape(v, quote=True)}"' if v else f" {k}")
        self.out.append(f"<{tag}{''.join(keep)}>")
        if tag not in VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag in DROP:  # Intent: "<script/>" has no content to skip.
            return
        self.handle_starttag(tag, attrs)
        if tag in TAGS and tag not in VOID and self.open and self.open[-1] == tag:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in DROP:
            if tag not in {"link", "meta", "base"} and self.skip:
                self.skip -= 1
            return
        if self.skip:
            return
        tag = "span" if tag == "font" else tag
        if tag in self.open:  # Intent: close anything left open inside it, so the markup stays well-formed.
            while self.open:
                t = self.open.pop()
                self.out.append(f"</{t}>")
                if t == tag:
                    break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(_html.escape(data, quote=False))

    def result(self) -> str:
        while self.open:
            self.out.append(f"</{self.open.pop()}>")
        return "".join(self.out)


def sanitize(html: str) -> str:
    """Entry HTML with only what the lab book allows (comments, scripts and handlers are gone)."""
    p = _Sanitizer()
    p.feed(html or "")
    p.close()
    return p.result().strip()


# ------------------------------------------------------------------ plain text (search, previews)
class _Text(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "table", "section", "blockquote", "pre", "summary",
             "figure", "figcaption", "hr", "details"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def to_text(html: str) -> str:
    p = _Text()
    p.feed(html or "")
    p.close()
    t = re.sub(r"[ \t\xa0]+", " ", "".join(p.parts))
    return re.sub(r"\n\s*\n+", "\n\n", t).strip()


# ------------------------------------------------------------------ Markdown -> HTML (AI assistants, older .md entries)
def _inline(s: str) -> str:
    t = _html.escape(s, quote=False)
    t = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", lambda m: f'<img src="{_html.escape(m[2])}" alt="{m[1]}">', t)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{_html.escape(m[2])}">{m[1]}</a>', t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(^|[^\w*])\*([^*\s][^*]*)\*", r"\1<i>\2</i>", t)
    return t


_LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")


def md_to_html(md: str) -> str:
    """Markdown as written by people and AI assistants: headings, lists (nested), tick boxes, tables, quotes, code."""
    L, out, i = (md or "").replace("\r", "").split("\n"), [], 0
    while i < len(L):
        line, t = L[i], L[i].strip()
        if not t:
            i += 1
            continue
        if t.startswith("```"):
            code = []
            i += 1
            while i < len(L) and not L[i].strip().startswith("```"):
                code.append(L[i])
                i += 1
            i += 1
            out.append(f"<pre><code>{_html.escape(chr(10).join(code), quote=False)}</code></pre>")
            continue
        if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", t):
            out.append("<hr>")
            i += 1
            continue
        h = re.match(r"^(#{1,6})\s+(.*)", t)
        if h:
            n = min(len(h[1]), 4)
            out.append(f"<h{n}>{_inline(h[2])}</h{n}>")
            i += 1
            continue
        if t.startswith("|") and i + 1 < len(L) and re.match(r"^\s*\|?\s*:?-{2,}", L[i + 1]):
            def cells(r):
                return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", r.strip().strip("|"))]
            head = cells(L[i])
            i += 2
            rows = []
            while i < len(L) and L[i].strip().startswith("|"):
                rows.append(cells(L[i]))
                i += 1
            body = "".join("<tr>" + "".join(f"<td>{_inline(r[k] if k < len(r) else '')}</td>" for k in range(len(head))) + "</tr>"
                           for r in rows)
            out.append(f"<table><thead><tr>{''.join(f'<th>{_inline(c)}</th>' for c in head)}</tr></thead><tbody>{body}</tbody></table>")
            continue
        if t.startswith(">"):
            q = []
            while i < len(L) and L[i].strip().startswith(">"):
                q.append(re.sub(r"^>\s?", "", L[i].strip()))
                i += 1
            out.append(f"<blockquote>{_inline(' '.join(q))}</blockquote>")
            continue
        if _LIST.match(line):
            # Intent: nested lists by indentation; a list of "- [ ]" items becomes a checklist.
            html, stack = [], []
            while i < len(L) and (_LIST.match(L[i]) or (L[i].strip() and re.match(r"^\s{2,}", L[i]) and stack)):
                m = _LIST.match(L[i])
                if not m:
                    html.append(" " + _inline(L[i].strip()))
                    i += 1
                    continue
                depth = len(m[1].replace("\t", "    ")) // 2
                box = re.match(r"^\[([ xX])\]\s+(.*)$", m[3])
                tag = "ol" if m[2][0].isdigit() else "ul"
                while len(stack) > depth + 1:
                    html.append(f"</li></{stack.pop()[0]}>")
                if len(stack) == depth + 1:
                    html.append("</li>")
                while len(stack) < depth + 1:
                    html.append(f'<{tag} class="nb-check">' if box else f"<{tag}>")
                    stack.append((tag,))
                html.append(f'<li data-checked="{"true" if box[1].strip() else "false"}">{_inline(box[2])}' if box
                            else f"<li>{_inline(m[3])}")
                i += 1
            while stack:
                html.append(f"</li></{stack.pop()[0]}>")
            out.append("".join(html))
            continue
        para = []
        while i < len(L) and L[i].strip() and not re.match(r"^(#{1,6}\s|```|\||>)", L[i].strip()) and not _LIST.match(L[i]):
            para.append(L[i].strip())
            i += 1
        out.append(f"<p>{_inline(' '.join(para))}</p>")
    return sanitize("\n".join(out))


# ------------------------------------------------------------------ HTML -> Markdown (AI assistants reading, Benchling)
class _Md(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.lists: list[list] = []  # [tag, counter, checklist]
        self.href: list[str | None] = []
        self.row: list[str] | None = None
        self.rows: list[tuple[list[str], bool]] = []
        self.cell: list[str] | None = None
        self.cell_head = False
        self.skip = 0
        self.pre = False

    def w(self, s):
        (self.cell if self.cell is not None else self.out).append(s)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style"):
            self.skip += 1
            return
        if tag in ("h1", "h2", "h3", "h4"):
            self.w("\n\n" + "#" * int(tag[1]) + " ")
        elif tag in ("p", "div", "section", "figure", "details"):
            self.w("\n\n")
        elif tag in ("summary", "figcaption", "caption"):
            self.w("\n\n**")
        elif tag == "br":
            self.w("  \n" if self.cell is None else " ")
        elif tag in ("b", "strong"):
            self.w("**")
        elif tag in ("i", "em"):
            self.w("*")
        elif tag == "code" and not self.pre:
            self.w("`")
        elif tag == "pre":
            self.pre = True
            self.w("\n\n```\n")
        elif tag == "blockquote":
            self.w("\n\n> ")
        elif tag == "hr":
            self.w("\n\n---\n\n")
        elif tag in ("ul", "ol"):
            self.lists.append([tag, 0, "nb-check" in (a.get("class") or "")])
            if len(self.lists) == 1:
                self.w("\n")
        elif tag == "li":
            ind = "  " * (len(self.lists) - 1)
            if self.lists and self.lists[-1][0] == "ol":
                self.lists[-1][1] += 1
                mark = f"{self.lists[-1][1]}."
            else:
                mark = "-"
            if self.lists and self.lists[-1][2]:
                mark += " [x]" if a.get("data-checked") == "true" else " [ ]"
            self.w(f"\n{ind}{mark} ")
        elif tag == "a":
            self.href.append(a.get("href"))
            self.w("[")
        elif tag == "img":
            self.w(f"![{a.get('alt') or ''}]({a.get('src') or ''})")
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell, self.cell_head = [], tag == "th"

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
            return
        if tag in ("h1", "h2", "h3", "h4", "p", "div", "section", "figure", "details", "blockquote"):
            self.w("\n")
        elif tag in ("summary", "figcaption", "caption"):
            self.w("**\n")
        elif tag in ("b", "strong"):
            self.w("**")
        elif tag in ("i", "em"):
            self.w("*")
        elif tag == "code" and not self.pre:
            self.w("`")
        elif tag == "pre":
            self.pre = False
            self.w("\n```\n")
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
            if not self.lists:
                self.w("\n")
        elif tag == "a":
            h = self.href.pop() if self.href else None
            self.w(f"]({h})" if h else "]")
        elif tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(re.sub(r"\s+", " ", "".join(self.cell)).strip().replace("|", "\\|"))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append((self.row, self.cell_head))
            self.row = None
        elif tag == "table":
            if self.rows:
                width = max(len(r) for r, _ in self.rows)
                lines = []
                for k, (r, _) in enumerate(self.rows):
                    lines.append("| " + " | ".join(r + [""] * (width - len(r))) + " |")
                    if k == 0:
                        lines.append("|" + "---|" * width)
                self.out.append("\n\n" + "\n".join(lines) + "\n")
            self.rows = []

    def handle_data(self, data):
        if self.skip:
            return
        if not self.pre:
            data = re.sub(r"\s+", " ", data)
        self.w(data)


def to_md(html: str) -> str:
    p = _Md()
    p.feed(html or "")
    p.close()
    t = "".join(p.out)
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()
