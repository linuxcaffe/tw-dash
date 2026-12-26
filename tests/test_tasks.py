"""tw_tasks.py, which tw-pick reads tasks with, on a throwaway data folder. Never touches ~/.task."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import tw_tasks  # noqa: E402


def line(uuid, modified='20261226T100000Z', **kw):
    return json.dumps({'uuid': uuid, 'description': uuid, 'status': 'pending', 'modified': modified, **kw}) + '\n'


@pytest.fixture
def data(tmp_path):
    (tmp_path / 'pending.data').write_text(line('a') + line('b', annotations=[{'description': 'private'}]))
    (tmp_path / 'completed.data').write_text(line('c', status='completed'))
    return tmp_path


def test_reads_both_files(data):
    tasks, unread = tw_tasks.read_tasks(data)
    assert {t['uuid'] for t in tasks} == {'a', 'b', 'c'} and unread == 0


def test_lines_that_cannot_be_read_are_counted(data):
    with open(data / 'pending.data', 'a') as f:
        f.write('[uuid:"d" status:"pen\n{"uuid":"e","descr\n[]\nnonsense\n')
    tasks, unread = tw_tasks.read_tasks(data)
    assert len(tasks) == 3 and unread == 4


def test_an_ff4_line_reads_as_export_shows_it(data):
    (data / 'pending.data').write_text(
        r'[annotation_1700000009:"n: \"m\"" depends:"u2" dep_u2:"x" description:"a \"q\" \\ &open;x&close; http:\/\/é"'
        ' due:"1700000003" modified:"20231114T221321Z" project:"a.b" status:"pending" tags:"x,y" tags_x:"x" uuid:"d"]\n')
    [t] = [t for t in tw_tasks.read_tasks(data)[0] if t['uuid'] == 'd']
    assert t == {'annotations': [{'entry': '20231114T221329Z', 'description': 'n: "m"'}], 'depends': ['u2'],
                 'description': 'a "q" \\ [x] http://é', 'due': '20231114T221323Z', 'modified': '20231114T221321Z',
                 'project': 'a.b', 'status': 'pending', 'tags': ['x', 'y'], 'uuid': 'd'}


def test_a_task_in_both_files_counts_once(data):
    with open(data / 'completed.data', 'a') as f:
        f.write(line('a', '20261226T110000Z', status='completed') + line('b', '20261226T090000Z', status='deleted'))
    status = {t['uuid']: t['status'] for t in tw_tasks.read_tasks(data)[0]}
    assert status == {'a': 'completed', 'b': 'pending', 'c': 'completed'}


def test_a_missing_file_is_empty(tmp_path):
    assert tw_tasks.read_tasks(tmp_path) == ([], 0)


def test_both_formats_in_one_file(data):
    with open(data / 'pending.data', 'a') as f:
        f.write('[description:"old" modified:"1700000000" status:"pending" uuid:"d"]\n')
    tasks, unread = tw_tasks.read_tasks(data)
    assert {t['uuid'] for t in tasks} == {'a', 'b', 'c', 'd'} and unread == 0
