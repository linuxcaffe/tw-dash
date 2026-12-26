# tw-dash

A live, read-only dashboard of your Taskwarrior tasks: what's open, overdue and coming up, what you've completed,
and the latest changes. The page updates about a second after a task changes.

    ./tw-dash --open        # http://localhost:5050/

It needs Python 3 and nothing else. It reads `pending.data` and `completed.data` directly, as JSON lines
(Taskwarrior 2.7 with `data.format=json`) or in the older ff4 format.

- It only reads. Tasks change through `task`, so hooks and `undo` go on working.
- It answers on this machine only (127.0.0.1), and sends the page only the fields it shows, never annotations.
- `--port N` for another port, `--data DIR` for another data folder (default: `TASKDATA`, or what `task` says).

"Open" leaves out tasks that are hidden until their `wait` date. Overdue and due counts include them.

To start it at login: link `tw-dash` into `~/.local/bin`, then `systemctl --user enable --now ~/dev/tw-dash/tw-dash.service`
(the full path to that file, wherever your copy is).

## The time machine

If git records your task files, as [gittw](https://github.com/linuxcaffe/gittw) does at every sync, the page has a
chart of your open tasks over time. Drag its slider, click a day, or press Play, and the whole page shows your tasks
as they were then, and what has become of them since. A day shows its last recorded state; a day with nothing
recorded shows the one before it, and says so.

## tw-pick

Find a task as you type, and act on it. It needs [fzf](https://github.com/junegunn/fzf).

    tw-pick                    # open tasks, soonest due first
    tw-pick garden             # start with a search
    tw-pick -a                 # every task, finished ones too
    task $(tw-pick -p) modify due:friday

| Key | |
|---|---|
| Enter | show it (`task info`) |
| Ctrl-E | edit |
| Ctrl-S | start, or stop if it's started |
| Ctrl-X | done |
| Tab | mark more than one |
| Ctrl-A, Ctrl-O | all tasks, open only |

Put `'` before a word for an exact match: `'garden`. `task` makes every change, in your terminal, so hooks,
confirmation and `undo` work as always.

Tests: `python3 -m pytest tests/`
