"""
server/wiki.py — the public wiki of the hosted server.

Section 9.5 of `docs/plans/vtt.md`. The routes under `/wiki` need no login. They
return plain HTML. `ui/wiki_view.py` supplies the content, and this module only
renders it.

⚠ BOOK DATA ONLY. `register_wiki` must receive a ruleset with no custom layer,
from `rules_db.load_ruleset`. `rules_db.load_app_ruleset` merges the homebrew
library of the process, and a wiki that reads it publishes the homebrew of each
player. `tests/test_public_pages.py` authors a custom Charm and asserts that the
wiki does not show it.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from itertools import groupby
from pathlib import Path
from typing import Callable, Optional

from fastapi.responses import JSONResponse
from nicegui import app

from ..models.rules import RuleSet
from ..ui import wiki_view as wv
from ..ui.assets import cytoscape_head_html
from . import auth, nav
from .site import SITE_NAME, esc, href, icon, not_found, page, replace_route

_WIKI = f"{SITE_NAME} Wiki"
_HEADING = f"{SITE_NAME} — Wiki"

def _mark(accent: str) -> str:
    """Return the small square in the colour of a splat, or "" for no colour."""
    return f'<span class="mark" style="--c:{esc(accent)}"></span>' if accent else ""


def _keep_together(value: str) -> str:
    """Return `value` with the spaces in each short comma-separated item made
    non-breaking. Thus "Melee 2, Essence 1" breaks only after the comma."""
    return ", ".join(item.replace(" ", "\u00a0") if len(item) <= 16 else item
                     for item in value.split(", "))


def _table(columns: list[str], rows: list[wv.Row]) -> str:
    """Return an HTML table of `rows`, with no group headings."""
    head = "".join(f'<th scope="col">{esc(c)}</th>' for c in ["Name", *columns])
    body = []
    for row in rows:
        # A "—" cell has the class "nil". A phone hides it: see `site.py`.
        cells = "".join(f'<td class="dim" data-label="{esc(label)}">{esc(value)}</td>'
                        if label == wv.SUMMARY else
                        f'<td class="nil" data-label="{esc(label)}">—</td>' if value == "—" else
                        f'<td data-label="{esc(label)}">{esc(_keep_together(value))}</td>'
                        for label, value in zip(columns, row.cells))
        name = (f'<a href="{esc(row.href)}">{esc(row.title)}</a>' if row.href
                else esc(row.title))
        body.append(f'<tr><td class="name">{name}</td>{cells}</tr>')
    return (f'<table class="table"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table>')


def _group_cards(columns: list[str], rows: list[wv.Row],
                 group_columns: Optional[dict[str, list[str]]] = None) -> str:
    """Return one card for each group of `rows`, in order. Rows with no group go in
    one card with no title. `group_columns` gives the columns of a group that does
    not use `columns`."""
    group_columns = group_columns or {}
    cards, group, members = [], None, []

    def flush() -> None:
        if members:
            title = (f'<p class="card-title">{_mark(members[0].accent)}{esc(group)}</p>'
                     if group else "")
            if members[0].tree_href:
                title = f'<div class="tree-title">{title}{_tree_link(members[0].tree_href)}</div>'
            table = _table(group_columns.get(group, columns), members)
            cards.append(f'<section class="card">{title}{table}</section>')

    for row in rows:
        if row.group != group:
            flush()
            group, members = row.group, []
        members.append(row)
    flush()
    return "".join(cards)


def _browse_link(url: str, label: str, glyph: str = "", count: int | None = None) -> str:
    symbol = icon(glyph) if glyph else ""
    number = f'<span class="muted">{count:,}</span>' if count is not None else ""
    return (f'<a href="{esc(url)}">{symbol}<strong>{esc(label)}</strong>'
            f'{number}{icon("chevron_right")}</a>')


def _browse_field(listing: wv.ListPage) -> Optional[wv.Filter]:
    if listing.query.strip() or listing.section == "martial-arts":
        return None
    selected = {f.name for f in listing.filters if f.value}
    if selected and not (listing.section == "charms" and selected == {"splat"}):
        return None
    return next((f for f in listing.filters if not f.value and len(f.options) > 1), None)


def _browse(action: str, listing: wv.ListPage, field: wv.Filter) -> str:
    selected = {f.name: f.value for f in listing.filters if f.value}
    links = "".join(_browse_link(href(action, **selected, **{field.name: o.value}), o.label)
                    for o in field.options)
    all_url = href(action, **selected, page=1)
    return (f'<section><div class="browse-head"><h2>{esc(field.title or field.label)}</h2>'
            f'<a href="{esc(all_url)}">View all ({listing.total:,})</a></div>'
            f'<nav class="browse">{links}</nav></section>')


def _crumb(url: str, label: str) -> str:
    return f' › <a href="{esc(url)}">{esc(label)}</a>'


def _charm_crumbs(ruleset: RuleSet, category: str, splat: str) -> str:
    crumbs = ""
    if splat and not category.startswith("martial_arts:"):
        crumbs = _crumb(href("/wiki/charms", splat=splat), wv.splat_label(ruleset, splat))
    return crumbs + _crumb(wv.tree_url(category, splat, tree=False), wv.category_label(ruleset, category))


def _filter_card(action: str, listing: wv.ListPage, browsing: Optional[wv.Filter]) -> str:
    fields = [f'<label class="field wide"><span>Search {esc(listing.title.lower())}</span>'
              f'<input type="search" name="q" value="{esc(listing.query)}"></label>']
    for f in listing.filters:
        if f is browsing:
            continue
        options = [f'<option value="">{esc(f.label)}</option>']
        options += [f'<option value="{esc(o.value)}"{" selected" if o.value == f.value else ""}>'
                    f"{esc(o.label)}</option>" for o in f.options]
        fields.append(f'<label class="field"><span>{esc(f.title or f.label)}</span>'
                      f'<select name="{esc(f.name)}" onchange="this.form.submit()">'
                      f'{"".join(options)}</select></label>')
    noun = "entry" if listing.total == 1 else "entries"
    reset = f'<a href="{action}">Reset</a>' if listing.query or any(f.value for f in listing.filters) else ""
    count = "" if browsing else f'<span class="muted">{listing.total:,} {noun}</span>'
    trail = f" › {esc(listing.title)}"
    if listing.section == "charms" and any(f.value for f in listing.filters):
        trail = _crumb(action, listing.title)
        selected = {}
        for f in listing.filters:
            if f.value:
                selected[f.name] = f.value
                label = next(o.label for o in f.options if o.value == f.value)
                trail += _crumb(href(action, **selected), label)
    return (f'<p class="crumbs"><a href="/wiki">Wiki</a>{trail}</p>'
            f'<section class="card"><form class="filters" method="get" action="{action}" role="search">'
            f'{"".join(fields)}<button class="run" type="submit">Search</button></form>'
            f'<div class="result-count">{count}{reset}</div></section>')


def _pager(action: str, listing: wv.ListPage) -> str:
    if listing.pages <= 1:
        return ""
    params = {f.name: f.value for f in listing.filters}
    params["q"] = listing.query

    def link(number: int, text: str) -> str:
        return (f'<a class="run" href="{esc(href(action, **params, page=number))}">'
                f"{text}</a>")

    parts = []
    if listing.page > 1:
        parts.append(link(listing.page - 1, "Previous"))
    parts.append(f'<span class="muted">Page {listing.page} of {listing.pages}</span>')
    if listing.page < listing.pages:
        parts.append(link(listing.page + 1, "Next"))
    return f'<nav class="pager" aria-label="Pages">{"".join(parts)}</nav>'


_READER = """
<dialog class="reader" aria-label="Entry preview">
  <form method="dialog"><a>Open full page</a><button type="button" class="run copy-link">Copy link</button><button class="run">Close</button></form>
  <div class="entry"></div>
</dialog>
<script>
(() => {
  const reader = document.querySelector('.reader');
  window.previewEntry = url => location.assign(url);
  if (!reader.showModal || !window.AbortController) return;
  const body = reader.querySelector('.entry');
  reader.addEventListener('click', e => { if (e.target === reader) reader.close(); });
  document.addEventListener('click', e => {
    const link = e.target.closest('td.name a');
    if (!link || reader.open || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    link.focus({preventScroll: true});
    window.previewEntry(link.href, link.textContent);
  });
  const copy = reader.querySelector('.copy-link');
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(reader.querySelector('form a').href);
      copy.textContent = 'Copied';
    } catch {
      copy.textContent = 'Copy the full page link manually';
    }
  };
  window.previewEntry = async (url, name) => {
    copy.textContent = 'Copy link';
    reader.querySelector('form a').href = url;
    body.textContent = 'Loading…';
    reader.setAttribute("aria-label", name);
    reader.showModal();
    const request = new AbortController();
    reader.addEventListener('close', () => request.abort(), {once: true});
    try {
      const response = await fetch(url, {signal: request.signal});
      if (!response.ok) throw Error();
      const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
      const cards = doc.querySelectorAll('main .entry > .card');
      if (!cards.length) throw Error();
      if (request.signal.aborted) return;
      body.replaceChildren(...cards);
      window.trackWikiEntry(body, url);
      body.scrollTop = 0;
    } catch {
      if (!request.signal.aborted) body.textContent = 'Preview unavailable. Open the full page above.';
    }
  };
})();
</script>
"""


_TREE_JS = Path(__file__).with_name("wiki_tree.js").read_text(encoding="utf-8")


def _tree_link(url: str) -> str:
    return f'<a class="tree-link" href="{esc(url)}">{icon("account_tree")}View tree</a>'


def _tree_page(ruleset: RuleSet, category: str, splat: str, focus: str):
    nodes = wv.charm_tree(ruleset, category, splat)
    if not nodes:
        return not_found("No such Charm tree.", auth.current_username(), current="wiki")
    style = category.startswith("martial_arts:")
    section = "martial-arts" if style else "charms"
    title = wv.category_label(ruleset, category)
    if not style:
        title = f"{wv.splat_label(ruleset, splat)} · {title}"
    data = json.dumps([asdict(n) for n in nodes])
    options = "".join(f'<option value="{esc(n.id)}">{esc(n.name)}</option>'
                      for n in sorted(nodes, key=lambda n: n.name))
    buttons = "".join(
        f'<button type="button" data-tool="{key}" title="{label}" aria-label="{label}">{icon(glyph)}</button>'
        for key, glyph, label in (("out", "remove", "Zoom out"), ("in", "add", "Zoom in"),
                                  ("fit", "fit_screen", "Fit tree"), ("expand", "fullscreen", "Fullscreen")))
    legend = ["Drag to pan · Tap a Charm to read"]
    if any(n.external for n in nodes):
        legend.append("Dashed border = another tree")
    if any(len(group) > 1 for n in nodes for group in n.parents):
        legend.append("Dashed arrows = alternatives")
    back = wv.tree_url(category, splat, tree=False)
    content = (
        f'<p class="crumbs"><a href="/wiki">Wiki</a> › '
        f'<a href="/wiki/{section}">{dict(wv.SECTIONS)[section]}</a>'
        f'{_charm_crumbs(ruleset, category, splat)}</p>'
        f'<section class="card charm-tree" data-focus="{esc(focus)}">'
        f'<div class="tree-title"><h1>{esc(title)}</h1><a class="tree-link" href="{esc(back)}">'
        f'{icon("list")}List</a></div>'
        f'<div class="tree-tools"><select aria-label="Find a Charm">'
        f'<option value="">Find a Charm</option>{options}</select>{buttons}</div>'
        f'<div id="tree-canvas" data-nodes="{esc(data)}"></div>'
        f'<div class="tree-foot"><button type="button" disabled>Read Charm</button>'
        f'<span class="muted">{" · ".join(legend)}</span></div></section>'
        f'{_READER}{cytoscape_head_html()}<script>{_TREE_JS}</script>')
    return page(f"{title} — {_WIKI}", content, current="wiki", heading=_HEADING,
                username=auth.current_username(), splat="" if style else splat)


def _style_cards(listing: wv.ListPage) -> str:
    groups = []
    for tier, rows in groupby(listing.rows, key=lambda row: row.group):
        links = "".join(_browse_link(row.href, row.title, "account_tree", int(row.cells[0]))
                        for row in rows)
        groups.append(f'<section><h2 class="style-tier">{esc(tier)}</h2><nav class="browse">{links}</nav></section>')
    return "".join(groups)


def _list_page(requested_page: int, listing: wv.ListPage, description: str):
    action = f"/wiki/{listing.section}"
    browse = None if requested_page else _browse_field(listing)
    content = _filter_card(action, listing, browse)
    if listing.section == "martial-arts" and listing.rows and not listing.query:
        content += _style_cards(listing) + _pager(action, listing)
    elif browse:
        content += _browse(action, listing, browse)
    elif listing.rows:
        content += _group_cards(listing.columns, listing.rows, listing.group_columns)
        content += _pager(action, listing) + _READER
    else:
        content += '<section class="card empty muted">No matches. Try fewer words or reset the filters.</section>'
    return page(f"{listing.title} — {_WIKI}", content, current="wiki",
                username=auth.current_username(), description=description,
                heading=_HEADING, splat=listing.theme)


def _prerequisite_line(groups: list[list[wv.Link]]) -> str:
    """Return the prerequisites as the book prints them: groups separated by commas,
    the choices in one group joined by "or"."""
    return ", ".join(
        " or ".join(f'<a href="{esc(link.href)}">{esc(link.text)}</a>' if link.href
                    else esc(link.text) for link in group)
        for group in groups)


def _charm_links(ruleset: RuleSet, entry_id: str) -> tuple[str, str]:
    charm = ruleset.charms[entry_id]
    style = charm.category.startswith("martial_arts:")
    peers = sorted((c for c in ruleset.charms.values() if not c.virtual
                    and c.category == charm.category and (style or c.exalt_type == charm.exalt_type)),
                   key=lambda c: (c.min_ability, c.min_essence, c.name))
    index = peers.index(charm)
    links = "".join(
        f'<a rel="{rel}" href="{esc(wv.charm_href(peers[i].id))}">{label} · {esc(peers[i].name)}</a>'
        for i, rel, label in ((index - 1, "prev", "Previous"), (index + 1, "next", "Next"))
        if 0 <= i < len(peers))
    crumb = _charm_crumbs(ruleset, charm.category, charm.exalt_type)
    return crumb, f'<nav class="pager" aria-label="Adjacent Charms">{links}</nav>' if links else ""


def _entry_page(entry: wv.EntryPage, crumb: str = "", adjacent: str = ""):
    section_title = dict(wv.SECTIONS)[entry.section]
    lines = [f"<dt>{esc(f.label)}</dt><dd>{esc(f.value)}</dd>" for f in entry.facts]
    if entry.section == "charms":
        prerequisites = _prerequisite_line(entry.prerequisites) or "None"
        lines.append(f"<dt>Prerequisite Charms</dt><dd>{prerequisites}</dd>")
    stat = f'<dl class="stat">{"".join(lines)}</dl>' if lines else ""
    text = "".join(f"<p>{esc(p)}</p>" for p in entry.paragraphs)
    blocks = "".join(
        f'<p class="card-title" style="margin-top:14px">{esc(block.title)}</p>'
        + "".join(f"<p>{esc(p)}</p>" for p in block.paragraphs)
        for block in entry.blocks)
    extra = ""
    if entry.extra_lines:
        items = "".join(f"<li>{esc(line)}</li>" for line in entry.extra_lines)
        extra = f'<p class="card-title" style="margin-top:14px">{esc(entry.extra_title)}</p><ul>{items}</ul>'
    source = f'<p class="source muted">{esc(entry.source)}</p>' if entry.source else ""
    charms = (f'<section class="card"><p class="card-title">{esc(entry.rows_title)}</p>'
              f"{_table(entry.columns, entry.rows)}</section>" if entry.rows else "")
    tree = _tree_link(entry.tree_href) if entry.tree_href else ""
    content = ('<div class="entry">'
               f'<p class="crumbs"><a href="/wiki">Wiki</a> › '
               f'<a href="/wiki/{entry.section}">{esc(section_title)}</a>{crumb}</p>'
               f'<article class="card"><p class="card-title">{_mark(entry.accent)}'
               f'{esc(entry.kicker)}</p><div class="tree-title"><h1>{esc(entry.title)}</h1>{tree}</div>'
               f'<button type="button" class="run bookmark" hidden>Bookmark</button>{stat}'
               f'<div class="text">{text}{blocks}</div>{extra}{source}{adjacent}</article>{charms}</div>')
    if entry.section == "martial-arts":
        content += _READER
    description = entry.paragraphs[0] if entry.paragraphs else entry.title
    return page(f"{entry.title} — {_WIKI}", content, current="wiki",
                username=auth.current_username(), description=description,
                heading=_HEADING, splat=entry.theme)


def _search_tables(listing: wv.ListPage) -> str:
    """Return the search matches of one section. A section with columns for each
    group gets one table for each group, because the columns of the groups differ."""
    if not listing.group_columns:
        return _table(listing.columns, listing.rows)
    parts, start = [], 0
    for end in range(1, len(listing.rows) + 1):
        if end == len(listing.rows) or listing.rows[end].group != listing.rows[start].group:
            group = listing.rows[start].group
            parts.append(f'<p class="crumbs muted">{esc(group)}</p>'
                         + _table(listing.group_columns.get(group, listing.columns),
                                  listing.rows[start:end]))
            start = end
    return "".join(parts)


def _st_screen_page(ruleset: RuleSet):
    """Return the Storyteller screen: one card for each group of tables."""
    screen = ruleset.st_screen
    cards = []
    for group in screen.groups if screen else []:
        tables = []
        for table in group.tables:
            head = "".join(f'<th scope="col">{esc(c)}</th>' for c in table.columns)
            body = "".join(
                "<tr>" + "".join(f'<td data-label="{esc(label)}">{esc(cell)}</td>'
                                 for label, cell in zip(table.columns, row)) + "</tr>"
                for row in table.rows)
            note = f'<p class="source muted">{esc(table.note)}</p>' if table.note else ""
            tables.append(f'<h2 class="ref">{esc(table.title)}</h2>'
                          f'<table class="table ref"><thead><tr>{head}</tr></thead>'
                          f"<tbody>{body}</tbody></table>{note}")
        cards.append(f'<section class="card"><p class="card-title">{esc(group.title)}</p>'
                     f'{"".join(tables)}</section>')
    content = ('<p class="crumbs"><a href="/wiki">Wiki</a> › ST Screen</p>'
               + ("".join(cards) or '<section class="card empty muted">No tables.</section>'))
    title = screen.title if screen and screen.title else "ST Screen"
    return page(f"{title} — {_WIKI}", content, current="wiki",
                username=auth.current_username(), heading=_HEADING,
                description="Storyteller reference tables for Exalted First Edition: "
                            "combat, actions, health, hazards and core rules.")


def _index_page(ruleset: RuleSet, q: str = ""):
    search = ('<form class="wiki-search" method="get" action="/wiki" role="search">'
              f'<input type="search" name="q" aria-label="Search the wiki" placeholder="Search the wiki" '
              f'value="{esc(q)}"><button class="run" type="submit">Search</button></form>')
    if q.strip():
        sections = []
        for listing, action in wv.search_all(ruleset, q):
            more = (f'<p><a href="{esc(href(action, q=q))}">All {listing.total:,} '
                    f"results in {esc(listing.title)}</a></p>"
                    if listing.total > len(listing.rows) else "")
            sections.append(f'<section class="card"><p class="card-title">{esc(listing.title)}'
                            f"</p>{_search_tables(listing)}{more}</section>")
        results = "".join(sections) or '<section class="card empty muted">Nothing matches this search.</section>'
        results = '<p class="crumbs"><a href="/wiki">Wiki</a> › Search</p>' + results + _READER
    else:
        links = "".join(_browse_link(f"/wiki/{s.slug}", s.title, nav.SECTION_ICONS[s.slug], s.count)
                        for s in wv.section_counts(ruleset))
        results = f'<nav class="browse" aria-label="Wiki sections">{links}</nav>'
    content = f'<div class="wiki-index">{search}<div id="wiki-library"></div>{results}</div>'
    return page(_WIKI, content, current="wiki", username=auth.current_username(),
                heading=_HEADING,
                description="Charms, spells, thaumaturgy, martial arts, Merits and Flaws, "
                            "Backgrounds, castes, equipment and artifacts for Exalted "
                            "First Edition.")


def _entry_route(ruleset: RuleSet, lookup: Callable[[RuleSet, str], Optional[wv.EntryPage]]):
    """Return an endpoint that shows the entry with the id of the path, or a 404."""
    def endpoint(entry_id: str):
        entry = lookup(ruleset, entry_id)
        if entry is None:
            return not_found(f"The wiki has no entry {entry_id!r}.",
                             auth.current_username(), current="wiki")
        if entry.section == "charms":
            return _entry_page(entry, *_charm_links(ruleset, entry_id))
        return _entry_page(entry)
    return endpoint


def register_wiki(ruleset: RuleSet, entries: dict[str, str]) -> None:
    """Register the wiki routes against the BOOK ruleset `ruleset`. Replace earlier
    routes of the same paths.

    ⚠ `ruleset` must have no custom layer. See the module docstring.
    """
    titles = JSONResponse(entries, headers={"Cache-Control": "public, max-age=3600"})
    app.remove_route("/wiki/titles.json")
    app.add_api_route("/wiki/titles.json", lambda: titles, methods=["GET", "HEAD"],
                      include_in_schema=False)

    def index(q: str = ""):
        return _index_page(ruleset, q)

    # An explicit page number bypasses the category picker, including page 1.
    def charms(splat: str = "", category: str = "", q: str = "", page: int = 0,
               tree: bool = False, focus: str = ""):
        if tree:
            return _tree_page(ruleset, category, splat, focus)
        return _list_page(page, wv.charm_list(ruleset, splat=splat, category=category,
                                              query=q, page=page),
                          "Every Charm in the builder, by Exalt type and category, "
                          "for Exalted First Edition.")

    style_entry = _entry_route(ruleset, wv.style_page)

    def style(entry_id: str, tree: bool = False, focus: str = ""):
        if tree:
            return _tree_page(ruleset, f"martial_arts:{entry_id}", "", focus)
        return style_entry(entry_id)

    def styles(tier: str = "", q: str = "", page: int = 0):
        return _list_page(page, wv.style_list(ruleset, tier=tier, query=q,
                                              page=page),
                          "The martial-arts styles of Exalted First Edition, with their Charms.")

    def spells(circle: str = "", q: str = "", page: int = 0):
        return _list_page(page, wv.spell_list(ruleset, circle=circle, query=q,
                                              page=page),
                          "The spells of Exalted First Edition, by Circle.")

    def merits(kind: str = "", category: str = "", q: str = "", page: int = 0):
        return _list_page(page, wv.merit_list(ruleset, kind=kind, category=category,
                                              query=q, page=page),
                          "The Merits and Flaws of Exalted First Edition.")

    def backgrounds(splat: str = "", q: str = "", page: int = 0):
        return _list_page(page, wv.background_list(ruleset, splat=splat, query=q,
                                                   page=page),
                          "The Backgrounds of Exalted First Edition, with the text of each rating.")

    def reference(build: Callable[..., wv.ListPage], description: str):
        """Return the endpoint of a list page whose one filter is `kind`."""
        def endpoint(kind: str = "", q: str = "", page: int = 0):
            return _list_page(page, build(ruleset, kind=kind, query=q, page=page),
                              description)
        return endpoint

    def castes(splat: str = "", q: str = "", page: int = 0):
        return _list_page(page, wv.caste_list(ruleset, splat=splat, query=q,
                                              page=page),
                          "The castes and aspects of each Exalt type of Exalted First "
                          "Edition, with their anima powers.")

    def artifacts(rating: str = "", tag: str = "", q: str = "", page: int = 0):
        return _list_page(page, wv.artifact_list(ruleset, rating=rating, tag=tag, query=q,
                                                 page=page),
                          "The rated artifacts of Exalted First Edition.")

    for slug, build, lookup, description in (
            ("thaumaturgy", wv.thaumaturgy_list, wv.thaumaturgy_page,
             "The thaumaturgy of Exalted First Edition: Arts, Sciences, rituals and formulas."),
            ("powers", wv.power_list, wv.power_page,
             "The Dragon-King Paths and the elemental powers of Exalted First Edition."),
            ("traits", wv.trait_list, wv.trait_page,
             "The Attributes, Abilities, Virtues, Natures and Virtue Flaws of Exalted First "
             "Edition."),
            ("equipment", wv.equipment_list, wv.equipment_page,
             "The weapons, armor, goods and magical materials of Exalted First Edition.")):
        replace_route(f"/wiki/{slug}", reference(build, description), name=f"wiki-{slug}")
        replace_route(f"/wiki/{slug}/{{entry_id}}", _entry_route(ruleset, lookup),
                      name=f"wiki-{slug}-entry")
    replace_route("/wiki/castes", castes, name="wiki-castes")
    replace_route("/wiki/castes/{entry_id}", _entry_route(ruleset, wv.caste_page),
                  name="wiki-caste")
    replace_route("/wiki/artifacts", artifacts, name="wiki-artifacts")
    replace_route("/wiki/artifacts/{entry_id}", _entry_route(ruleset, wv.artifact_page),
                  name="wiki-artifact")
    replace_route("/wiki/st-screen", lambda: _st_screen_page(ruleset), name="wiki-st-screen")

    replace_route("/wiki", index, name="wiki")
    replace_route("/wiki/charms", charms, name="wiki-charms")
    replace_route("/wiki/charms/{entry_id}", _entry_route(ruleset, wv.charm_page),
                  name="wiki-charm")
    replace_route("/wiki/martial-arts", styles, name="wiki-styles")
    replace_route("/wiki/martial-arts/{entry_id}", style, name="wiki-style")
    replace_route("/wiki/spells", spells, name="wiki-spells")
    replace_route("/wiki/spells/{entry_id}", _entry_route(ruleset, wv.spell_page),
                  name="wiki-spell")
    replace_route("/wiki/merits", merits, name="wiki-merits")
    replace_route("/wiki/merits/{entry_id}", _entry_route(ruleset, wv.merit_page),
                  name="wiki-merit")
    replace_route("/wiki/backgrounds", backgrounds, name="wiki-backgrounds")
    replace_route("/wiki/backgrounds/{entry_id}",
                  _entry_route(ruleset, wv.background_page),
                  name="wiki-background")
