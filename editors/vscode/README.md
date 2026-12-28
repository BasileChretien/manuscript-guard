# manuscript-guard for VS Code and Positron

[manuscript-guard](https://github.com/BasileChretien/manuscript-guard) checks a scientific paper
so that every number in it can be traced to the analysis that produced it. This extension shows
its findings in the editor, each at its place and in the Problems panel: the whole check after
each save, and, as you type in a Markdown or a LaTeX file, the reading of its numbers. A number
typed that no result holds is underlined before you save.

## Install

The extension runs the `manuscript-guard lsp` command, which needs manuscript-guard with its
`editor` extra:

```bash
pip install "manuscript-guard[editor]"      # or, with uv:
uv tool install "manuscript-guard[editor]"
```

Where it finds no copy, or a copy without the extra, the extension says so and offers an
Install button. The click runs the install command in a terminal you can see, and the server
starts once that command succeeds. Nothing is installed without the click.

It looks for the program in this order:

1. the setting `manuscriptGuard.command`;
2. the Python environment chosen in the Python extension, or in Positron, where manuscript-guard
   is installed there;
3. `manuscript-guard` on `PATH`;
4. where the Install button puts it: uv's tools folder, or the Python on `PATH`.

The extension works in a trusted workspace only: the check runs git and other programs in the
project's folder, and the Python environment it runs may be one the workspace holds, such as its
`.venv`.

## Settings and commands

| Setting | Default | What it does |
| --- | --- | --- |
| `manuscriptGuard.command` | `[]` | The program that runs manuscript-guard, and its arguments before `lsp`, for instance `["/path/to/python", "-m", "manuscript_guard"]`. Set it in your user settings: a workspace's settings cannot. |
| `manuscriptGuard.checkWhileTyping` | `true` | Read a file's numbers as you type. Off, the findings wait for the save. |
| `manuscriptGuard.trace.server` | `off` | Write the messages between the editor and the server to the output panel. |

**manuscript-guard: Check now** runs the check of the project of the file in front.
**manuscript-guard: Restart server** looks for the program again and starts it.

## More

[Findings in the editor](https://github.com/BasileChretien/manuscript-guard/blob/main/docs/editor.md)
says what the server shows and when, and its limits. The extension is MIT-licensed, as
manuscript-guard is.
