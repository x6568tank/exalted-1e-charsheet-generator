"""
server/auth.py — the login gate of the hosted server.

The design is `docs/plans/hosting-state-model.md` section 5. It supplies:

  * `AuthGate`, a middleware that sends each request without a login to `/login`.
    The public pages are the exceptions: `/`, `/about` and `/wiki`.
  * The `/login`, `/signup` and `/logout` pages.
  * `current_user_id`, the account of the request. `server/home.py` gives each
    page the characters of that account and no other.

⚠ The gate is a MIDDLEWARE, not a call in each page. A call in each page leaves
open each route that does not make the call, and no test of an existing page
reports it. The middleware covers each route, and each new route, by default.
`OPEN_PATHS` is the list of exceptions.

⚠ The pages of `server/home.py` raise when `current_user_id` gives None. Thus a
page that the gate does not cover fails. It does not fall back to the browser key,
which serves a context to a visitor with no account.

⚠ The login state is in `app.storage.user`. NiceGUI keeps that store on the server
and keys it on the signed session cookie. Thus a logout removes the login, and a
copied cookie does not keep it.

⚠ `server/throttle.py` limits the login attempts by username. Known limit, not
solved here: the session id does not change at login. See section 5.1d.
"""

from __future__ import annotations

import asyncio
import logging
import math
from pathlib import Path
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import RedirectResponse
from nicegui import Client, app, background_tasks, context, run, ui
from starlette.middleware.base import BaseHTTPMiddleware

from . import config, db, site
from .throttle import LoginThrottle

# The paths that a visitor with no login can open. The icon is here because the
# login page shows it. "/" and "/about" are the public front page and the About
# page, by the site map of docs/plans/vtt.md section 9.4.
# The two files for crawlers are open too (`server/crawl.py`).
OPEN_PATHS = frozenset({"/", "/about", "/login", "/signup", "/logout", "/favicon.ico",
                        "/robots.txt", "/sitemap.xml", "/theme"})

# The public wiki: "/wiki" and each path under it. Section 9.5 of vtt.md.
# ⚠ Public ON PURPOSE (human's ruling). `tests/test_auth_gate.py` names
# it, thus a new public route fails that test until it is named there too.
WIKI_PATH = "/wiki"

# The page after a login with no `redirect_to`. It is gated. It lists the
# characters of the account (`server/home.py`, section 9.4).
HOME_PATH = "/home"

# The static files, the uploads and the socket of NiceGUI. A page needs them to
# render, the login page included. A client id from a gated page is necessary to
# use the upload and the socket routes, and a visitor with no login gets none.
_OPEN_PREFIXES = ("/_nicegui/", "/_nicegui_ws/")

# The keys in `app.storage.user`.
USER_ID = "user_id"
USERNAME = "username"
LOGIN_EPOCH = "login_epoch"

# Why an account needs an email. The signup form and `/account` show it.
NO_EMAIL_NOTE = "Without email, you cannot prove ownership after losing your password."

# The attribute of `app.state` that holds the account database. `register_auth_pages`
# sets it. The desktop has no accounts and does not set it: then no login epoch is
# checked. ⚠ Not a module global: a NiceGUI main-file test imports this module again,
# and the gate of an earlier import then reads a global that nothing set.
_DB_PATH_STATE = "exalted_account_db"


def db_path() -> Path | None:
    """Return the database of the login pages, or None before `register_auth_pages`."""
    return getattr(app.state, _DB_PATH_STATE, None)


def is_open_path(path: str) -> bool:
    """Return True if a visitor with no login can open `path`."""
    return (path in OPEN_PATHS or path.startswith(_OPEN_PREFIXES)
            or path == WIKI_PATH or path.startswith(WIKI_PATH + "/"))


def current_user_id() -> int | None:
    """Return the id of the account of the current request, or None.

    Return None also if the login recorded an older login epoch than the database
    holds, and remove that login. A password change, a reset, "Log out other
    devices" and a delete raise the epoch.
    """
    value = app.storage.user.get(USER_ID)
    if not isinstance(value, int):
        return None
    path = db_path()
    if path is not None and \
            app.storage.user.get(LOGIN_EPOCH, 0) != db.login_epoch(path, value):
        log_out()
        return None
    return value


def current_username() -> str | None:
    """Return the username of the account of the current request, or None.

    ⚠ Read the database, not the name that the login stored. A rename on another
    device changes the database only.
    """
    user_id = current_user_id()
    if user_id is None:
        return None
    path = db_path()
    return app.storage.user.get(USERNAME) if path is None else db.username_for(path, user_id)


def log_in(user_id: int, username: str) -> None:
    """Record the login of account `user_id` for the current browser, at the
    current login epoch of the account.

    If the current page is bound (`bind_page`), bind it again at the new epoch.
    Thus the page that changes the password does not end itself."""
    app.storage.user[USER_ID] = user_id
    app.storage.user[USERNAME] = username
    path = db_path()
    app.storage.user[LOGIN_EPOCH] = 0 if path is None else db.login_epoch(path, user_id)
    client = _current_client()
    if client is not None and client.id in _PAGES:
        _PAGES[client.id] = (user_id, app.storage.user[LOGIN_EPOCH])


# --------------------------------------------------------------------------- #
# The open pages of each login
# --------------------------------------------------------------------------- #

# The login of each open gated page: client id -> (account id, login epoch).
# ⚠ The gate checks the epoch at each HTTP request. An open page is a socket. Its
# handlers captured the account id at the build, and no request passes the gate
# again. Thus a raised epoch must end the open pages too. `end_stale_pages` does.
_PAGES: dict[str, tuple[int, int]] = {}

# Seconds between two sweeps of `start_page_sweep`. A change on the account page
# ends the pages at once. The sweep is for a change from another process, for
# example an operator reset (`server/users.py`).
SWEEP_SECONDS = 5.0


def _current_client() -> Client | None:
    try:
        return context.client
    except RuntimeError:
        return None


def bind_page(user_id: int) -> None:
    """Record that the current page belongs to the login of `user_id`.

    Call it in the build of each gated page. `chrome.require_account` calls it.
    """
    client = _current_client()
    if client is None:
        return
    _PAGES[client.id] = (user_id, int(app.storage.user.get(LOGIN_EPOCH, 0)))
    client.on_delete(lambda: _PAGES.pop(client.id, None))


def end_stale_pages() -> int:
    """End each bound page whose login epoch is older than the database epoch.
    Return the number of pages that ended.

    The browser of the page reloads, thus a login that is still good gets a new
    page. `Client.delete` removes the elements and their handlers, and the upload
    routes of the page, on the server. Thus a client that ignores the reload
    cannot use them.
    """
    path = db_path()
    if path is None:
        return 0
    ended = 0
    epochs: dict[int, int] = {}
    for client_id, (user_id, epoch) in list(_PAGES.items()):
        if user_id not in epochs:
            epochs[user_id] = db.login_epoch(path, user_id)
        if epochs[user_id] == epoch:
            continue
        _PAGES.pop(client_id, None)
        client = Client.instances.get(client_id)
        if client is None:
            continue
        # ⚠ Remove the elements first: that removes each handler and each upload
        # route at once. The client stays a short time, thus the reload reaches
        # the browser. `Client.delete` stops the outbox before it sends it.
        client.run_javascript("location.reload()")
        client.remove_all_elements()
        background_tasks.create(_delete_later(client), name="end a stale page")
        ended += 1
    return ended


async def _delete_later(client: Client) -> None:
    await asyncio.sleep(2.0)
    if not client.is_deleted and client.id in Client.instances:
        client.delete()


def start_page_sweep() -> None:
    """Run `end_stale_pages` each `SWEEP_SECONDS` while the server runs."""

    async def sweep() -> None:
        while True:
            await asyncio.sleep(SWEEP_SECONDS)
            try:
                end_stale_pages()
            except Exception:  # noqa: BLE001 - one failed sweep must not stop the next
                logging.getLogger(__name__).exception("The page sweep failed.")

    app.on_startup(lambda: background_tasks.create(sweep(), name="page sweep"))


def log_out() -> None:
    """Remove the login of the current browser."""
    app.storage.user.pop(USER_ID, None)
    app.storage.user.pop(USERNAME, None)
    app.storage.user.pop(LOGIN_EPOCH, None)


def safe_target(target: str | None) -> str:
    """Return `target` if it is a path of this server. Return `HOME_PATH` in all
    other cases.

    ⚠ The login page sends the browser to `redirect_to`. `site.is_local_path`
    refuses each target that a browser can read as an other site. An open path is
    refused, because `/logout` there logs the player out again.
    """
    if not site.is_local_path(target) or target.split("?")[0] in OPEN_PATHS:
        return HOME_PATH
    return target


def login_url(target: str) -> str:
    """Return the URL of the login page that returns to `target`."""
    return f"/login?redirect_to={quote(safe_target(target), safe='/')}"


class AuthGate(BaseHTTPMiddleware):
    """Send each request without a login to the login page.

    ⚠ Install it BEFORE `ui.run`. `ui.run` then adds the session middleware
    outside it, thus `app.storage.user` is ready when this runs.
    """

    async def dispatch(self, request: Request, call_next):
        if not is_open_path(request.url.path) and current_user_id() is None:
            return RedirectResponse(login_url(request.url.path), status_code=303)
        return await call_next(request)


def install_gate() -> None:
    """Add `AuthGate` to the NiceGUI app. Do nothing if it is there."""
    if not any(middleware.cls is AuthGate for middleware in app.user_middleware):
        app.add_middleware(AuthGate)


def wait_text(seconds: float) -> str:
    """Return the refusal text for a login that must wait `seconds`."""
    if seconds < 60:
        return f"Too many failed attempts. Try again in {math.ceil(seconds)} seconds."
    return f"Too many failed attempts. Try again in {math.ceil(seconds / 60)} minutes."


def form_frame(current: str, username: str | None = None, *, sections: tuple[tuple[str, int], ...] = ()):
    site.apply_display()
    ui.colors(primary=site.site_palette().accent)
    # The public pages have no padding around the header bar. NiceGUI pads its content.
    ui.add_head_html(f"<style>{site.style_sheet()}"
                     ".nicegui-content{padding:0;gap:0;align-items:stretch}</style>")
    ui.add_body_html(site.MENU_SCRIPT)
    ui.html(site.header_bar(current, username), sanitize=False)
    with ui.element("main").classes("page w-full"):
        if current == "account":
            ui.html('<p class="crumbs"><a href="/home">Home</a> › Account</p>', sanitize=False)
        made = []
        for title, count in sections or (("", 1),):
            if title:
                ui.label(title).props("role=heading aria-level=2").classes("account-title")
            with ui.element("div").classes("account-grid" if title else "w-full"):
                made.extend(ui.element("section").classes("card auth") for _ in range(count))
    ui.html(site.FOOTER, sanitize=False)
    return made if sections else made[0]


def password_feedback(field: ui.input) -> None:
    hint = ui.label().props("role=status").classes("text-xs q-mt-xs").mark("password-strength")

    def update() -> None:
        value = field.value or ""
        if not value:
            hint.text = ""
        elif len(value) < db.MIN_PASSWORD_LENGTH:
            hint.text = "Too short"
        elif len(value) < 12 or len(set(value)) < 6 or "password" in value.casefold():
            hint.text = "Weak · Try several unrelated words."
        else:
            hint.text = "Good length · Use a unique password."

    field.on_value_change(update)


def form_heading(title: str, lead: str) -> None:
    ui.html(f'<h1>{site.esc(title)}</h1><p class="lead muted">{site.esc(lead)}</p>',
            sanitize=False)


def form_aside(lines: list[str]) -> ui.element:
    """Draw the note area at the bottom of the card. Each item of `lines` is HTML
    that the caller escaped. Return the area, for more lines."""
    with ui.element("div").classes("aside") as area:
        for line in lines:
            ui.html(f"<p>{line}</p>", sanitize=False)
    return area


def register_auth_pages(db_path: Path, throttle: LoginThrottle | None = None) -> None:
    """Register `/login`, `/signup` and `/logout` against the database at `db_path`.

    `throttle` limits the login attempts. Omit it to make a new one.
    """
    setattr(app.state, _DB_PATH_STATE, db_path)
    throttle = LoginThrottle() if throttle is None else throttle

    @ui.page("/login", title="Log in — Exalted 1e")
    def login_page(redirect_to: str = HOME_PATH):
        target = safe_target(redirect_to)
        if current_user_id() is not None:
            return RedirectResponse(target, status_code=303)

        with form_frame("login"):
            form_heading("Log in", "Access your characters and campaigns.")
            username = ui.input("Username").props(
                "autofocus autocomplete=username autocapitalize=none spellcheck=false").classes("w-full").mark("login-username")
            password = ui.input("Password", password=True,
                                password_toggle_button=True).props(
                "autocomplete=current-password").classes("w-full").mark("login-password")
            error = ui.label().props("role=alert").classes("text-negative q-mt-xs")

            async def submit() -> None:
                name = db.normalise_username(username.value or "")
                # ⚠ `begin` counts the attempt before the await. See server/throttle.py.
                wait = throttle.begin(name)
                if wait > 0:
                    error.text = wait_text(wait)
                    password.value = ""
                    return
                user_id = await run.io_bound(
                    db.authenticate, db_path, name, password.value or "")
                if user_id is None:
                    error.text = "Wrong username or password."
                    password.value = ""
                    return
                throttle.succeeded(name)
                log_in(user_id, name)
                ui.navigate.to(target)

            password.on("keydown.enter", submit)
            ui.button("Log in", icon="login", on_click=submit).props("unelevated no-caps").classes(
                "w-full q-mt-md").mark("login-submit")
            signup = site.esc(f"/signup?redirect_to={quote(target, safe='/')}")
            with form_aside([f'No account? <a href="{signup}">Create an account</a>']):
                contact = config.admin_contact()
                if contact:
                    ui.label(f"Forgot your password? Email {contact}.").classes(
                        "muted").mark("login-contact")
        return None

    @ui.page("/signup", title="Create an account — Exalted 1e")
    def signup_page(redirect_to: str = HOME_PATH):
        target = safe_target(redirect_to)
        if current_user_id() is not None:
            return RedirectResponse(target, status_code=303)

        with form_frame("signup"):
            form_heading("Create an account", "Save characters and join campaigns.")
            username = ui.input("Username").props(
                "autofocus autocomplete=username autocapitalize=none spellcheck=false").classes("w-full").mark("signup-username")
            username.props["hint"] = f"{db.USERNAME_RULE} Case-sensitive."
            email = ui.input("Email (optional)").props("autocomplete=email type=email").classes(
                "w-full q-mt-sm").mark("signup-email")
            email.props["hint"] = NO_EMAIL_NOTE
            password = ui.input("Password", password=True,
                                password_toggle_button=True).props(
                "autocomplete=new-password").classes("w-full q-mt-sm").mark("signup-password")
            password.props["hint"] = f"At least {db.MIN_PASSWORD_LENGTH} characters."
            password_feedback(password)
            confirm = ui.input("Confirm password", password=True, password_toggle_button=True).props("autocomplete=new-password").classes(
                "w-full q-mt-sm").mark("signup-confirm")
            error = ui.label().props("role=alert").classes("text-negative q-mt-xs")

            async def submit() -> None:
                if (password.value or "") != (confirm.value or ""):
                    error.text = "Passwords don’t match."
                    return
                try:
                    user_id = await run.io_bound(
                        db.create_user, db_path, username.value or "", password.value or "",
                        email=email.value or "")
                except db.AccountError as exc:
                    error.text = str(exc)
                    return
                log_in(user_id, db.normalise_username(username.value or ""))
                ui.navigate.to(target)

            confirm.on("keydown.enter", submit)
            ui.button("Create account", icon="person_add", on_click=submit).props(
                "unelevated no-caps").classes("w-full q-mt-md").mark("signup-submit")
            login = site.esc(login_url(target))
            form_aside([f'Have an account? <a href="{login}">Log in</a>'])
        return None

    @ui.page("/logout")
    def logout_page():
        log_out()
        return RedirectResponse("/", status_code=303)
