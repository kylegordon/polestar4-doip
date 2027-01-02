"""One page body, HTML to Markdown. Covers only the tags the site uses; any other tag, or bad nesting, fails the build
so nothing is dropped without notice."""
import re
from collections.abc import Callable
from html.parser import HTMLParser

INLINE = {"a", "b", "strong", "em", "code", "span", "br"}
BLOCK = {"p", "div", "h1", "h2", "h3", "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td", "pre", "dl", "dt",
         "dd", "details", "summary"}
DROPPED = {"script", "select", "input", "button", "svg"}  # with everything inside them
VOID = {"br", "input"}
LINE_BREAK = "\x01"  # stands for <br> until whitespace has been collapsed

Link = Callable[[str], str | None]


class Node:
    def __init__(self, tag: str, attrs: dict[str, str | None]):
        self.tag = tag
        self.attrs = attrs
        self.children: list["Node | str"] = []

    def raw_text(self) -> str:
        """The text of a code span or block. Only <pre><code> may nest; anything else would lose its meaning."""
        for c in self.children:
            if not isinstance(c, str) and (self.tag, c.tag) != ("pre", "code"):
                raise ValueError("<%s> is out of place inside <%s>" % (c.tag, self.tag))
        return "".join(c if isinstance(c, str) else c.raw_text() for c in self.children)


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("div", {})
        self.stack = [self.root]
        self.dropping: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.dropping:
            return
        if tag not in INLINE | BLOCK | DROPPED:
            raise ValueError("no Markdown rule for <%s>" % tag)
        if tag in DROPPED:
            self.dropping = None if tag in VOID else tag
            return
        node = Node(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        if self.dropping:
            if tag == self.dropping:
                self.dropping = None
            return
        if tag in VOID:  # <br /> is reported as a start and an end
            return
        if len(self.stack) == 1 or self.stack[-1].tag != tag:
            raise ValueError("</%s> does not close <%s>" % (tag, self.stack[-1].tag))
        self.stack.pop()

    def handle_data(self, data: str) -> None:
        if not self.dropping:
            self.stack[-1].children.append(data)


def convert(html_text: str, link: Link) -> str:
    """Markdown for an HTML fragment. `link` maps an href to an absolute address, or None to keep only the text."""
    tree = _Tree()
    tree.feed(html_text)
    tree.close()
    if tree.dropping or len(tree.stack) > 1:
        raise ValueError("<%s> is never closed" % (tree.dropping or tree.stack[-1].tag))
    return "\n\n".join(text for _, text in _blocks(tree.root, link)) + "\n"


def _blocks(node: Node, link: Link) -> list[tuple[str, str]]:
    """(kind, Markdown) for each block in node. Loose text between blocks is a paragraph."""
    out: list[tuple[str, str]] = []
    run: list[Node | str] = []

    def end_run() -> None:
        text = _inline(run, link)
        if text:
            out.append(("p", text))
        run.clear()

    for child in node.children:
        if isinstance(child, str) or child.tag in INLINE:
            run.append(child)
            continue
        end_run()
        out.extend(b for b in _block(child, link) if b[1])
    end_run()
    return out


def _block(node: Node, link: Link) -> list[tuple[str, str]]:
    tag = node.tag
    if tag in ("div", "dl", "dd", "details"):
        return _blocks(node, link)
    if tag == "p":
        return [("p", _inline(node.children, link))]
    if tag in ("dt", "summary"):
        text = _inline(node.children, link)
        return [("p", "**%s**" % text if text else "")]
    if tag in ("h1", "h2", "h3"):
        return [("p", "%s %s" % ("#" * int(tag[1]), _inline(node.children, link)))]
    if tag == "pre":
        code = node.raw_text().strip("\n")
        fence = "`" * max(3, _longest_backticks(code) + 1)
        return [("pre", "%s\n%s\n%s" % (fence, code, fence))]
    if tag in ("ul", "ol"):
        return [("list", _list(node, link))]
    if tag == "table":
        return [("table", _table(node, link))]
    raise ValueError("<%s> is out of place" % tag)


def _only(node: Node, *tags: str) -> list[Node]:
    """node's child elements, which must all be one of tags, with nothing but whitespace between them."""
    out = []
    for child in node.children:
        if isinstance(child, str):
            if child.strip():
                raise ValueError("loose text in <%s>" % node.tag)
        elif child.tag not in tags:
            raise ValueError("<%s> is out of place in <%s>" % (child.tag, node.tag))
        else:
            out.append(child)
    return out


def _list(node: Node, link: Link) -> str:
    items = []
    for n, item in enumerate(_only(node, "li"), int(node.attrs.get("start") or 1)):
        marker = "%d. " % n if node.tag == "ol" else "- "
        text, before = "", ""
        for kind, block in _blocks(item, link):
            if text:  # a blank line only where Markdown would otherwise run the two together
                text += "\n\n" if "table" in (kind, before) or (before in ("p", "list") and kind == "p") else "\n"
            text += block
            before = kind
        lines = text.split("\n")
        items.append("\n".join([marker + lines[0]] + [" " * len(marker) + x if x else "" for x in lines[1:]]))
    return "\n".join(items)


def _table(node: Node, link: Link) -> str:
    rows = []
    for part in _only(node, "thead", "tbody", "tr"):
        for tr in [part] if part.tag == "tr" else _only(part, "tr"):
            rows.append([_inline(cell.children, link).replace("\n", " ").replace("|", "\\|")
                         for cell in _only(tr, "th", "td")])
    if not rows or any(len(r) != len(rows[0]) for r in rows):
        raise ValueError("<table> rows have different numbers of cells")
    rows.insert(1, ["---"] * len(rows[0]))
    return "\n".join("| %s |" % " | ".join(r) for r in rows)


def _inline(children: list[Node | str], link: Link) -> str:
    text = re.sub(r"\s+", " ", _spans(children, link))
    return re.sub(r" ?%s ?" % LINE_BREAK, "\n", text).strip()


def _spans(children: list[Node | str], link: Link) -> str:
    out = ""
    after_b = False
    for child in children:
        text = child if isinstance(child, str) else _span(child, link)
        if after_b and text[:1].isalnum():  # <b>306</b>signals: the page's styling puts these on two lines
            out += " "
        out += text
        if text:
            after_b = not isinstance(child, str) and child.tag == "b"
    return out


def _span(node: Node, link: Link) -> str:
    if node.tag == "br":
        return LINE_BREAK
    if node.tag == "code":
        code = node.raw_text()
        ticks = "`" * (_longest_backticks(code) + 1)
        return "%s%s%s" % (ticks, code, ticks) if code else ""
    if node.tag not in INLINE:
        raise ValueError("<%s> is out of place inside text" % node.tag)
    text = _spans(node.children, link)
    if not text.strip():
        return text
    if node.tag in ("b", "strong"):
        start, end = len(text) - len(text.lstrip()), len(text.rstrip())  # "** x **" is not bold
        return "%s**%s**%s" % (text[:start], text[start:end], text[end:])
    if node.tag == "a":
        url = link(node.attrs.get("href") or "")
        return text if url is None else "[%s](%s)" % (text, re.sub(r"[()\s]", lambda m: "%%%02X" % ord(m.group()), url))
    return text


def _longest_backticks(text: str) -> int:
    return max((len(m) for m in re.findall("`+", text)), default=0)
