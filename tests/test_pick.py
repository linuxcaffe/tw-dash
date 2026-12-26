"""tw-pick with a stand-in fzf, which keeps what it was given and answers KEY and PICK, and a stand-in task."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PICK = str(Path(__file__).resolve().parent.parent / 'tw-pick')
FZF = '''#!/bin/sh
printf '%s\\n' "$@" > "$OUT/args"; cat > "$OUT/list"
[ -n "$ESC" ] && exit 130
case "$*" in *--expect*) echo "$KEY";; esac
for u in $PICK; do printf '%s\\tshown\\n' "$u"; done
'''


def line(uuid, **kw):
    return json.dumps({'uuid': uuid, 'description': f'do {uuid}', 'status': 'pending', 'modified': '20260101T000000Z', **kw}) + '\n'


@pytest.fixture
def pick(tmp_path):
    (tmp_path / 'pending.data').write_text(line('later') + line('due', due='20260105T000000Z') +
                                           line('on', start='20260101T000000Z', project='p'))
    (tmp_path / 'completed.data').write_text(line('old', status='completed'))
    (tmp_path / 'bin').mkdir()
    for name, text in (('fzf', FZF), ('task', '#!/bin/sh\necho "$@" >> "$OUT/ran"\n')):
        (tmp_path / 'bin' / name).write_text(text)
        (tmp_path / 'bin' / name).chmod(0o755)

    def run(*args, **env):
        r = subprocess.run([sys.executable, PICK, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           env={**os.environ, 'PATH': f"{tmp_path / 'bin'}:{os.environ['PATH']}", 'OUT': str(tmp_path),
                                'TASKDATA': str(tmp_path), 'KEY': '', 'PICK': '', **env})
        ran = tmp_path / 'ran'
        r.ran = ran.read_text().splitlines() if ran.exists() else []
        r.listed = [l.split('\t')[0] for l in (tmp_path / 'list').read_text().splitlines()] if (tmp_path / 'list').exists() else []
        return r
    run.path = tmp_path
    return run


def test_open_tasks_with_the_soonest_due_first(pick):
    assert pick(PICK='due').listed[0] == 'due'
    assert set(pick(PICK='due').listed) == {'due', 'later', 'on'}
    assert pick('--all', PICK='due').listed[-1] == 'old'


@pytest.mark.parametrize('key, ran', [('', 'due info'), ('ctrl-e', 'due edit'), ('ctrl-x', 'due done')])
def test_a_key_runs_task(pick, key, ran):
    assert pick(KEY=key, PICK='due').ran == [ran]


def test_start_stops_what_is_running(pick):
    assert pick(KEY='ctrl-s', PICK='due on later').ran == ['on stop', 'due later start']


def test_print_only_prints(pick):
    r = pick('-p', PICK='due on')
    assert r.stdout == 'due on\n' and r.ran == []


def test_leaving_does_nothing(pick):
    r = pick(ESC='1')
    assert r.returncode == 130 and r.ran == [] and r.stderr == ''


def test_nothing_in_a_task_reaches_the_terminal_as_a_command(pick):
    (pick.path / 'pending.data').write_text(line('x', description='a\x1b]0;b\x07\tc\nd', tags=['\x1b[2J']))
    for args in (('--list', 'open'), ('--preview', 'x')):
        out = pick(*args).stdout
        assert '\x1b]' not in out and '\x1b[2J' not in out and '\x07' not in out and 'a' in out
    assert len(pick('--list', 'open').stdout.splitlines()) == 1
