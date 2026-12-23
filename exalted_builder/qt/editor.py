"""exalted_builder/qt/editor.py — the Edit tab: chargen and XP on one trait surface.

Input: a RuleSet and a Character from the shared context. Output: a scrollable form of
dot-track trait rows (Attributes, Abilities, Crafts, Virtues, Essence, Willpower), the
identity and structural controls, and a side column. During chargen, the side column shows
the live validation and the bonus points. After the lock, it shows the XP card and the
ledger. Mechanism: this page builds its widgets one time and changes them. During chargen,
a dot click sets the rating. After the lock, the click goes to `engine.advancement`
(decision 0013). Each change calculates the side column again from `view.build_sheet_view`
and `validate`.

⚠ This page is not a copy of the NiceGUI editor (`docs/plans/qt-port.md`, "What does NOT
translate"). The NiceGUI editor rebuilds the page on each click. This page rebuilds only
what a change moves: a dot click changes its own row and the side column. A structural
change (Exalt type, caste, origin, favoured picks) rebuilds the body.

⚠ The Downtime calculator is with the other XP controls, in the popover of the shell. See
`qt/main_window.py::_downtime_dialog`. It is not on this tab.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
)

from exalted_builder.editor_context import EditorContext
from exalted_builder.engine import (
    advancement,
    costs,
    derive,
    elder,
    health_actions,
    merits,
    validate,
)
from exalted_builder.models.character import (
    AbilityName,
    AttributeName,
    VirtueName,
)
from exalted_builder.ui import editor_actions, theme
from exalted_builder.ui import view as viewmod

from .theme import INPUT, MUTED
from .theme import accent as accent_light
from .trait_page import BODY_REBUILD_TARGETS as BODY_REBUILD_TARGETS
from .trait_page import _EditorPage, _label
from .trait_widgets import _ROW_SPACING as _ROW_SPACING
from .trait_widgets import _TINY_BUTTON
from .trait_widgets import DotTrack as DotTrack
from .trait_widgets import _build_trait_dialog as _build_trait_dialog
from .trait_widgets import _FavoredPicker as _FavoredPicker
from .trait_widgets import _FilterCombo as _FilterCombo
from .trait_widgets import _Panel as _Panel


class IdentityPage(_EditorPage):
    """The Identity tab. It holds the name, the concept and the anima, the structural
    selectors (Exalt type, caste, origin, upbringing, nature), the free-text biography, and
    the caste-info block. A structural change rebuilds this page and themes the shell
    again. The Traits page reloads when the shell shows it."""

    def __init__(self, ruleset, ctx: EditorContext, *, notify=None, on_theme_change=None,
                 on_change=None, parent=None):
        self._on_theme_change = on_theme_change
        super().__init__(ruleset, ctx, notify=notify, on_change=on_change, parent=parent)

    def _build_body(self) -> None:
        char = self._char()
        pal = theme.palette(char.exalt_type)
        locked = char.chargen_locked
        ruleset = self._ruleset
        accent = accent_light(pal)

        if locked:
            note = QLabel("Caste, Exalt type, origin and Favoured picks are fixed "
                          "at the lock — they set the rates every later purchase "
                          "is priced at.")
            note.setWordWrap(True)
            note.setStyleSheet("font-style:italic; color:#a8a5a0;")
            self._body_lay.addWidget(note)

        id_lay = self._panel("Identity")

        def field(label, text, on_change, frozen=False):
            box = QHBoxLayout()
            box.addWidget(QLabel(label))
            edit = QLineEdit(text)
            edit.setEnabled(not (locked and frozen))
            edit.textChanged.connect(on_change)
            box.addWidget(edit, 1)
            id_lay.addLayout(box)
            return edit

        field("Name", char.name, lambda t: (setattr(char, "name", t), self._changed()))
        field("Concept", char.concept, lambda t: setattr(char, "concept", t))

        # exalt type
        box = QHBoxLayout()
        box.addWidget(QLabel("Exalt type"))
        exalt_opts = {ex.id: ex.label for ex in ruleset.exalts.values()}
        exalt_opts.setdefault(char.exalt_type, char.exalt_type)
        box.addWidget(self._combo(exalt_opts, char.exalt_type, frozen=locked,
                                  on_change=self.set_exalt_type), 1)
        id_lay.addLayout(box)
        # caste
        caste_noun = ruleset.exalt_for(char.exalt_type).caste_noun
        caste_opts = {cd.id: cd.label for cd in ruleset.castes.values()
                      if cd.exalt_type == char.exalt_type}
        if caste_opts:
            caste_opts.setdefault(char.caste, char.caste)
            box = QHBoxLayout()
            box.addWidget(QLabel(caste_noun))
            box.addWidget(self._combo(caste_opts, char.caste, frozen=locked,
                                      on_change=self.set_caste), 1)
            id_lay.addLayout(box)
        # origin / upbringing
        origins = viewmod._origin_options(ruleset, char)
        if origins:
            if char.origin and char.origin not in origins:
                origins = {**origins, char.origin: char.origin}
            box = QHBoxLayout()
            box.addWidget(QLabel("Origin"))
            box.addWidget(self._combo(origins, char.origin, frozen=locked,
                                      on_change=self.set_origin), 1)
            id_lay.addLayout(box)
            ups = viewmod.upbringing_options(char.exalt_type,
                                             char.origin or next(iter(origins)))
            if ups:
                box = QHBoxLayout()
                box.addWidget(QLabel("Upbringing"))
                value = char.upbringing if char.upbringing in ups else next(iter(ups))
                box.addWidget(self._combo(ups, value, frozen=locked,
                                          on_change=self.set_upbringing), 1)
                id_lay.addLayout(box)
        # nature
        box = QHBoxLayout()
        box.addWidget(QLabel("Nature"))
        nature = QComboBox()
        nature.setEditable(True)
        for n in ruleset.nature_catalog.values():
            nature.addItem(n.name)
        if char.nature and nature.findText(char.nature) < 0:
            nature.addItem(char.nature)
        nature.setCurrentText(char.nature or "")
        nature.setEnabled(not locked)
        nature.currentTextChanged.connect(lambda t: (setattr(char, "nature", t), self._changed()))
        box.addWidget(nature, 1)
        id_lay.addLayout(box)
        field("Anima", char.anima, lambda t: setattr(char, "anima", t))

        # biography — free-fill flavour on real Character fields
        bio_lay = self._panel("Biography")
        for label, attr in (("Sex", "sex"), ("Age", "age"), ("Eye color", "eye_color"),
                            ("Hair color", "hair_color"), ("Skin color", "skin_color"),
                            ("Height", "height"), ("Weight", "weight")):
            box = QHBoxLayout()
            box.addWidget(QLabel(label))
            edit = QLineEdit(getattr(char, attr))
            edit.textChanged.connect(lambda t, a=attr: setattr(char, a, t))
            box.addWidget(edit, 1)
            bio_lay.addLayout(box)
        for label, attr in (("Description", "description"), ("Backstory", "backstory"),
                            ("Notes", "notes")):
            box = QHBoxLayout()
            box.addWidget(QLabel(label))
            edit = QTextEdit(getattr(char, attr))
            edit.setFixedHeight(56)
            # ⚠ Set a stylesheet on the QTextEdit ITSELF. A QTextEdit is a
            # QAbstractScrollArea inside a _Panel, and the stylesheet of the _Panel gives
            # every descendant to the QSS renderer. The viewport then paints the CARD
            # shade, and it ignores the palette of the QTextEdit. The window QSS of the
            # theme paints the frame only. A stylesheet on the widget beats both, and it
            # paints the text area the INPUT shade. Thus the field looks like a line edit.
            edit.setStyleSheet(
                f"QTextEdit {{ background:{INPUT}; border:none; border-radius:4px; }}")
            # ⚠ `QTextEdit.textChanged` sends NO argument. The signal of a QLineEdit sends
            # one. Thus read the text from the widget.
            edit.textChanged.connect(lambda a=attr, e=edit: setattr(char, a, e.toPlainText()))
            box.addWidget(edit, 1)
            bio_lay.addLayout(box)

        # The caste info panel. It holds the description, the caste Abilities or
        # Attributes, and the anima. It goes below the identity fields.
        caste_lay = self._panel("Caste")
        caste_def = ruleset.castes.get(char.caste)
        splat_has_castes = any(cd.exalt_type == char.exalt_type
                               for cd in ruleset.castes.values())
        if caste_def:
            info = QLabel(f"{caste_def.label} {caste_noun}")
            info.setStyleSheet(f"font-weight:bold; color:{accent};")
            caste_lay.addWidget(info)
            if caste_def.description:
                desc = QLabel(caste_def.description)
                desc.setWordWrap(True)
                desc.setStyleSheet("color:#a8a5a0;")
                caste_lay.addWidget(desc)
            if caste_def.caste_attributes:
                line = QLabel(f"{caste_noun} Attributes: " + ", ".join(
                    _label(a.value) for a in caste_def.caste_attributes))
            elif caste_def.caste_abilities:
                line = QLabel(f"{caste_noun} Abilities: " + ", ".join(
                    _label(a.value) for a in caste_def.caste_abilities))
            else:
                line = None
            if line:
                line.setWordWrap(True)
                line.setStyleSheet("font-style:italic; color:#a8a5a0;")
                caste_lay.addWidget(line)
            if caste_def.anima_powers:
                anima = QLabel("Anima Power")
                anima.setStyleSheet(f"font-weight:bold; color:{accent};")
                caste_lay.addWidget(anima)
                ap = QLabel(caste_def.anima_powers)
                ap.setWordWrap(True)
                ap.setStyleSheet("color:#a8a5a0;")
                caste_lay.addWidget(ap)
        elif splat_has_castes:
            caste_lay.addWidget(QLabel("Unknown caste"))
        else:
            splat = QLabel(ruleset.exalt_for(char.exalt_type).label)
            splat.setStyleSheet(f"font-weight:bold; color:{accent};")
            caste_lay.addWidget(splat)
            caste_lay.addWidget(QLabel("Not one of the Chosen — no caste, no Charms, "
                                      "Essence 1."))

        self._build_camp_panel(locked, accent)

    def _build_camp_panel(self, locked: bool, accent: str) -> None:
        """The Training Camp & Calling panel (Cult of the Illuminated), or nothing.

        Draw this panel only when the ORIGIN uses camps. In any other case,
        `build_camp_view` returns None, thus no other splat gets an empty panel. Every
        write goes through `engine.camp_actions`. This method draws the view only."""
        ruleset, char = self._ruleset, self._char()
        cv = viewmod.build_camp_view(ruleset, char)
        if cv is None:
            return
        # Cult p.96 gives a Dragon-Blooded a camp and no Calling. Thus the heading names
        # what the panel CONTAINS. It must not name a control that is absent.
        camp_lay = self._panel("Training Camp & Calling" if cv.calling_options
                               else "Training Camp")
        # ⚠ Use TWO columns only when a Calling fills the second column. A Cult
        # Dragon-Blooded has a camp and no Calling (p.96). An empty half of the panel reads
        # as content that did not load.
        two_columns = bool(cv.calling_options)
        if two_columns:
            row = QHBoxLayout()
            row.setSpacing(24)
            camp_lay.addLayout(row)
        else:
            row = None

        # The left column holds the camp, its minimums and its free-Charm package.
        left = QVBoxLayout()
        left.setSpacing(_ROW_SPACING)
        (row.addLayout(left, 1) if two_columns else camp_lay.addLayout(left))
        pick_row = QHBoxLayout()
        pick_row.addWidget(QLabel("Training camp"))
        camp_combo = self._combo(
            dict(cv.camp_options), cv.camp_id or None, frozen=locked,
            placeholder="— choose a camp —",
            on_change=lambda cid: cid and self.set_camp(cid))
        camp_combo.setObjectName("camp.camp")
        pick_row.addWidget(camp_combo, 1)
        left.addLayout(pick_row)
        for text, italic in ((cv.camp_description, False),
                             ("Required Abilities: " + " · ".join(cv.minimums)
                              if cv.minimums else "", True),
                             ("Free Charms: " + ", ".join(n for _, n in cv.granted_fixed)
                              if cv.granted_fixed else "", True)):
            if not text:
                continue
            label = QLabel(text)
            label.setWordWrap(True)
            label.setStyleSheet("color:#a8a5a0;" + (" font-style:italic;" if italic else ""))
            left.addWidget(label)

        for idx, choice in enumerate(cv.choices):
            # ⚠ Read `pick`, not `is_category_choice`. A flat-pool choice also selects N
            # entries. A fixed-set choice leaves `pick` at 0, and it has no count to show.
            suffix = f" (pick {choice.pick})" if choice.pick else ""
            # ⚠ Keep an option that the page offers and `data/` cannot supply. It stays in
            # the LIST, because a hidden option misreports the rulebook. Mark that option,
            # and `camp_actions` refuses it. It must not assign nothing.
            opts = {o.key: (o.label if o.available else f"{o.label} — {o.reason}")
                    for o in choice.options}
            # A flat-pool choice has no options and no style step. The Charm list below is
            # the full control. Thus do not draw a select box with no options.
            if opts:
                sub = QHBoxLayout()
                sub.addWidget(QLabel(choice.label + suffix))
                style_combo = self._combo(
                    opts, choice.chosen_key or None, frozen=locked,
                    placeholder="— choose one —",
                    on_change=lambda key, i=idx: key and self.set_camp_choice(i, key))
                style_combo.setObjectName(f"camp.choice.{idx}")
                sub.addWidget(style_combo, 1)
                left.addLayout(sub)
            # The style is half of the choice. The package is "two Charms from ONE of four
            # martial arts" (p.90). Thus the user also selects WHICH style.
            if choice.charm_options:
                heading = QLabel(f"Which {choice.pick}?" if opts
                                 else choice.label + suffix)
                left.addWidget(heading)
                picks = QListWidget()
                picks.setObjectName(f"camp.charms.{idx}")
                picks.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
                picks.setMaximumHeight(140)
                for o in choice.charm_options:
                    item = QListWidgetItem(
                        o.label if o.meets_minimums else f"{o.label} — {o.reason}")
                    item.setData(Qt.ItemDataRole.UserRole, o.charm_id)
                    picks.addItem(item)
                    if o.charm_id in choice.chosen_charm_ids:
                        item.setSelected(True)
                picks.setEnabled(not locked)
                picks.itemSelectionChanged.connect(
                    lambda lw=picks, i=idx: self.set_camp_choice_charms(
                        i, [lw.item(r).data(Qt.ItemDataRole.UserRole)
                            for r in range(lw.count()) if lw.item(r).isSelected()]))
                left.addWidget(picks)

        # right: the Calling and what it discounts
        if two_columns:
            right = QVBoxLayout()
            right.setSpacing(_ROW_SPACING)
            row.addLayout(right, 1)
            sub = QHBoxLayout()
            sub.addWidget(QLabel("Calling"))
            calling_combo = self._combo(
                dict(cv.calling_options), cv.calling_id or None, frozen=locked,
                placeholder="— choose a Calling —",
                on_change=lambda cid: cid and self.set_calling(cid))
            calling_combo.setObjectName("camp.calling")
            sub.addWidget(calling_combo, 1)
            right.addLayout(sub)
            for text in (cv.calling_description,
                         "✧ Calling Abilities: " + ", ".join(cv.calling_abilities)
                         if cv.calling_abilities else "",
                         f"✧ {len(cv.calling_charms)} Calling Charms — discounted at "
                         f"chargen and in play" if cv.calling_charms else ""):
                if not text:
                    continue
                label = QLabel(text)
                label.setWordWrap(True)
                label.setStyleSheet("color:#a8a5a0;")
                right.addWidget(label)
            right.addStretch(1)


class TraitsPage(_EditorPage):
    """The Traits tab. It holds the favoured-pick chips, the dot tracks for Attributes,
    Abilities, Crafts, Virtues and Essence, and the read-only count of Charms and Spells. A
    dot click buys on both sides of the lock (decision 0013). The popover of the shell
    holds the validation, the bonus points and the XP."""

    def _build_body(self) -> None:
        char = self._char()
        pal = theme.palette(char.exalt_type)
        locked = char.chargen_locked
        ruleset = self._ruleset
        accent = accent_light(pal)
        caste_def = ruleset.castes.get(char.caste)
        caste_abilities = set(caste_def.caste_abilities) if caste_def else set()
        breed_bonus = (caste_def.breed_traits.attribute_bonuses
                       if caste_def and caste_def.breed_traits else {})
        cf_attr_mode = viewmod.uses_caste_favored_attributes(ruleset, char)
        favored_attrs = set(char.favored_attributes)
        b = validate.effective_budgets(ruleset, char)
        mf = merits.merits_and_flaws_calc(ruleset, char)
        essence_cap, _ = elder.essence_cap(ruleset, char)
        if mf.essence_cap_override is not None:
            essence_cap = mf.essence_cap_override
        attr_trait_cap = elder.trait_ceiling(char, ruleset, domain="attribute")
        abil_trait_cap = elder.trait_ceiling(char, ruleset, domain="ability")
        virtue_cap = (mf.virtue_cap if mf.virtue_cap is not None else merits.DOT_MAX)

        def buy(target, current, wanted, refresh, detail=""):
            return self._buy(target, current, wanted, refresh, detail)

        def track(get, setv, lo, hi, target=None, detail=""):
            return DotTrack(get, setv, lo, hi, accent=accent, target=target,
                            detail=detail, buy=buy, on_change=self._changed)

        # favoured picks
        fav_lay = self._panel("Favoured Picks")
        fav_n = validate.favored_ability_count(ruleset, char)
        if fav_n:
            label = QLabel(f"Favored abilities (pick {fav_n})")
            label.setContentsMargins(0, 2, 0, 0)
            fav_lay.addWidget(label)
            fav_lay.addWidget(_FavoredPicker(
                {a: _label(a.value) for a in AbilityName},
                list(char.favored_abilities), fav_n, accent,
                self.set_favored, frozen=locked))
        if cf_attr_mode:
            label = QLabel(f"Favored Attributes (pick {b.attribute_favored_count})")
            label.setContentsMargins(0, 2, 0, 0)
            fav_lay.addWidget(label)
            fav_lay.addWidget(_FavoredPicker(
                {a: _label(a.value) for a in AttributeName},
                list(char.favored_attributes), b.attribute_favored_count, accent,
                self.set_favored_attributes, frozen=locked))

        # attributes
        ap = "/".join(str(p) for p in validate.effective_attribute_pools(ruleset, char))
        header = viewmod.attribute_budget_summary(ruleset, char) or f"prioritise {ap}"
        attr_lay = self._panel("Attributes" if locked else f"Attributes ({header})")
        cols = QHBoxLayout()
        cols.setSpacing(24)
        attr_lay.addLayout(cols)
        for i, (category, members) in enumerate(validate.ATTRIBUTE_CATEGORIES.items()):
            if i > 0:
                cols.addWidget(self._vsep())
            group = QVBoxLayout()
            group.setSpacing(_ROW_SPACING)          # ⚠ see _ROW_SPACING
            spent_label = QLabel("")
            spent_label.setStyleSheet("font-weight:600; color:#a8a5a0;")

            def _spent_updater(label=spent_label, members=members, category=category):
                spent = sum(char.attributes[a] - min(1, editor_actions.attribute_cap(mf, a, b, attr_trait_cap))
                            for a in members)
                label.setText(f"{category} — {spent} spent")

            if not locked:
                _spent_updater()
                self._tallies.append(_spent_updater)
            group.addWidget(spent_label)
            for a in members:
                mark = "●" if a in caste_abilities else ("✦" if a in favored_attrs else "")
                extra = None
                breed = breed_bonus.get(a, 0)
                if breed:
                    extra = QLabel(f"+{breed} breed")
                    extra.setStyleSheet("color:#a8a5a0; font-style:italic;")
                row = QHBoxLayout()
                m = QLabel(mark)
                m.setFixedWidth(12)
                m.setStyleSheet(f"color:{accent};")
                row.addWidget(m)
                name = QLabel(_label(a.value))
                name.setMinimumWidth(80)
                row.addWidget(name, 1)
                self._info_button(row, lambda a=a: viewmod.attribute_info(
                    ruleset, a, char.attributes[a]), accent)
                if extra is not None:
                    row.addWidget(extra)
                cap = editor_actions.attribute_cap(mf, a, b, attr_trait_cap)
                lo = min(b.attribute_min or b.attribute_base, cap)
                t = track(lambda a=a: char.attributes[a],
                          lambda v, a=a: char.attributes.__setitem__(a, v),
                          lo, cap, target=f"attributes.{a.value}")
                row.addWidget(t)
                group.addLayout(row)
            cols.addLayout(group, 1)

        # abilities
        ab_header = ("Abilities" if locked else
                     f"Abilities ({b.ability_dots} dots; ≥{b.ability_min_caste_favored} "
                     f"caste/favoured; ≤{b.ability_cap_pre_bp} each pre-bonus)")
        ab_lay = self._panel(ab_header)
        if not locked:
            tally = QLabel("")
            tally.setStyleSheet("font-weight:600;")

            def _ability_tally(label=tally):
                if b.ability_favored_dots:
                    spent, _bp = validate.two_pool_ability_accounting(
                        b, char, char.abilities, char.crafts)
                    total = b.ability_dots + b.ability_favored_dots
                else:
                    cap = b.ability_cap_pre_bp
                    spent = (sum(min(v, cap) for a, v in char.abilities.items()
                                 if a != AbilityName.CRAFT)
                             + sum(min(cr.rating, cap) for cr in char.crafts))
                    total = b.ability_dots
                over = spent > total
                label.setText(f"{spent} / {total} dots spent")
                label.setStyleSheet("font-weight:600; color:%s;" % ("#b91c1c" if over else accent))

            _ability_tally()
            self._tallies.append(_ability_tally)
            ab_lay.addWidget(tally)
        groups = viewmod.ability_group_defs(ruleset, char.exalt_type)
        calling_marks = viewmod.calling_ability_marks(ruleset, char)
        for start in range(0, len(groups), 3):
            cols = QHBoxLayout()
            cols.setSpacing(24)
            ab_lay.addLayout(cols)
            for j, (group_label, abilities) in enumerate(groups[start:start + 3]):
                if j > 0:
                    cols.addWidget(self._vsep())
                group = QVBoxLayout()
                group.setSpacing(_ROW_SPACING)      # ⚠ see _ROW_SPACING
                if group_label:
                    g = QLabel(group_label)
                    g.setStyleSheet(f"font-weight:600; color:{accent};")
                    group.addWidget(g)
                for a in abilities:
                    mark = "●" if a in caste_abilities else ("✦" if a in char.favored_abilities else "")
                    if a in calling_marks:
                        mark += "✧"
                    if a == AbilityName.CRAFT:
                        row = QHBoxLayout()
                        m = QLabel(mark)
                        m.setFixedWidth(12)
                        m.setStyleSheet(f"color:{accent};")
                        row.addWidget(m)
                        row.addWidget(QLabel("Craft"), 1)
                        # No single rating to highlight: the rungs are per focus, so
                        # the ladder shows unmarked.
                        self._info_button(row, lambda a=a: viewmod.ability_info(ruleset, a),
                                          accent)
                        row.addWidget(QLabel("↓ per-focus"))
                        group.addLayout(row)
                        continue
                    row = QHBoxLayout()
                    m = QLabel(mark)
                    m.setFixedWidth(12)
                    m.setStyleSheet(f"color:{accent};")
                    row.addWidget(m)
                    name = QLabel(_label(a.value))
                    name.setMinimumWidth(80)
                    row.addWidget(name, 1)
                    self._info_button(row, lambda a=a: viewmod.ability_info(
                        ruleset, a, char.abilities[a]), accent)
                    t = track(lambda a=a: char.abilities[a],
                              lambda v, a=a: char.abilities.__setitem__(a, v),
                              0, abil_trait_cap, target=f"abilities.{a.value}")
                    row.addWidget(t)
                    add = QPushButton("+")
                    add.setObjectName(f"specialty.add.{a.value}")
                    add.setFixedSize(18, 18)
                    add.setStyleSheet(_TINY_BUTTON)
                    add.setToolTip(f"Add a specialty in {_label(a.value)}")
                    add.clicked.connect(lambda _=False, a=a: self._add_specialty(a))
                    row.addWidget(add)
                    group.addLayout(row)
                    self._specialty_rows(group, a, locked)
                cols.addLayout(group, 1)

        # ⚠ There is no Specialties PANEL (human's ruling). A specialty belongs to one
        # Ability. Thus this code draws it as a child row below that Ability. Do not put it
        # in its own section, where the user must select the Ability again from a dropdown.
        # `_specialty_rows` above is the full implementation.

        # crafts
        craft_cf = AbilityName.CRAFT in caste_abilities or AbilityName.CRAFT in char.favored_abilities
        cf_tag = " · Caste/Favoured" if craft_cf else ""
        craft_lay = self._panel(f"Crafts (each focus a separate Ability{cf_tag})")
        for idx, cr in enumerate(char.crafts):
            row = QHBoxLayout()
            focus = QLineEdit(cr.focus)
            focus.setPlaceholderText("craft (e.g. Smithing)")
            focus.textChanged.connect(lambda t, cr=cr: (setattr(cr, "focus", t), self._changed()))
            row.addWidget(focus, 1)
            row.addWidget(track(lambda cr=cr: cr.rating, lambda v, cr=cr: setattr(cr, "rating", v),
                                0, abil_trait_cap, target="crafts", detail=cr.focus))
            remove = QPushButton("✕")
            remove.clicked.connect(lambda _, idx=idx: self.remove_craft(idx))
            row.addWidget(remove)
            craft_lay.addLayout(row)
        add_craft = QPushButton("+ Add craft")
        add_craft.clicked.connect(self.add_craft)
        craft_lay.addWidget(add_craft)

        # virtues + essence + willpower
        ve_row = QHBoxLayout()
        ve_row.setSpacing(24)
        self._body_lay.addLayout(ve_row)
        virtues_lay = self._panel("Virtues" if locked else
                                  f"Virtues ({b.virtue_dots} dots; ≤{b.virtue_cap_pre_bp} pre-bonus)",
                                  ve_row)
        for v in VirtueName:
            row = QHBoxLayout()
            row.addWidget(QLabel(_label(v.value)))
            self._info_button(row, lambda v=v: viewmod.virtue_info(
                ruleset, v, char.virtues[v]), accent)
            row.addWidget(track(lambda v=v: char.virtues[v],
                                lambda val, v=v: char.virtues.__setitem__(v, val),
                                1, virtue_cap, target=f"virtues.{v.value}"))
            virtues_lay.addLayout(row)
        ew_lay = self._panel("Essence & Willpower", ve_row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Essence"))
        row.addWidget(track(lambda: char.essence_rating,
                            lambda v: setattr(char, "essence_rating", v),
                            1, essence_cap if locked else min(elder.DOT_MAX, essence_cap),
                            target="essence"))
        ew_lay.addLayout(row)
        # A mortal with an unlocked pool has a maximum Essence of 3. The book gives the
        # reason in the fiction: "the limit of human potential — mortals that exceed
        # Essence 3 become gods" (PG p.114).
        #
        # ⚠ This note is for DISPLAY ONLY. `advancement.raise_essence` applies the limit,
        # and the mortal XP table prices nothing above 3. This note gives the reason for
        # the refusal. It does not refuse anything. Without it, the track stops and the
        # screen gives no reason.
        #
        # ⚠ Read the CALC. Never read a Merit id. No module outside `engine/merits.py` can
        # name one. The trigger is the field that supplied the limit. Thus this note appears
        # only where the maximum is a raised 3. A mortal with an Awareness-only pool has a
        # maximum of 1, and this clause does not apply to that character.
        if char.exalt_type == "Mortal" and mf.essence_cap_override is not None \
                and char.essence_rating >= mf.essence_cap_override:
            note = QLabel("the limit of human potential — mortals that exceed "
                          "Essence 3 become gods (PG p.114)")
            note.setObjectName("essence.mortal_ceiling")
            note.setWordWrap(True)
            note.setStyleSheet(f"color:{MUTED};")
            ew_lay.addWidget(note)
        if locked:
            wp = derive.willpower(char, ruleset)
            row = QHBoxLayout()
            row.addWidget(QLabel(f"Willpower {wp}"))
            plus = QPushButton(f"+1 · {costs.willpower_step(ruleset, char, wp)} XP")
            plus.clicked.connect(lambda: self._do_trait(
                lambda: advancement.raise_willpower(ruleset, char)))
            row.addWidget(plus)
            down = QPushButton("↓")
            down.setToolTip("Permanent loss (a curse) — free, refunds no XP")
            down.clicked.connect(self._lower_willpower)
            row.addWidget(down)
            ew_lay.addLayout(row)
        else:
            row = QHBoxLayout()
            row.addWidget(QLabel("Willpower purchased"))
            spin = QSpinBox()
            spin.setRange(0, 10)
            spin.setValue(char.willpower_purchased)
            spin.valueChanged.connect(lambda v: (setattr(char, "willpower_purchased", v), self._changed()))
            row.addWidget(spin, 1)
            ew_lay.addLayout(row)

        # Astrological Colleges (Sidereal). A College is a rated Advantage with its own
        # pool. Show this panel only for a splat that has colleges. `b.college_dots` is the
        # test. This code groups the options by house label, and it marks the house of the
        # character's own Maiden with ★, because the budget has a minimum for that house.
        if b.college_dots > 0 and ruleset.colleges:
            own_house = char.caste
            college_opts = {
                col.id: (f"{'★ ' if col.house == own_house else ''}{col.name}"
                         f"  ·  {col.house_label}")
                for col in ruleset.colleges.values()
            }
            own_dots = sum(cr.rating for cr in char.colleges
                           if (c := ruleset.colleges.get(cr.college_id))
                           and c.house == own_house)
            col_lay = self._panel(
                f"Astrological Colleges ({b.college_dots} dots; "
                f"≥{b.college_min_own_house} in your Maiden's ★ house — have {own_dots}; "
                f"≤{b.college_cap_pre_bp} pre-bonus)")
            for idx, cr in enumerate(char.colleges):
                row = QHBoxLayout()
                # ⚠ Keep the row entry for an id that the catalogue does not hold. Thus the
                # combo shows that id, and it does not change to a different college.
                row_opts = (college_opts if cr.college_id in college_opts
                            else {**college_opts, cr.college_id: cr.college_id})
                row.addWidget(self._combo(
                    row_opts, cr.college_id, frozen=False,
                    on_change=lambda cid, cr=cr: (setattr(cr, "college_id", cid),
                                                  self._changed())), 1)
                # `lo=0`, because the user can DECREASE a College. ⚠ This is a usability
                # rule, not a printed rule. Crafts have the same rule
                # (`docs/status/edit-xp-merge.md`).
                row.addWidget(track(lambda cr=cr: cr.rating,
                                    lambda v, cr=cr: setattr(cr, "rating", v),
                                    0, 5, target="colleges", detail=cr.college_id))
                drop = QPushButton("✕")
                drop.setFixedWidth(28)
                drop.clicked.connect(lambda _=False, idx=idx: self.remove_college(idx))
                row.addWidget(drop)
                col_lay.addLayout(row)
            add_col = QPushButton("+ Add college")
            add_col.clicked.connect(self.add_college)
            col_lay.addWidget(add_col)

        # Permanent Resonance. It is the Abyssal Death's Taint counterpart to the temporary
        # track (p.41). Show it after the lock only, and only when the limit is not zero. A
        # limit above zero is how the engine reports that this character has the Flaw, and
        # it names no Merit id.
        # ⚠ This is the EDIT surface for that value. `qt/play.py` shows the same number
        # READ-ONLY and directs the user here, because a gain and a loss both go through
        # the XP ledger.
        perm_cap = derive.permanent_limit_cap(ruleset, char) if locked else 0
        if perm_cap:
            lim = derive.limit_label(ruleset, char)
            res_lay = self._panel(f"Permanent {lim}")
            note = QLabel(f"{char.limit_permanent} of {perm_cap} (capped at Essence). "
                          f"Gained when the temporary track overflows; shed with a "
                          f"Harrowing.")
            note.setWordWrap(True)
            note.setStyleSheet("color:#a8a5a0;")
            res_lay.addWidget(note)
            row = QHBoxLayout()
            reason = QLineEdit()
            reason.setPlaceholderText("reason (e.g. Resonance overflowed)")
            row.addWidget(reason, 1)
            gain = QPushButton("Gain (free)")
            gain.clicked.connect(lambda: self._do_trait(
                lambda: advancement.gain_permanent_resonance(
                    ruleset, char, reason.text().strip())))
            row.addWidget(gain)
            shed = QPushButton(f"Shed ({merits.PERMANENT_RESONANCE_SHED_XP} XP)")
            shed.clicked.connect(lambda: self._do_trait(
                lambda: advancement.shed_permanent_resonance(
                    ruleset, char, reason.text().strip())))
            row.addWidget(shed)
            res_lay.addLayout(row)

        # The Virtue Flaw. The splat controls it. The Dragon-Blooded, the Sidereals and the
        # Alchemicals have none. ⚠ A Limit track is a DIFFERENT question. A Sidereal has
        # Paradox and no flawed Virtue. Thus read `derive.has_virtue_flaw`. Do not read the
        # limit label.
        vf_row = QHBoxLayout()
        vf_row.setSpacing(24)
        self._body_lay.addLayout(vf_row)
        if derive.has_virtue_flaw(ruleset, char):
            vf = char.virtue_flaw
            vf_lay = self._panel("Virtue Flaw", vf_row)
            row = QHBoxLayout()
            row.addWidget(QLabel("Flawed Virtue"))
            opts = {v: _label(v.value) for v in VirtueName}
            # ⚠ Give this combo a NAME. Do not find it by position. This half of the page
            # holds three combos, and `findChildren(QComboBox)[0]` returns the Flawed
            # Virtue box to each of the three callers.
            virtue_combo = self._combo(
                opts, vf.virtue if vf else None, frozen=locked,
                placeholder="— none —",
                on_change=lambda v: v is not None and self.set_virtue_flaw_virtue(v))
            virtue_combo.setObjectName("virtue_flaw.virtue")
            row.addWidget(virtue_combo, 1)
            vf_lay.addLayout(row)

            # The SAMPLE Flaws of the book, for the Virtue that is flawed (pp.131-133). ⚠ A
            # Compassion Flaw next to a flawed Valor is an illegal pick. This list fills the
            # free-text field below. ⚠ It does not replace that field. The page states that
            # these are not the only Flaws that an Exalt can develop.
            samples = [f for f in ruleset.virtue_flaw_catalog.values()
                       if vf is not None and f.virtue == vf.virtue]
            if samples:
                row = QHBoxLayout()
                row.addWidget(QLabel("Sample Flaw"))
                sample_opts = {f.id: f.name
                               for f in sorted(samples, key=lambda f: f.name)}
                sample_combo = self._combo(
                    sample_opts, None, frozen=False,
                    placeholder="— fills the description —",
                    on_change=lambda fid: fid and self.set_virtue_flaw_sample(fid))
                sample_combo.setObjectName("virtue_flaw.sample")
                row.addWidget(sample_combo, 1)
                vf_lay.addLayout(row)

            row = QHBoxLayout()
            row.addWidget(QLabel("Description"))
            desc = QLineEdit(vf.description if vf else "")
            desc.setObjectName("virtue_flaw.description")
            desc.textChanged.connect(self.set_virtue_flaw_desc)
            row.addWidget(desc, 1)
            vf_lay.addLayout(row)

            # The user reads the Limit Break Condition at the table. Thus show it as its own
            # field. Do not put it in the description.
            picked = next((f for f in samples
                           if vf is not None and f.description == vf.description), None)
            if picked is not None and picked.limit_break:
                lb = QLabel(f"Limit Break: {picked.limit_break}")
                lb.setWordWrap(True)
                lb.setStyleSheet("color:#a8a5a0;")
                vf_lay.addWidget(lb)

        # The bonus health levels for each tier. ⚠ The stored list is a DIFFERENCE from the
        # printed track. Thus the box shows a TOTAL, and `engine/health_actions` calculates
        # the added levels or the removed levels from that total.
        hl_lay = self._panel("Bonus health levels per tier "
                             "(charms raise, curses lower)", vf_row)
        hl_row = QHBoxLayout()
        for p in health_actions.EDITABLE_TIERS:
            col = QVBoxLayout()
            col.addWidget(QLabel("-0" if p == 0 else str(p)))
            spin = QSpinBox()
            # ⚠ Give this box a NAME. Do not find it by position.
            # `findChildren(QSpinBox)[0]` returns a spin box of the Attributes panel.
            spin.setObjectName(f"health.{p}")
            spin.setRange(0, 20)
            spin.setValue(health_actions.level_total(char, p))
            spin.valueChanged.connect(
                lambda v, p=p: (health_actions.set_level_total(char, p, v),
                                self._changed()))
            col.addWidget(spin)
            hl_row.addLayout(col)
        hl_row.addStretch(1)
        hl_lay.addLayout(hl_row)

        # charms/spells — read-only here
        _slots = viewmod.charm_slot_budget(ruleset, char)
        if _slots is not None:
            charm_hdr = (f"Charm Slots {_slots.installed}/{_slots.general + _slots.dedicated} "
                         f"(G {_slots.general} · D {_slots.dedicated})")
        else:
            charm_hdr = f"Charms ({validate.charm_pick_count(ruleset, char)})"
        view = viewmod.build_sheet_view(ruleset, char)
        ep = f" & Elemental Powers ({len(view.elemental_powers)})" if view.elemental_powers else ""
        charms_lay = self._panel(f"{charm_hdr} & Spells ({len(char.spells)}){ep} — edit via the picker")
        for c in view.charms:
            charms_lay.addWidget(QLabel(f"{c.name} · {c.category}"))
        for s in view.spells:
            charms_lay.addWidget(QLabel(f"{s.name} · {s.circle}"))
        for e in view.elemental_powers:
            charms_lay.addWidget(QLabel(f"{e.name} · Elemental Powers"))
