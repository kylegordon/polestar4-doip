"""The drawing on the Networks page: modules in boxes joined by shared networks, arrows for the data they expect. Pure functions, no file access."""
import textwrap
from html import escape as e

NODE_W, NODE_H, GAP, PAD, HEAD, GUTTER = 140, 54, 17, 10, 26, 32
COLS = 3
BOX_W = COLS * NODE_W + (COLS - 1) * GAP + 2 * PAD
WIDTH = 2 * BOX_W + GUTTER

Arrow = tuple[str, str, bool, str]  # the module that expects data, the one it comes from, named plainly, the codes in words


def joined(nets: dict[str, list[str]]) -> list[list[str]]:
    """Modules that shared networks join, directly or through another module, largest group first."""
    groups: list[set[str]] = []
    for mods in nets.values():
        if len(mods) > 1:
            touching = [g for g in groups if g & set(mods)]
            groups = [g for g in groups if g not in touching] + [set(mods).union(*touching)]
    return sorted((sorted(g) for g in groups), key=lambda g: (-len(g), g))


def _name(text: str) -> list[str]:
    lines = textwrap.wrap(text, 21)
    return lines if len(lines) < 3 else [lines[0], lines[1] + " …"]


def _edge(a: tuple[int, int], b: tuple[int, int]) -> str:
    """A bent line between the edges of two module boxes, so that a pair of opposite arrows does not overlap.
    Commas, as the output scan takes a run of ten digits with only spaces between for a private number."""
    ax, ay, bx, by = a[0] + NODE_W / 2, a[1] + NODE_H / 2, b[0] + NODE_W / 2, b[1] + NODE_H / 2
    dx, dy = bx - ax, by - ay
    k = min((NODE_W / 2 + 3) / abs(dx) if dx else 9.0, (NODE_H / 2 + 3) / abs(dy) if dy else 9.0)
    x1, y1, x2, y2 = ax + dx * k, ay + dy * k, bx - dx * k, by - dy * k
    return "M%d,%d Q%d,%d %d,%d" % (x1, y1, (x1 + x2) / 2 - dy * .12, (y1 + y2) / 2 + dx * .12, x2, y2)


def svg(names: dict[str, str], nets: dict[str, list[str]], arrows: list[Arrow]) -> str:
    groups = joined(nets)
    rest = sorted(set(names) - {m for g in groups for m in g})
    pos: dict[str, tuple[int, int]] = {}
    boxes, down = [], [0, 0]
    for n, mods in enumerate([*groups, rest]):
        last = n == len(groups)
        side = 0 if last or down[0] <= down[1] else 1
        cols, width = (2 * COLS, WIDTH) if last else (COLS, BOX_W)
        x, y = side * (BOX_W + GUTTER), max(down) if last else down[side]
        height = HEAD + -(-len(mods) // cols) * (NODE_H + GAP) + PAD - GAP
        title = "No shared network known" if last else "Joined by " + ", ".join(sorted(c for c, m in nets.items() if len(m) > 1 and set(m) <= set(mods)))
        boxes.append('<rect class="box" x="%d" y="%d" width="%d" height="%d" rx="8"/><text class="sub" x="%d" y="%d">%s</text>' % (
            x + 1, y + 1, width - 2, height - 2, x + PAD, y + 18, e(title)))
        step = (width - 2 * PAD - NODE_W) / (cols - 1)
        for i, m in enumerate(mods):
            pos[m] = (round(x + PAD + i % cols * step), y + HEAD + i // cols * (NODE_H + GAP))
        down[side] = y + height + 20
        if last:
            down = [y + height, y + height]
    lines = ['<path class="arrow%s" data-a="%s" data-b="%s" d="%s" marker-end="url(#tip)"><title>%s</title></path>' % (
        "" if plain else " guess", a, b, _edge(pos[a], pos[b]), e(words)) for a, b, plain, words in arrows]
    nodes = []
    for m, (x, y) in pos.items():
        codes = " ".join(c for c, mods in nets.items() if len(mods) > 1 and m in mods)
        nodes.append('<g class="node" data-m="%s" transform="translate(%d %d)"><rect width="%d" height="%d" rx="6"/><text x="8" y="15" class="addr">%s</text>'
                     '<text x="%d" y="15" class="codes">%s</text>%s</g>' % (m, x, y, NODE_W, NODE_H, m, NODE_W - 7, codes, "".join(
                         '<text x="8" y="%d">%s</text>' % (31 + 14 * i, e(line)) for i, line in enumerate(_name(names[m])))))
    return ('<svg id="net" viewBox="0 0 %d %d" role="img" aria-label="Modules in boxes by shared network, with an arrow from each module to the one it expects data from">'
            '<defs><marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z"/></marker></defs>'
            '%s%s%s</svg>' % (WIDTH, max(down), "".join(boxes), "".join(nodes), "".join(lines)))


CSS = """
#net{width:100%;min-width:900px;height:auto;display:block}#net text{fill:var(--fg);font-size:12px}#net .sub{fill:var(--mut)}
#net .addr{font-weight:700}#net .codes{fill:var(--mut);font-size:8.5px;text-anchor:end}#net .box{fill:none;stroke:var(--line)}
#net .node rect{fill:var(--card);stroke:var(--line)}#net .arrow{fill:none;stroke:var(--warn);stroke-width:1.6;opacity:.85}#net .guess{stroke-dasharray:5 4}#tip path{fill:var(--warn)}
#net .on rect{stroke:var(--acc);stroke-width:3}#net .off{opacity:.15}
"""

SCRIPT = """<script>
(function(){
var s=document.getElementById("share"),n=document.querySelectorAll("#net .node"),a=document.querySelectorAll("#net .arrow");
function run(){var v=s.value.split(":"),one=v[0]==="one",on=v[1]?v[1].split(","):[];
a.forEach(function(p){var hit=one&&(p.dataset.a===v[1]||p.dataset.b===v[1]);p.classList.toggle("off",on.length>0&&!hit);
if(hit)on.push(p.dataset.a,p.dataset.b);});
n.forEach(function(g){var hit=on.indexOf(g.dataset.m)>=0;g.classList.toggle("on",hit);g.classList.toggle("off",on.length>0&&!hit);});}
s.addEventListener("input",run);run();
})();
</script>"""
