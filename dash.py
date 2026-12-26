#!/usr/bin/env python3
"""tw dash: your tasks at a glance, in the terminal. The nag, totals, what's due, your own panels.

  tw dash                       the tasks in the active context, as in task's own reports
  tw dash project:home +roof    any filter, on top of the context
  tw dash --all                 every task, whatever the context
  tw dash --panels=nag,due      only these panels, in this order

~/.task/config/dashboard.rc chooses the panels and adds yours, for tw-web's Dashboard as well:

  dashboard.panels             = nag, tiles, due, bills, recent
  dashboard.panel.bills.title  = Bills
  dashboard.panel.bills.filter = project:exp or +bill
  dashboard.panel.bills.limit  = 5
  dashboard.range              = 30        (days of completions: 30, 90, 365 or all)

Built in: nag, tiles, due, recent, done, projects, ages; tw-web also has time. A line in ~/.task/local.rc
wins, for this machine.

The nag goes by smart-nag's own rules, in smart-nag.rc (tw -I smart-nag), but picks from the tasks shown here, so it
follows the context and filter. smart-nag itself, and its `nag` command, look at every task on purpose.

It only reads, through `task`, and runs no hooks.
"""
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

VERSION = '0.1.0'
TASK_DIR = Path(os.environ.get('TW_TASK_DIR') or Path.home() / '.task')
PANELS = ('nag', 'tiles', 'due', 'recent', 'time', 'done', 'projects', 'ages')      # tw-web's too, in the same order
RANGES = ('30', '90', '365', 'all')
TASK = ['task', 'rc.hooks=off', 'rc.confirmation=no', 'rc.verbose=nothing', 'rc.context=none', 'rc.recurrence=no',
        'rc.color=off', 'rc.json.array=on']
DAY = timedelta(days=1)


class Oops(Exception):
    """Something to tell the user, without a traceback."""


# ── task ──
def task(*args):
    try:
        r = subprocess.run([*TASK, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise Oops('task is not installed, or not on your PATH')
    said = [l.strip() for l in r.stderr.splitlines() if l.strip() and ' override' not in l]
    if r.returncode and said:
        raise Oops(said[-1])
    return r.stdout


def words(expr):
    try:
        found = shlex.split(expr)
    except ValueError as e:
        raise Oops(f'{expr}: {e}')
    bad = next((w for w in found if re.match(r'rc[.:=]', w)), None)
    if bad:
        raise Oops(f"a filter can't change settings: {bad}")
    return found


def matching(filter_words):
    """The UUIDs that match. The filter comes after the command: task takes the first word that can be a command
    as the command, so before it `done` or `execute` in a filter would run."""
    return set(task('_uuids', '(', *filter_words, ')').split())


def active_context():
    """(the active context's name, its filter), or (None, None)."""
    r = subprocess.run(['task', 'rc.hooks=off', 'rc.verbose=nothing', '_show'], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    rc = dict(l.partition('=')[::2] for l in r.stdout.splitlines())
    name = rc.get('context') or None
    return (name, rc.get(f'context.{name}.read') or rc.get(f'context.{name}')) if name and name != 'none' else (None, None)


# ── dashboard.rc: the same rules as tw-web's tw_dash.py (tests/test_dash_cli.py compares them) ──
def _rc(path):
    try:
        lines = Path(path).read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return {}
    pairs = (line.split('#', 1)[0].partition('=') for line in lines)
    return {k.strip(): v.strip() for k, eq, v in pairs if eq}


def settings(task_dir):
    """config/dashboard.rc, with this station's local.rc on top: which panels, in what order, and your own. A mistake
    is a line in `problems`, and leaves the rest working. Nothing here can run a program: the file is synced."""
    rc = {k: v for f in ('config/dashboard.rc', 'local.rc') for k, v in _rc(Path(task_dir) / f).items()
          if k.startswith('dashboard.')}
    own, problems = {}, []
    out = {'range': '90', 'own': own, 'problems': problems}
    for key, value in rc.items():
        m = re.fullmatch(r'dashboard\.panel\.([A-Za-z0-9_-]+)\.(title|filter|limit)', key)
        if m and m[1] in PANELS:
            problems.append(f'{key}: {m[1]} is a built-in panel; give yours another name')
        elif m and m[2] == 'limit' and not re.fullmatch(r'[1-9]\d{0,2}', value):
            problems.append(f'{key}: a number from 1 to 999')
        elif m:
            own.setdefault(m[1], {'title': m[1], 'filter': '', 'limit': 10})[m[2]] = int(value) if m[2] == 'limit' else value or m[1]
        elif key == 'dashboard.range':
            if value in RANGES:
                out['range'] = value
            else:
                problems.append(f'{key}: one of {", ".join(RANGES)}')
        elif key != 'dashboard.panels':
            problems.append(f'{key}: not a setting the Dashboard knows')
    for name in [n for n in own if not rc.get(f'dashboard.panel.{n}.filter')]:
        problems.append(f'dashboard.panel.{name}.filter is missing')
        del own[name]
    asked = [n.strip() for n in rc.get('dashboard.panels', '').split(',') if n.strip()]
    problems += [f'dashboard.panels: no panel called {n}' for n in asked if n not in PANELS and n not in own
                 and f'dashboard.panel.{n}.filter is missing' not in problems]
    asked = list(dict.fromkeys(n for n in asked if n in PANELS or n in own))
    after = PANELS.index('recent') + 1
    out['panels'] = asked or [*PANELS[:after], *own, *PANELS[after:]]
    return out


# ── text ──
def when(s):
    """20261226T161343Z, as local time; None if it isn't one."""
    try:
        return datetime.strptime(s or '', '%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc).astimezone()
    except ValueError:
        return None


def clean(s):
    """Task text as one line: no control characters, which could move the cursor or worse."""
    return ''.join(' ' if c in '\n\t\r' else c for c in str(s) if c in '\n\t\r' or unicodedata.category(c)[0] != 'C' or c == '\u200d')


def width(s):
    return sum(0 if unicodedata.combining(c) or c in '\u200d\ufe0f' else 2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in s)


def fit(s, room):
    """Cut to `room` columns with …, or filled up to it."""
    if width(s) <= room:
        return s + ' ' * (room - width(s))
    while s and width(s) > room - 1:
        s = s[:-1]
    return s + '…' + ' ' * (room - 1 - width(s))


class Screen:
    def __init__(self, columns, color):
        self.columns, self.color, self.lines = columns, color, []

    def paint(self, code, s):
        return f'\033[{code}m{s}\033[0m' if self.color and s else s

    def bold(self, s): return self.paint('1', s)
    def dim(self, s): return self.paint('2', s)
    def red(self, s): return self.paint('31', s)
    def yellow(self, s): return self.paint('33', s)
    def blue(self, s): return self.paint('34', s)

    def say(self, line=''):
        self.lines.append(line.rstrip())

    def head(self, title, note=''):
        self.say()
        title = fit(title, self.columns).rstrip()
        note = fit(str(note), max(0, self.columns - width(title) - 2)).rstrip() if self.columns - width(title) > 6 else ''
        self.say(self.bold(title) + (self.dim(f'  {note}') if note else ''))


# ── the panels ──
class Dashboard:
    def __init__(self, screen, tasks, conf, now):
        self.s, self.tasks, self.conf, self.now = screen, tasks, conf, now
        self.today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        self.kept = [t for t in tasks if t['status'] in ('pending', 'waiting')]
        self.open = [t for t in self.kept if not ((when(t.get('wait')) or now) > now)]
        self.ends = [when(t['end']) for t in tasks if t['status'] == 'completed' and when(t.get('end'))]
        due = sorted(((when(t['due']), t) for t in self.kept if when(t.get('due'))), key=lambda d: d[0])
        self.late = [t for at, t in due if at < now]
        self.soon = [t for at, t in due if now <= at < now + 7 * DAY]

    def day(self, at):
        away = (at.date() - self.now.date()).days
        if -1 <= away <= 1:
            return ('Yesterday', 'Today', 'Tomorrow')[away + 1]
        if 1 < away < 7:
            return at.strftime('%A')
        return f'{at:%b} {at.day}' + ('' if at.year == self.now.year or abs(away) < 180 else f' {at.year}')

    def ago(self, at):
        m = max(0, int((self.now - at).total_seconds() // 60))
        return 'just now' if m < 1 else f'{m} min ago' if m < 60 else f'{m // 60} h ago' if m < 1440 else f'{m // 1440} d ago'

    def rows(self, rows, limit):
        """[(mark, ID, when, task)], one line each: the description gets the room that's left."""
        shown = rows[:limit]
        if not shown:
            return
        n_id = max(len(str(i or '')) for _, i, _, _ in shown)
        n_at = max(width(at) for _, _, at, _ in shown)
        room = self.s.columns - n_id - n_at - 7
        n_p = min(max(width(clean(t.get('project', ''))) for *_, t in shown), max(0, room // 3)) if room >= 40 else 0
        for mark, i, at, t in shown:
            line = f"{mark} {self.s.dim(f'{i or str():>{n_id}}')}  {fit(at, n_at)}  "
            line += fit(clean(t['description']), room - (n_p + 1 if n_p else 0))
            self.s.say(line + (' ' + self.s.dim(fit(clean(t.get('project', '')), n_p)) if n_p else ''))
        if len(rows) > limit:
            self.s.say(self.s.dim(f'  and {len(rows) - limit} more'))

    def dated(self, t):
        at = when(t.get('end')) or when(t.get('due'))
        late = at and not t.get('end') and at < self.now
        return self.s.red('▲') if late else ' ', t.get('id'), self.day(at) if at else '', t

    def nag(self):
        """smart-nag's first rule with a task among these, in its own words."""
        lib, rc = TASK_DIR / 'scripts/tw_condition_lib.py', TASK_DIR / 'config/smart-nag.rc'
        if not (lib.is_file() and rc.is_file()):
            return
        spec = importlib.util.spec_from_file_location('tw_condition_lib', lib)
        rules = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rules)
        for c in rules.load_rc(rc, app_prefix='nag')[1]:
            if c.get('type', 'nag') != 'nag' or not c.get('filter', '').strip():
                continue
            try:
                hits = matching(words(c['filter']))
            except Oops as e:
                self.s.say(self.s.dim(f"smart-nag.rc: {c['name']}: {e}"))
                continue
            found = rules.sort_tasks([t for t in self.kept if t['uuid'] in hits], c.get('sort', ''))
            if found:
                late = when(found[0].get('due')) and when(found[0]['due']) < self.now
                said = clean(rules.compute_action(c.get('msg', ''), found[0], count=len(found)))
                return self.s.say((self.s.red('▲') if late else self.s.yellow('●')) + ' ' + self.s.bold(said))

    def tiles(self):
        since, _ = self.buckets()
        name = {'30': 'done in 30 days', '90': 'done in 13 weeks', '365': 'done in 12 months', 'all': 'done in all'}[self.conf['range']]
        hidden = len(self.kept) - len(self.open)
        late = f'{len(self.late)} overdue'
        parts = [self.s.bold(f'{len(self.open)} open') + (f' (+{hidden} waiting)' if hidden else ''),
                 self.s.red(late) if self.late else late, f'{len(self.soon)} due in 7 days',
                 f'{sum(e >= self.today for e in self.ends)} done today', f'{sum(e >= since for e in self.ends)} {name}']
        plain, line, used = [re.sub(r'\033\[\d+m', '', p) for p in parts], '', 0
        for p, q in zip(parts, plain):                   # wraps between totals, not inside one
            if used and used + 3 + len(q) > self.s.columns:
                self.s.say(line)
                line, used = '', 0
            line, used = line + (' · ' if used else '') + p, used + (3 if used else 0) + len(q)
        self.s.say(line)

    def due(self):
        self.s.head('Overdue and due in the next 7 days')
        self.rows([self.dated(t) for t in self.late + self.soon], 12)
        if not self.late + self.soon:
            self.s.say(self.s.dim('  Nothing overdue, and nothing due this week.'))

    def recent(self):
        self.s.head('Latest changes')
        def verb(t):
            return {'completed': 'done', 'deleted': 'deleted'}.get(t['status']) or (
                'added' if t.get('entry') == t['modified'] else 'started' if t.get('start') else 'changed')
        latest = sorted((t for t in self.tasks if when(t.get('modified')) and t['status'] != 'recurring'), key=lambda t: t['modified'], reverse=True)
        self.rows([(' ', t.get('id'), f"{verb(t):<8}{self.ago(when(t['modified']))}", t) for t in latest[:5]], 5)
        if not latest:
            self.s.say(self.s.dim('  No tasks here yet.'))

    def buckets(self):
        """(where the range starts, [the start of each day, week or month in it])."""
        r, today = self.conf['range'], self.today
        midnight = lambda d: datetime(d.year, d.month, d.day).astimezone()          # DST: not today's offset
        if r == '30':
            starts = [midnight(today.date() - i * DAY) for i in range(29, -1, -1)]
        elif r == '90':
            monday = today.date() - today.weekday() * DAY
            starts = [midnight(monday - 7 * i * DAY) for i in range(12, -1, -1)]
        else:
            first = min(self.ends, default=today)
            n = 11 if r == '365' else (today.year - first.year) * 12 + today.month - first.month
            month = today.year * 12 + today.month - 1
            starts = [datetime((month - i) // 12, (month - i) % 12 + 1, 1).astimezone() for i in range(n, -1, -1)]
        return starts[0], starts

    def done(self):
        _, starts = self.buckets()
        starts = starts[-max(1, (self.s.columns - 4) // 2):]
        counts = [0] * len(starts)
        for e in self.ends:
            i = sum(s <= e for s in starts) - 1
            if i >= 0:
                counts[i] += 1
        unit, top = {'30': 'day', '90': 'week'}.get(self.conf['range'], 'month'), max(counts)
        self.s.head(f'Done per {unit}', f'most {top}, this {unit} {counts[-1]}' if top else '')
        if not top:
            return self.s.say(self.s.dim('  Nothing completed in this time.'))
        bars = ' '.join('▁▂▃▄▅▆▇█'[max(0, -(-c * 8 // top) - 1)] if c else '·' for c in counts)
        self.s.say('  ' + self.s.blue(bars))
        a, b = f'{starts[0]:%b} {starts[0].day}', f'{starts[-1]:%b} {starts[-1].day}'
        self.s.say('  ' + self.s.dim(a + ' ' * max(1, len(bars) - len(a) - len(b)) + b))

    def projects(self):
        tops = {t.get('project', '').split('.')[0] for t in self.open}
        by = {}
        for t in self.open:                              # in one project: its sub-projects
            name = clean(t.get('project', '') if len(tops) == 1 else t.get('project', '').split('.')[0]) or 'no project'
            by[name] = by.get(name, 0) + 1
        rows = sorted(by.items(), key=lambda r: (-r[1], r[0]))
        if len(rows) > 9:
            rows = rows[:8] + [(f'{len(rows) - 8} others', sum(n for _, n in rows[8:]))]
        self.s.head('Open tasks by project')
        if not rows:
            return self.s.say(self.s.dim('  No open tasks here.'))
        names, most = min(20, max(width(n) for n, _ in rows)), max(n for _, n in rows)
        room = max(5, min(40, self.s.columns - names - 9))
        for name, n in rows:
            eighths = max(1, round(n * room * 8 / most))
            bar = '█' * (eighths // 8) + ' ▏▎▍▌▋▊▉'[eighths % 8].strip()
            self.s.say(f'  {fit(name, names)} {self.s.blue(bar)} {n}')

    def ages(self):
        steps = [('under a week', 7), ('1-4 weeks', 28), ('1-3 months', 91), ('3-6 months', 182), ('6-12 months', 365), ('over a year', 10 ** 6)]
        counts = [0] * len(steps)
        for t in self.open:
            if when(t.get('entry')):
                counts[next(i for i, (_, most) in enumerate(steps) if (self.now - when(t['entry'])) / DAY < most)] += 1
        self.s.head('Age of open tasks')
        line = '  '
        for part in [f'{name} {n}' for (name, _), n in zip(steps, counts) if n] or ['No open tasks here.']:
            if len(line) > 2 and len(line) + 3 + len(part) > self.s.columns:
                self.s.say(line)
                line = '  '
            line += (' · ' if len(line) > 2 else '') + part
        self.s.say(line)

    def own(self, name):
        p = self.conf['own'][name]
        try:
            found, hits = words(p['filter']), None
            hits = matching(found)
        except Oops as e:
            self.s.head(clean(p['title']))
            return self.s.say(self.s.dim(f"  This panel's filter doesn't work: {e}"))
        named = any(re.match(r'\(*(status[.:]|uuid[.:]|[+-](PENDING|COMPLETED|DELETED|WAITING)\b)', w) for w in found)
        rows = [t for t in (self.tasks if named else self.open) if t['uuid'] in hits]
        far = datetime.max.replace(tzinfo=timezone.utc)
        rows.sort(key=lambda t: t.get('entry', ''), reverse=True)
        rows.sort(key=lambda t: when(t.get('due')) or far)
        rows.sort(key=lambda t: t.get('end', ''), reverse=True)
        self.s.head(clean(p['title']), len(rows))
        self.rows([self.dated(t) for t in rows], p['limit'])
        if not rows:
            self.s.say(self.s.dim('  No tasks here.'))

    def show(self, panels):
        for name in panels:
            if name in self.conf['own']:
                self.own(name)
            elif name != 'time':                         # the past, day by day, is tw-web's
                getattr(self, name)()


def main(argv):
    everything, panels = False, None
    while argv and argv[0].startswith('-'):              # only ours, and first: -tag is a filter
        if argv[0] in ('-h', '--help'):
            print(__doc__.strip())
            return 0
        if argv[0] == '--version':
            print(f'dash {VERSION}')
            return 0
        if argv[0] == '--all':
            everything = True
        elif argv[0].startswith('--panels='):
            panels = [p.strip() for p in argv[0].partition('=')[2].split(',') if p.strip()]
        elif argv[0].startswith('--'):
            raise Oops(f'no such option: {argv[0]} (see tw dash --help)')
        else:
            break
        argv = argv[1:]
    conf = settings(TASK_DIR)
    if panels is not None:
        bad = [p for p in panels if p not in PANELS and p not in conf['own']]
        if bad or not panels:
            raise Oops(f"no panel called {', '.join(bad) or 'that'}: there are {', '.join([*PANELS, *conf['own']])}")
    now = datetime.now().astimezone()
    name, context = (None, None) if everything else active_context()
    tasks = json.loads(task('export') or '[]', strict=False)        # task writes control characters as they are
    asked = words(argv[0]) if len(argv) == 1 else words(shlex.join(argv))
    for some in ([words(context)] if context else []) + ([asked] if asked else []):
        hits = matching(some)
        tasks = [t for t in tasks if t['uuid'] in hits]
    screen = Screen(max(30, shutil.get_terminal_size().columns), sys.stdout.isatty() and not os.environ.get('NO_COLOR'))
    n = now.day
    nth = 'th' if 10 < n % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')
    about = ', '.join(([f'context {name}'] if name else []) + ([clean(shlex.join(asked))] if asked else []))
    screen.say(screen.bold(f'{now:%A} {now:%b} {n}{nth}, {now.year}') + (screen.dim(f'  {about}') if about else ''))
    Dashboard(screen, tasks, conf, now).show(panels or conf['panels'])
    if conf['problems']:
        screen.head('In dashboard.rc')
        for p in conf['problems']:
            screen.say('  ' + clean(p))
    print('\n'.join(screen.lines))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except Oops as e:
        sys.exit(f'dash: {e}')
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)     # | head
    except KeyboardInterrupt:
        sys.exit(130)
