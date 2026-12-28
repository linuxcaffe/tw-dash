"""tw dash (dash.py), with the real `task` on a scratch folder. TASK_BIN: a folder with another `task` to test with."""
import importlib.util
import json
import os
import pty
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
DASH = str(HERE.parent / 'dash.py')
NAG = """condition.late.filter = +PENDING due.before:today -nonag
condition.late.msg = task <id> "<description>" is <due.age> overdue, one of {count}!
condition.late.sort = due+
condition.any.filter = +PENDING
condition.any.msg = task <id> "<description>" is next
condition.any.sort = urgency-
"""
pytestmark = pytest.mark.skipif(not shutil.which('task'), reason='needs task')


def at(days):
    return f'{datetime.now(timezone.utc) + timedelta(days=days):%Y%m%dT%H%M%SZ}'


@pytest.fixture
def dash(tmp_path):
    for d in ('config', 'scripts'):
        (tmp_path / d).mkdir()
    (tmp_path / 'rc').write_text(f'data.location={tmp_path}\ncontext.home.read=project:home\nalias.runit=execute\n')
    n = 0

    def task(description, status='pending', **kw):
        nonlocal n
        n += 1
        t = {'uuid': f'{n:08d}-0000-4000-8000-000000000000', 'description': description, 'status': status,
             'entry': at(-10), 'modified': at(-9), **kw}
        name = 'completed' if status in ('completed', 'deleted') else 'pending'
        with open(tmp_path / f'{name}.data', 'a') as f:
            f.write(json.dumps(t) + '\n')

    def run(*args, columns=80, code=0, **env):
        e = {**os.environ, 'TASKRC': str(tmp_path / 'rc'), 'TASKDATA': str(tmp_path), 'TW_TASK_DIR': str(tmp_path), 'COLUMNS': str(columns), **env}
        e['PATH'] = os.environ.get('TASK_BIN', '') + ':' + e['PATH']
        r = subprocess.run([sys.executable, DASH, *args], capture_output=True, text=True, env=e)
        assert r.returncode == code, r.stderr
        return r.stdout if not code else r.stderr
    run.task, run.dir = task, tmp_path
    run.conf = lambda text, name='config/dashboard.rc': (tmp_path / name).write_text(text)
    for f in ('pending', 'completed'):
        (tmp_path / f'{f}.data').touch()
    return run


@pytest.fixture
def some(dash):
    dash.task('mow lawn', project='home.garden', due=at(-8))
    dash.task('fix roof', project='home', due=at(2.5), tags=['big'])
    dash.task('call bank', project='money', due=at(-3))
    dash.task('someday', project='home', wait=at(30))
    dash.task('loose end')
    dash.task('washed up', 'completed', project='home', end=at(0), modified=at(0))
    dash.task('long ago', 'completed', end=at(-400), modified=at(-400))
    return dash


def test_the_totals(some):
    out = some('--panels=tiles')
    assert '4 open (+1 waiting) · 2 overdue · 1 due in 7 days · 1 done today · 1 done in 13 weeks' in out.replace('\n', ' · ').replace(' ·  · ', ' · ')


def test_the_context_applies_and_a_filter_goes_on_top(some):
    with open(some.dir / 'rc', 'a') as f:
        f.write('context=home\n')
    assert '2 open' in some('--panels=tiles') and 'context home' in some('--panels=tiles')
    assert '1 open' in some('--panels=tiles', '+big')
    assert '1 open' in some('--panels=tiles', '-big'), 'a filter may start with a -'
    assert '4 open' in some('--all', '--panels=tiles')
    assert '1 open' in some('--all', '--panels=tiles', 'project:money or +nothing'), 'one quoted expression'


def test_the_nag_follows_the_context_and_filter(some):
    (some.dir / 'config/smart-nag.rc').write_text(NAG)
    top = lambda *a: some('--panels=nag', *a).splitlines()[1]
    assert re.fullmatch(r'▲ task \d+ "mow lawn" is 1w overdue, one of 2!', top())
    assert re.fullmatch(r'▲ task \d+ "call bank" is [234]d overdue, one of 1!', top('project:money'))
    assert re.fullmatch(r'● task \d+ "fix roof" is next', top('+big'))
    assert len(some('--panels=nag', '+none').splitlines()) == 1


def test_the_nag_leaves_out_smart_nags_tags(some):
    (some.dir / 'config/smart-nag.rc').write_text('nag.tags-exclude = nonag, big\n' + NAG)
    assert len(some('--panels=nag', '+big').splitlines()) == 1
    assert '"mow lawn"' in some('--panels=nag')


def test_no_nag_without_smart_nag(some):
    assert len(some('--panels=nag').splitlines()) == 1


def test_a_filter_runs_nothing_and_sets_nothing(some):
    ran = some.dir / 'ran'
    for word in ('execute', 'runit', 'done', 'delete'):
        for args in ([word, f'touch {ran}'], [f"{word} 'touch {ran} )\n#'"]):
            subprocess.run([sys.executable, DASH, '--panels=tiles', *args], capture_output=True,
                           env={**os.environ, 'TASKRC': str(some.dir / 'rc'), 'TASKDATA': str(some.dir), 'TW_TASK_DIR': str(some.dir)})
    assert not ran.exists() and '4 open' in some('--panels=tiles')
    assert "can't change settings" in some('rc.hooks=on', code=1)
    assert 'Traceback' not in some('( +x', code=1) and 'Traceback' not in some('"open', code=1)


def test_own_panels(some):
    some.conf("""dashboard.panels = tiles, mine, old, bad, nope
dashboard.panel.mine.title = House
dashboard.panel.mine.filter = project:home or project:money
dashboard.panel.mine.limit = 2
dashboard.panel.old.filter = status:completed
dashboard.panel.bad.filter = project:x and (
""")
    out = some()
    assert re.search(r'House  3\n▲ +\d+ .*mow lawn.*\n▲ +\d+ .*call bank.*\n  and 1 more', out), out
    assert out.index('washed up') < out.index('long ago'), 'the latest finished first'
    assert "filter doesn't work" in out and 'no panel called nope' in out
    assert 'Latest changes' not in out, 'only the panels it names'
    some.conf('dashboard.panels = tiles\n', 'local.rc')
    assert 'House' not in some(), "this machine's word wins"


def test_text_cant_move_the_cursor(dash):
    dash.task('a\x1b[2Jb\nc\u202ed', project='p\x1b]0;x\x07', due=at(-1), modified=at(0))
    dash.conf('dashboard.panel.m.title = T\x1b[1m\ndashboard.panel.m.filter = +PENDING\n')
    assert not re.search(r'[\x00-\x09\x0b-\x1f\x7f\u202e]', dash())


@pytest.mark.parametrize('columns', [30, 46, 80, 200])
def test_no_line_is_wider_than_the_screen(some, columns):
    some.task('日本語の長い説明がここにあります ' * 6 + 'e\u0301' * 40, project='日本.' * 9, due=at(-2), modified=at(0))
    some.conf('dashboard.panel.m.title = Mine\ndashboard.panel.m.filter = +PENDING\n')
    spec = importlib.util.spec_from_file_location('dash_cli', DASH)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    for r in ('30', '90', '365', 'all'):
        some.conf(f'dashboard.range = {r}\n', 'local.rc')
        for line in some(columns=columns).splitlines()[1:]:
            assert m.width(line) <= columns, line


@pytest.mark.parametrize('tz', ['America/Toronto', 'Pacific/Auckland', 'UTC'])
def test_an_empty_folder_and_every_range(dash, tz):
    for r in ('30', '90', '365', 'all'):
        dash.conf(f'dashboard.range = {r}\n')
        assert '0 open' in dash(TZ=tz)


def test_color_only_on_a_terminal(some):
    assert '\033' not in some()
    for env, colored in (({}, True), ({'NO_COLOR': '1'}, False)):
        out = b''
        pid, fd = pty.fork()
        if not pid:
            os.environ.update(TASKRC=str(some.dir / 'rc'), TASKDATA=str(some.dir), TW_TASK_DIR=str(some.dir), **env)
            if not env:
                os.environ.pop('NO_COLOR', None)
            os.execv(sys.executable, [sys.executable, DASH])
        while True:
            try:
                got = os.read(fd, 4096)
            except OSError:
                break
            if not got:
                break
            out += got
        os.waitpid(pid, 0)
        assert (b'\033[31m' in out) is colored and b'mow lawn' in out


def test_options(some):
    assert 'dashboard.rc' in some('--help') and some('--version').startswith('dash ')
    assert 'no panel called nope' in some('--panels=nope', code=1)
    assert 'no such option' in some('--nope', code=1)


TW_WEB = HERE.parent.parent / 'tw-web'


@pytest.mark.skipif(not (TW_WEB / 'tw_dash.py').is_file(), reason='needs a tw-web checkout beside this one')
def test_it_reads_dashboard_rc_as_tw_web_does(dash, monkeypatch):
    monkeypatch.syspath_prepend(str(TW_WEB))
    import tw_dash
    spec = importlib.util.spec_from_file_location('dash_cli', DASH)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    for text in ('', 'dashboard.panels = due, x, nope\ndashboard.panel.x.filter = +x # y\ndashboard.panel.x.limit = 0\n',
                 'dashboard.range = 7\ndashboard.panel.due.filter = +x\ndashboard.panel.z.title = Z\ndashboard.what = 1\n',
                 'dashboard.panel.a.filter = +a\ndashboard.panel.b.title = B = b\ndashboard.panel.b.filter = +b\n'):
        dash.conf(text)
        assert m.settings(dash.dir) == tw_dash.settings(dash.dir), text


def test_coming_up(dash):
    day = lambda n: f'{datetime.now() + timedelta(days=n):%Y%m%d}'
    noon = (datetime.now() + timedelta(days=9)).replace(hour=12, minute=5, second=0).astimezone(timezone.utc)
    rc = lambda *lines: open(dash.dir / 'rc', 'a').write('\n'.join(lines) + '\n')
    assert len(dash('--panels=events').splitlines()) == 1, 'nothing without entries'
    rc(f'holiday.a.name=Big Day\nholiday.a.date={day(0)}', f'holiday.b.name=Week Off\nholiday.b.start={day(-2)}\nholiday.b.end={day(3)}',
       f'holiday.c.name=Full Moon\nholiday.c.date={day(8)}\nholiday.c.at={noon:%Y%m%dT%H%M%SZ}\nholiday.c.kind=moon',
       f'holiday.d.name=Long Gone\nholiday.d.date={day(-1)}', f'holiday.e.name=Far Off\nholiday.e.date={day(31)}',
       'holiday.f.name=Broken\nholiday.f.date=soon', f'holiday.g.date={day(1)}', f'holiday.h.name=Next Day\nholiday.h.date={day(1)}')
    out = dash('--panels=events', '+nothing', columns=200)
    assert 'Today Big Day · Today Week Off (to ' in out and 'Tomorrow Next Day' in out
    assert re.search(r'\w+ \d+ 🌕 Full Moon 12:05$', out, re.M), 'the local day of its moment'
    assert not re.search('Long Gone|Far Off|Broken', out)
    rc(*(f'holiday.x{i}.name=Extra {i}\nholiday.x{i}.date={day(20)}' for i in range(9)))
    assert 'the first 8 of 13' in dash('--panels=events')
    assert all(len(l) <= 34 for l in dash('--panels=events', columns=34).splitlines()[1:])


def test_coming_up_in_another_date_format(dash):
    with open(dash.dir / 'rc', 'a') as f:
        f.write(f'dateformat.holiday=m/d/Y\nholiday.a.name=Big Day\nholiday.a.date={datetime.now():%-m/%-d/%Y}\n')
    assert 'Today Big Day' in dash('--panels=events')


def test_a_task_that_isnt_utf8_doesnt_stop_it(some):
    """Task 2.7-dev could store an emoji as six bytes that aren't UTF-8, and exports them as they are."""
    some.task('party BAD now', due=at(-20))
    f = some.dir / 'pending.data'
    f.write_bytes(f.read_bytes().replace(b'BAD', b'\xed\xa0\xbc\xed\xbe\x89'))
    assert '5 open' in some('--panels=tiles') and 'party' in some('--panels=due')
