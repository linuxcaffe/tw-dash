"""tw-dash on a throwaway data folder and a free port. Never touches ~/.task."""
import http.client
import importlib.machinery
import importlib.util
import json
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
    assert {t['uuid'] for t in tasks} == {'a', 'b', 'c'} and unread == 0
    assert 'private' not in json.dumps(tasks)


def test_lines_that_are_not_json_are_counted(data):
    with open(data / 'pending.data', 'a') as f:
        f.write('[uuid:"d" status:"pending"]\n{"uuid":"e","descr\n[]\n')
    tasks, unread = dash.read_tasks(data)
    assert len(tasks) == 3 and unread == 3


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
