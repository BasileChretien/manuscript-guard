# manuscript-guard's tools in Claude Desktop and other agents

`manuscript-guard mcp` gives an agent that speaks the Model Context Protocol (MCP), such as
Claude Desktop, tools to read one paper, build its document, gather its sources and record what
they say. Each tool runs one of manuscript-guard's own commands in the paper's folder, so the
agent sees what you would see at a terminal.

In Claude Code, the plugin does more: it brings the skills and the hooks
([agent-tools.md](agent-tools.md)). An MCP server has neither.

## Setting it up

It needs Python 3.11 or later. The server is started by the agent's application, not by you.
For Claude Desktop, open Settings, Developer, Edit Config, and add the server with your paper's
folder, written in full:

```json
{
  "mcpServers": {
    "manuscript-guard": {
      "command": "uvx",
      "args": ["--from", "manuscript-guard[mcp]", "manuscript-guard", "mcp", "/path/to/your/paper"]
    }
  }
}
```

On Windows, write the folder with forward slashes, `C:/Users/you/paper`. Then quit Claude Desktop
and start it again. [`uvx`](https://docs.astral.sh/uv/) comes with uv and fetches
manuscript-guard the first time. If you installed manuscript-guard with pip, add the extra with
`pip install "manuscript-guard[mcp]"` and give `manuscript-guard` as the command, with
`["mcp", "/path/to/your/paper"]`. For a second paper, add a second server under another name.

## The tools

| Tool | What it does | The command it runs |
|---|---|---|
| `check` | runs every gate and gives the findings | `check --json` |
| `next_step` | says what to do now | `next --json` |
| `suggest_bindings` | lists the typed numbers bound to no source, with the binding to write where a published value equals one, and changes nothing | `bind` |
| `trace_numbers` | says where each printed number comes from, and never what stands in a row of the data | `trace --json --places-only` |
| `explain_file` | says how each number of a file of the text is read, and takes no other file | `explain` |
| `impact` | says what a changed file touches | `impact --json` |
| `list_passages` | lists the passages recorded for the cited works | `passages --json` |
| `read_text` | gives the sections of the text, then the one it is asked for, as saved | `read text --json` |
| `list_results` | lists the results the text can bind | `read results --json` |
| `list_references` | lists the works the text can cite | `read references --json` |
| `read_code` | gives the scripts of the analysis and of the figures by name, then the one it is asked for, without the keys and passwords it recognises | `read code --json` |
| `audit_paper` | checks a paper written without manuscript-guard | `audit --json` |
| `compare_versions` | compares two versions of a paper | `compare --json` |
| `build_document` | builds the Word document, or the PDF of a LaTeX manuscript, where every gate passes | `build` |
| `gather_sources` | copies the cited works from your Zotero into `literature/sources/` | `sync-sources --no-fetch` |
| `record_value` | records a number of a cited work with the quotation that states it, in `literature/ledger.yaml` | `record value` |
| `record_passage` | records the passage that supports a citing sentence, in `literature/passages.yaml` | `record passage` |

The last four write files. `check` and `next_step` keep a cache in the build folder, and the
others change nothing. `record_value` and `record_passage` write nothing where the quotation or
the passage is not in the stored copy of the work. They cannot say that a passage supports its
sentence: you judge that, in the co-author checker. `gather_sources` looks on the web for the
works Zotero has none of only where the agent sets `from_the_web`, and it is told to ask you
first: their DOIs and other identifiers then go to OpenAlex, Europe PMC, arXiv, Crossref and the
publishers, the copies they point to are downloaded, and the web address of an entry is asked,
or the Wayback Machine for it. The first build that asks Zotero for the citations downloads the
filter it does so with.

## What it will not do

- **It takes files of the folder you named alone.** A file an agent names anywhere else is
  refused, one it names through a link in the folder too, and so is a folder inside a paper's.
  To have a Word file audited, put it in the folder. What you have set up there is read as it is
  at a terminal: a link that stands among your results, and a path your `paper.yaml` gives
  outside the folder. Look for both in a project someone else sent you.
- **It writes in that folder alone.** Where your `paper.yaml` puts the build folder elsewhere, or
  it or something in it is a link out of your paper's folder, `build_document`, `check` and
  `next_step` are refused, each for the part it writes in. `gather_sources` is refused where
  `literature/sources/` or its record stands elsewhere, and not for a PDF there that is a link:
  it is kept as yours, and the file it leads to is never written. `record_value` is refused where
  `literature/ledger.yaml` stands elsewhere, and `record_passage` where `literature/passages.yaml`
  does. The tools that change nothing still run. Outside your paper's folder there are only
  temporary files, and the record manuscript-guard keeps of an error of its own
  ([failures.md](failures.md)).
- **The code it gives is never a data file.** `read_code` takes a name from a list of scripts,
  those of the analysis folder and the figures folder your `paper.yaml` names. A data file, a
  database query, an output, a log or a file elsewhere is not on it, even through a link. Of a notebook the agent gets the code and the notes,
  and nothing it printed. Where `paper.yaml` says that your data custodian restricts sending, it gets no code.
  `read_text` gives the files of the manuscript's folder, and not one that a link there leads to
  elsewhere: it names that one as left out.
  `explain_file` takes a file of the text too, or of the copy a round of review keeps of what was
  sent, and refuses any other. It used to take any file of the folder, and showed the rows of a
  table of patients. `manuscript-guard explain` still takes any file at your terminal.
  Two other tools quote the file they are handed, and an agent may hand them any file of the
  folder: `compare_versions` and `audit_paper`. Keep a table of patients out of the paper's folder,
  or say no when your application asks.
- **It gives nothing of a paper a journal sent you**, once that paper is in
  [a folder of its own](refereeing.md#a-folder-of-its-own-that-no-model-is-given). Started for such a
  folder, the server runs and each tool answers with the refusal. For a paper in no such folder it
  cannot know: `audit_paper` and `compare_versions` tell the agent that they are not for one.
- **What only you can do has no tool.** None approves or signs, records your answer or your
  judgement, changes a setting, installs a program, runs an analysis script, or sends the paper
  or a question about it to anyone. The agent is told to give you the command to run yourself.
- **A failing gate stops the build.** There is no tool that builds without the checks.
- **It takes no argument a tool has not.** A misspelled one is refused by name, and nothing runs.

Your application may ask you before each tool runs. The four that write are marked as writing.

What a tool returns goes to the model your application uses, as everything in the conversation
does: the findings quote your manuscript, a cited work, a line of a figure's script and a reviewer's
comment, and `read_code` gives your code. Each key and password
manuscript-guard recognises is taken out of the text and the code first. In the code that is also
what follows the name of a password, to the end of the line where it is not in quotes of its own
(`"server=srv1;uid=ada;pwd=..."`, `%let dbpw = ...;`), the default beside a call that asks for one
(`os.getenv("PW") or "..."`), what fills `pwd=%s`, the password in an address, and what follows
`Bearer` in a request. It cannot recognise a password with no name beside it
(`dbConnect(drv, "srv1", "ada", "...")`, `mysql -p...`), a server's name, a patient's initials or data typed into a
script, and they go with it. Data held in a [vault](vault.md) is outside the folder and is not
read.

## Limits

- One command runs at a time. Tools called together run one after the other. While the desktop app
  runs a command in the same paper, the tool whose turn it is waits for it, for 30 minutes at most,
  and what you start in the app goes before any tool that waits. A command you type at a terminal is
  not seen, and can run beside a tool. A tool stops after 30 minutes.
- Text in a source or in a paper may be written to mislead an agent. Screen a file that came
  from someone else with `manuscript-guard screen` before an agent reads it.
- The agent does not see the plugin's hooks. Another tool it has, one that edits files, can
  write what the hooks would have refused, an approval in your name too. `check` finds some of
  that afterwards, and not all of it.
