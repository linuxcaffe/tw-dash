# tw-dash

Your [Taskwarrior](https://taskwarrior.org) tasks at a glance, in the terminal: what needs you most, what's overdue
and coming up, what changed and what got done.

    tw -I dash                      # with awesome-taskwarrior
    tw dash

```
Saturday Dec 26th, 2026  context home
▲ task 12 "clean the gutters" is 4d overdue!
29 open (+2 waiting) · 1 overdue · 2 due in 7 days · 1 done today · 38 done in 13 weeks

Overdue and due in the next 7 days
▲ 12  Dec 22    clean the gutters                                   home.maint
  31  Tomorrow  return the library books                            home
  27  Friday    pay the rent                                        home
```

Then your own panels, the latest changes, completions by week, open tasks by project, and how old they are.

| | |
|---|---|
| `tw dash` | the tasks in the active context, as in `task`'s own reports |
| `tw dash project:home +roof` | any filter, on top of the context |
| `tw dash --all` | every task, whatever the context |
| `tw dash --panels=nag,due` | only these panels, in this order |

- **It only reads**, through `task`, and runs no hooks. A filter can't run a command or change a setting.
- **The nag follows the context and filter.** It goes by the rules, order and wording in
  [smart-nag](https://github.com/linuxcaffe/tw-smart-nag-hook)'s `smart-nag.rc` (`tw -I smart-nag`), but picks from the
  tasks shown here. smart-nag itself, and its `nag` command, look at every task on purpose. No smart-nag, no nag.
- Python 3.9 or later and Taskwarrior 2.6 or 2.7, nothing else. It fits the terminal's width, a phone's too, and
  uses color only on a terminal, unless `NO_COLOR` is set.

## Your own panels

`~/.task/config/dashboard.rc` chooses the panels and adds yours: each is a title and a Taskwarrior filter. The Dashboard
in [tw-web](https://github.com/linuxcaffe/tw-web) reads the same file.

```ini
dashboard.panels = nag, tiles, due, bills, recent
dashboard.panel.bills.title  = Bills
dashboard.panel.bills.filter = project:exp or +bill
dashboard.panel.bills.limit  = 5
```

The installed file explains each setting. A mistake in it is named at the bottom, and the rest still shows.

## tw-pick

In this repo, not installed by `tw -I dash`. Find a task as you type, and act on it. It needs [fzf](https://github.com/junegunn/fzf).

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

## The web page

For the Dashboard in a browser, use [tw-web](https://github.com/linuxcaffe/tw-web)'s. This is where it began, still here
for now, and `tw -I dash` doesn't install it. A live, read-only dashboard of your Taskwarrior tasks: what's open, overdue and coming up, what you've completed,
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

### The time machine

If git records your task files, as [gittw](https://github.com/linuxcaffe/gittw) does at every sync, the page has a
chart of your open tasks over time. Drag its slider, click a day, or press Play, and the whole page shows your tasks
as they were then, and what has become of them since. A day shows its last recorded state; a day with nothing
recorded shows the one before it, and says so.

## Tests

`python3 -m pytest tests/`

MIT licence.
