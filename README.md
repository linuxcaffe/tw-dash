# tw-dash

A live, read-only dashboard of your Taskwarrior tasks: what's open, overdue and coming up, what you've completed,
and the latest changes. The page updates about a second after a task changes.

    ./tw-dash --open        # http://localhost:5050/

It needs Python 3 and nothing else, and Taskwarrior 2.7 with `data.format=json`: it reads `pending.data` and
`completed.data` directly. Lines still in the older ff4 format are left out, and the page says how many.

- It only reads. Tasks change through `task`, so hooks and `undo` go on working.
- It answers on this machine only (127.0.0.1), and sends the page only the fields it shows, never annotations.
- `--port N` for another port, `--data DIR` for another data folder (default: `TASKDATA`, or what `task` says).

"Open" leaves out tasks that are hidden until their `wait` date. Overdue and due counts include them.

Tests: `python3 -m pytest tests/`
