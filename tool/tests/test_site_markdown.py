"""The Markdown copy of a page: only the tags the site uses, same text, nothing silently dropped."""
import pytest

from p4doip.site.to_markdown import convert


def md(html, link=lambda h: h):
    return convert(html, link).strip()


@pytest.mark.parametrize("html,want", [
    ("<p>a\n b <b>c</b>, <em>d</em></p>", "a b **c**, d"),
    ('<div><b>306</b>signals decoded</div>', "**306** signals decoded"),
    ('<span class="badge c">Confirmed</span>', "Confirmed"),
    ("<p><code>a &amp;&amp; b</code> &gt; c</p>", "`a && b` > c"),
    ("<dl><dt>DID</dt><dd>An item.</dd></dl>", "**DID**\n\nAn item."),
    ("<details><summary>1301 <span>x</span></summary><p>y</p></details>", "**1301 x**\n\ny"),
    ("<ul><li>a<ul><li>b</li></ul></li></ul>", "- a\n  - b"),
    ('<select><option value="1">x</option></select><script>f()</script><button>go</button><p>z</p>', "z"),
    ("<h2>A <code>b</code></h2>text<p>c</p>", "## A `b`\n\ntext\n\nc"),
    ("<ul><li><p>a</p>\n<p>b</p></li><li>c</li></ul>", "- a\n\n  b\n- c"),
    ("<p>a <code>x`y</code></p>", "a ``x`y``"),
    ("<p>a<br>b</p>", "a\nb"),
    ("<p>a<br />b<input /></p>", "a\nb"),
    ('<ol start="3"><li>c</li><li>d</li></ol>', "3. c\n4. d"),
    ("<ul><li>a<ul><li>b</li></ul><p>after</p></li></ul>", "- a\n  - b\n\n  after"),
])
def test_converts(html, want):
    assert md(html) == want


def test_code_block_inside_a_numbered_step():
    assert md("<ol><li><b>Run.</b><pre>a &gt; b\ncd c</pre>\nDone.</li></ol>") == (
        "1. **Run.**\n   ```\n   a > b\n   cd c\n   ```\n   Done.")


def test_table_cells_keep_the_column_count():
    out = md('<table><thead><tr><th>A</th><th>B</th></tr></thead><tbody>'
             '<tr><td data-label="A">x<br><code>y</code></td><td>p|q</td></tr></tbody></table>')
    assert out == "| A | B |\n| --- | --- |\n| x `y` | p\\|q |"


def test_links():
    assert md('<a href="x">t</a>', lambda h: "https://e/" + h) == "[t](https://e/x)"
    assert md('<a href="#x">t</a>', lambda h: None) == "t"


@pytest.mark.parametrize("html", [
    "<video></video>", "<p><code>a<br>b</code></p>", "<p><b>x</p></b>", "<p>x", "</p>", "<select><option>x", "<ul><p>x</p></ul>",
    "<table><tr><th>A</th><th>B</th></tr><tr><td>x</td></tr></table>", "<table><tr><td><p>x</p></td></tr></table>"])
def test_unknown_or_badly_nested_tags_fail(html):
    with pytest.raises(ValueError):
        convert(html, lambda h: h)
