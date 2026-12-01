"""sigtui: the terminal interface. This first version only looks: no key here changes the fleet repo or a host.

It calls the same functions as sigcli, so the two cannot disagree. Hosts are contacted only when you ask (key r), because
reaching them can make your SSH agent ask for approval. Text that came from a host or a file is shown as plain text: it
is never read as markup, and control characters are removed.
"""
import os
import subprocess

import yaml
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.widgets import DataTable, Footer, Header, Static, TabbedContent, TabPane

from . import doctor, health
from . import fleet as F

STYLE = {health.FAILING: "bold red", health.UNKNOWN: "bold magenta", health.WARN: "yellow", health.OK: "green",
         doctor.MISSING: "bold red", doctor.OPTIONAL: "yellow", "not checked": "dim"}
TABS = ("health", "hosts", "routes", "secrets", "setup")


def clean(value):
    """Printable text only (keeps newlines and tabs): nothing from outside may carry terminal control codes."""
    return "".join(c for c in str(value) if c in "\n\t" or c.isprintable())


def plain(value, style=""):
    return Text(clean(value), style=style)


def styled(status):
    return plain(status.upper() if status in (health.FAILING, health.UNKNOWN) else status, STYLE.get(status, ""))


class SigTui(App):
    TITLE = "sigtui"
    SUB_TITLE = "read-only: nothing here changes your fleet or hosts"
    CSS = """
    DataTable { height: 1fr; }
    .detail { height: 40%; border-top: solid $accent; padding: 0 1; }
    .note { padding: 0 1; height: auto; }
    """
    BINDINGS = [("r", "refresh", "Refresh this tab"), ("c", "checks", "Run the repo checks"), ("q", "quit", "Quit")] + [
        (str(i), f"tab('{name}')", name.title()) for i, name in enumerate(TABS, 1)]

    def __init__(self, fleet_path, remote=None, heads=None):
        super().__init__()
        self.fleet_path = fleet_path
        self.remote, self.heads = remote, heads      # given by tests; otherwise read when needed
        self.results = {}
        self.checking = False
        self.host_details = {}

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(initial="health"):
            with TabPane("1 Health", id="health"):
                yield Static("", id="health-note", classes="note")
                yield DataTable(id="health-table", cursor_type="row")
                with VerticalScroll(classes="detail"):
                    yield Static("", id="health-detail")
            with TabPane("2 Hosts", id="hosts"):
                yield DataTable(id="hosts-table", cursor_type="row")
                with VerticalScroll(classes="detail"):
                    yield Static("", id="hosts-detail")
            with TabPane("3 Routes", id="routes"):
                with VerticalScroll():
                    yield Static("", id="routes-text")
            with TabPane("4 Secrets", id="secrets"):
                yield Static(plain("Names and who can read them. Values are never read."), classes="note")
                yield DataTable(id="secrets-table", cursor_type="row")
            with TabPane("5 Setup", id="setup"):
                with Vertical():
                    yield DataTable(id="setup-table", cursor_type="row")
                    with VerticalScroll(classes="detail"):
                        yield Static(plain("Press c to run the fleet repo's checks."), id="checks-text")
        yield Footer()

    def on_mount(self):
        for table, columns in (("health-table", ("Status", "Host", "Applied", "First finding")),
                               ("hosts-table", ("Host", "Type", "OS", "Site", "Certificates")),
                               ("secrets-table", ("Secret", "Can read")),
                               ("setup-table", ("State", "Check", "Detail"))):
            self.query_one(f"#{table}", DataTable).add_columns(*columns)
        for loader in (self.load_health_rows, self.load_hosts, self.load_secrets, self.load_setup):
            self.guard(loader)
        self.load_routes()
        self.query_one("#health-table", DataTable).focus()

    def guard(self, loader):
        """A file that cannot be read is reported on screen; it does not end the program."""
        try:
            loader()
        except F.Problem as e:
            self.notify(clean(e), severity="error", timeout=15, markup=False)

    # ---------------------------------------------------------------- health
    def load_health_rows(self):
        table = self.query_one("#health-table", DataTable)
        table.clear()
        names = list(F.hosts(self.fleet_path))
        ranked = sorted(names, key=lambda n: (-health.RANK.get(self.results.get(n, {}).get("status"), -1), n))
        for name in ranked:
            result = self.results.get(name)
            if not result:
                table.add_row(styled("not checked"), plain(name), plain(""), plain(""), key=name)
                continue
            applied = f"{result['applied_minutes_ago']} min ago" if "applied_minutes_ago" in result else ""
            first = result["findings"][0]["text"] if result["findings"] else ""
            table.add_row(styled(result["status"]), plain(name), plain(applied), plain(first), key=name)
        if not self.results and not self.checking:
            self.set_text("health-note", "Not checked yet. Press r to ask every host (your SSH agent may ask for approval).")

    def check_hosts(self):
        if self.checking:
            return
        self.checking = True
        self.set_text("health-note", "Checking hosts...")
        self.run_health()

    @work(thread=True, exclusive=True, group="health")
    def run_health(self):
        try:
            table = F.hosts(self.fleet_path)
            heads = self.heads or {"framework": F.main_head(F.framework_dir(self.fleet_path)), "fleet": F.main_head(self.fleet_path)}
            remote = self.remote or F.remote_module(self.fleet_path)
            results = health.collect(list(table), table, remote, heads)
            self.call_from_thread(self.show_health, results, None)
        except (Exception, SystemExit) as e:  # noqa: BLE001  (the fleet's connection script exits on some errors)
            self.call_from_thread(self.show_health, None, str(e) or type(e).__name__)

    def show_health(self, results, error):
        self.checking = False
        if error is not None:
            # Old results would look current, so they go: a check that failed leaves every host unchecked.
            self.results = {}
            self.load_health_rows()
            self.set_text("health-note", f"The check could not run: {error}")
            self.set_text("health-detail", "")
            return
        self.results = {r["host"]: r for r in results}
        self.load_health_rows()
        count = {s: sum(1 for r in results if r["status"] == s) for s in (health.FAILING, health.UNKNOWN, health.WARN, health.OK)}
        self.set_text("health-note", f"{len(results)} hosts: " + ", ".join(f"{n} {s}" for s, n in count.items()) + ". Press r to check again.")
        table = self.query_one("#health-table", DataTable)
        if table.row_count:
            table.move_cursor(row=0)
            self.show_health_detail(table.coordinate_to_cell_key((0, 0)).row_key.value)

    def show_health_detail(self, name):
        result = self.results.get(name)
        if not result:
            self.set_text("health-detail", f"{name}: not checked.")
            return
        lines = [f"{name}: {result['status']}"] + [f"  - {f['text']}" for f in result["findings"]]
        self.set_text("health-detail", "\n".join(lines if result["findings"] else lines + ["  nothing to report"]))

    # ---------------------------------------------------------------- the other tabs
    def load_hosts(self):
        table = self.query_one("#hosts-table", DataTable)
        table.clear()
        hosts = F.hosts(self.fleet_path)
        secrets = F.secrets(self.fleet_path)
        self.host_details = {}
        for name, entry in hosts.items():
            table.add_row(*(plain(x) for x in (name, entry.get("type", ""), entry.get("os", ""), entry.get("site", ""),
                                               len(entry.get("cert") or []))), key=name)
            reads = [s["name"] for s in secrets if name in [r.lower() for r in s["readers"]]]
            self.host_details[name] = (yaml.safe_dump({name: entry}, sort_keys=False).rstrip()
                                       + "\n\nCan read these secrets: " + (", ".join(reads) or "none"))

    def load_secrets(self):
        table = self.query_one("#secrets-table", DataTable)
        table.clear()
        for row in F.secrets(self.fleet_path):
            readers = plain(", ".join(row["readers"])) if row["encrypted"] else plain("NOT ENCRYPTED", STYLE[health.FAILING])
            table.add_row(plain(row["name"]), readers, key=row["name"])

    def load_setup(self):
        table = self.query_one("#setup-table", DataTable)
        table.clear()
        for row in doctor.checks(self.fleet_path):
            table.add_row(styled(row["state"]), plain(row["check"]), plain(row["detail"]))

    def script_output(self, name, *args):
        """(exit status, output) of one of the fleet repo's own read-only scripts."""
        path = os.path.join(self.fleet_path, "scripts", name)
        if not os.path.isfile(path):
            return None, f"{path} is missing from the fleet repo"
        try:
            p = subprocess.run([path, *args], cwd=self.fleet_path, capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, str(e)
        return p.returncode, (p.stdout + p.stderr).strip()

    @work(thread=True, exclusive=True, group="routes")
    def load_routes(self):
        code, output = self.script_output("routes.sh")
        if code != 0:
            output = f"Could not list routes (exit {code}).\n{output}"
        self.call_from_thread(self.set_text, "routes-text", output or "no routes")

    @work(thread=True, exclusive=True, group="checks")
    def run_checks(self):
        code, output = self.script_output("preflight.sh", "--strict")
        verdict = "The checks passed." if code == 0 else f"The checks FAILED (exit {code})."
        self.call_from_thread(self.set_text, "checks-text", f"{verdict}\n{output}")

    # ---------------------------------------------------------------- keys and events
    def set_text(self, widget, text):
        self.query_one(f"#{widget}", Static).update(plain(text))

    def action_tab(self, name):
        self.query_one(TabbedContent).active = name
        tables = self.query(f"#{name}-table")
        if tables:
            tables.first().focus()

    def action_refresh(self):
        active = self.query_one(TabbedContent).active
        if active == "health":
            self.check_hosts()
        elif active == "routes":
            self.load_routes()
        else:
            self.guard({"hosts": self.load_hosts, "secrets": self.load_secrets, "setup": self.load_setup}[active])

    def action_checks(self):
        self.action_tab("setup")
        self.set_text("checks-text", "Running the checks...")
        self.run_checks()

    def on_data_table_row_highlighted(self, event):
        if event.row_key is None or event.row_key.value is None:
            return
        if event.data_table.id == "health-table" and self.results:
            self.show_health_detail(event.row_key.value)
        elif event.data_table.id == "hosts-table":
            self.set_text("hosts-detail", self.host_details.get(event.row_key.value, ""))


def run(fleet_path):
    # git must fail rather than ask for a password inside the full-screen interface.
    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    SigTui(fleet_path).run()
    return 0

