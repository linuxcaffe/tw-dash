"""tw-dash on a throwaway data folder and a free port. Never touches ~/.task."""
import http.client
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import threading
from pathlib import Path

import pytest

SCRIPT = str(Path(__file__).resolve().parent.parent / 'tw-dash')
loader = importlib.machinery.SourceFileLoader('tw_dash', SCRIPT)
dash = importlib.util.module_from_spec(importlib.util.spec_from_loader('tw_dash', loader))
loader.exec_module(dash)


def line(uuid, modified='20261226T100000Z', **kw):
    return json.dumps({'uuid': uuid, 'description': uuid, 'status': 'pending', 'modified': modified, **kw}) + '\n'


@pytest.fixture
def data(tmp_path):
    (tmp_path / 'pending.data').write_text(line('a') + line('b', annotations=[{'description': 'private'}]))
    (tmp_path / 'completed.data').write_text(line('c', status='completed'))
    return tmp_path


@pytest.fixture
def get(data):
    server = dash.make_server(data, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(path, host='localhost'):
        c = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
        c.request('GET', path, headers={'Host': host})
        return c.getresponse()
    yield ask
    server.shutdown()
    server.server_close()


def test_reads_both_files_and_only_the_fields_shown(data):
    tasks, unread = dash.read_tasks(data)
    tasks = dash.shown(tasks, unread)['tasks']
    assert {t['uuid'] for t in tasks} == {'a', 'b', 'c'} and unread == 0
    assert 'private' not in json.dumps(tasks)


def test_lines_that_cannot_be_read_are_counted(data):
    with open(data / 'pending.data', 'a') as f:
        f.write('[uuid:"d" status:"pen\n{"uuid":"e","descr\n[]\nnonsense\n')
    tasks, unread = dash.read_tasks(data)
    assert len(tasks) == 3 and unread == 4


def test_an_ff4_line_reads_as_export_shows_it(data):
    (data / 'pending.data').write_text(
        r'[annotation_1700000009:"n: \"m\"" depends:"u2" dep_u2:"x" description:"a \"q\" \\ &open;x&close; http:\/\/é"'
        ' due:"1700000003" modified:"20231114T221321Z" project:"a.b" status:"pending" tags:"x,y" tags_x:"x" uuid:"d"]\n')
    [t] = [t for t in dash.read_tasks(data)[0] if t['uuid'] == 'd']
    assert t == {'annotations': [{'entry': '20231114T221329Z', 'description': 'n: "m"'}], 'depends': ['u2'],
                 'description': 'a "q" \\ [x] http://é', 'due': '20231114T221323Z', 'modified': '20231114T221321Z',
                 'project': 'a.b', 'status': 'pending', 'tags': ['x', 'y'], 'uuid': 'd'}


def test_a_task_in_both_files_counts_once(data):
    with open(data / 'completed.data', 'a') as f:
        f.write(line('a', '20261226T110000Z', status='completed') + line('b', '20261226T090000Z', status='deleted'))
    status = {t['uuid']: t['status'] for t in dash.read_tasks(data)[0]}
    assert status == {'a': 'completed', 'b': 'pending', 'c': 'completed'}


def test_a_missing_file_is_empty(tmp_path):
    assert dash.read_tasks(tmp_path) == ([], 0)


def test_serves_page_and_data_to_localhost_only(get):
    assert b'<title>Tasks</title>' in get('/').read()
    assert len(json.loads(get('/data').read())['tasks']) == 3
    assert get('/data', host='127.0.0.1:5050').status == 200
    assert get('/data', host='evil.example').status == 403
    assert get('/../tw-dash').status == 404


def test_a_change_is_pushed(get, data):
    r = get('/events')
    first = r.readline()
    r.readline()
    with open(data / 'pending.data', 'a') as f:
        f.write(line('new'))
    second = r.readline()
    assert first.startswith(b'data: ') and second.startswith(b'data: ') and first != second


def commit(d, when):
    env = {**os.environ, 'GIT_COMMITTER_DATE': when, 'GIT_AUTHOR_DATE': when, 'GIT_CONFIG_GLOBAL': '/dev/null'}
    for a in (['init', '-q'], ['add', '-A'], ['-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'x']):
        subprocess.run(['git', '-C', str(d), *a], env=env, check=True)


def test_each_recorded_day_as_it_was_at_its_last_commit(get, data):
    (data / 'pending.data').write_text(line('a', project='p.q') + line('b'))
    commit(data, '2026-01-10T12:00:00Z')
    (data / 'pending.data').write_text(line('a', project='p.q') + line('b') + line('later', wait='20260201T000000Z'))
    commit(data, '2026-01-10T12:30:00Z')
    (data / 'pending.data').write_text(line('a', project='p.q'))
    commit(data, '2026-01-12T12:00:00Z')
    days = json.loads(get('/history').read())
    assert [d['open'] for d in days] == [{'p': 1, 'no project': 1}, {'p': 1}], 'one hidden until later is not open'
    then = json.loads(get('/data/' + days[0]['commit']).read())
    assert {t['uuid'] for t in then['tasks']} == {'a', 'b', 'c', 'later'}
    assert get('/data/' + '0' * 40).status == 404, 'only commits that /history lists'


def test_no_git_no_history(get):
    assert json.loads(get('/history').read()) == []


def test_both_formats_in_one_file(data):
    with open(data / 'pending.data', 'a') as f:
        f.write('[description:"old" modified:"1700000000" status:"pending" uuid:"d"]\n')
    tasks, unread = dash.read_tasks(data)
    assert {t['uuid'] for t in tasks} == {'a', 'b', 'c', 'd'} and unread == 0
