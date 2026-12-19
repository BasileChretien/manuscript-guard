# `manuscript-guard serve`: what the engine can do, for a front end

`manuscript-guard serve` tells a program that shows manuscript-guard to a person, such as the
desktop app, what this copy of the engine can do: every command with its arguments, every
gate, every feature and every finding code. A front end draws a screen for any command from
that description, so a command added to the engine can be used in the front end the day the
front end bundles that engine. And it holds the front end's own list of what it shows to the
engine's, so that a front end that has not caught up with an engine release fails its test.
The design is in DESIGN.md,
["The desktop app follows the engine, which says what it can do"](design/the-desktop-app-follows-the-engine-which-says-what-it-can-do.md).

`serve` describes the commands and runs none of them yet. Running a command through it comes
next.

## Starting it

```bash
pip install "manuscript-guard[editor]"     # pygls, which lsp needs too
python -m manuscript_guard serve
```

It needs the editor extra, as `lsp` does ([editor.md](editor.md)), and where the extra is missing it exits 2 and prints
the command that adds it to this copy. It reads no project, and starts in any folder.

It speaks JSON-RPC 2.0 over its standard input and output, in the frames of the Language
Server Protocol's base protocol: a `Content-Length` header, an empty line, then the message in
UTF-8. Nothing else is written to standard output; its log goes to standard error. There is no
network port. A client library for language servers, such as vscode-jsonrpc, speaks to it as
it is.

## The requests

| Request | `params` | Answer |
|---|---|---|
| `capabilities` | none | the capabilities document, below |
| `parity` | `{"map": <the front end's map>}` | `{"missing": [...], "unknown": [...]}`, below |
| `shutdown` | none | `null`; the next `exit` ends the process with 0 |
| `exit` (a notification) | none | the process ends: with 0 after `shutdown`, with 1 without |

A request may leave `params` out. A request the server does not answer gets the error
-32601, and a map of another shape the error -32602, whose message says where it differs.
The end of standard input ends the process with 0.

## The capabilities document

Its schema is
[`capabilities.schema.json`](../src/manuscript_guard/contracts/schemas/capabilities.schema.json).
Each part is
read from where the engine keeps it, and nothing in it is written by hand.

- `version`: the number of the document's shape, which the schema's `$id` ends with. It is
  raised only when the shape changes so that a front end that read the old one would misread
  the new: a field removed or renamed, or its meaning changed. A field added does not raise
  it, and nor does a command, gate, feature or code added or removed. A front end given a
  number it does not know should say which engine it needs and draw nothing from the rest.
- `engine`: the engine's version.
- `groups`: the six groups `--help` lists the commands in, in order.
- `commands`: every command `--help` lists, in the order of its groups. Each has its `group`,
  whether it is one of the commands of every day (`daily`), its line of help, its
  description, its `arguments`, its `output` (whether it takes `--json`, and the schemas of
  what it prints where they are written) and the `features` that name it.
- `gates`: each gate, with what it checks (`says`).
- `work_stages` and `features`: the stages and the entries of
  [`docs/features.yaml`](features.yaml), as written ([features.md](features.md)).
- `paper_stages`: the stages a paper moves through, from `design` to `submission`, with what
  each means. These are the stages `paper.yaml` declares, not those of `docs/features.yaml`.
- `codes`: every finding code the engine reports. Each has the `gates` it is made under where
  the source says, as its findings name them: a gate of `gates`, or a step that is not one,
  such as `BUILD` for the build's findings or `audit` for an audit's; the stage from which it fails (`binds_at`), the `route` that `next` gives it
  (the skill that answers it, the command's words after the program's name, and whose action it
  is: the agent's or the author's), and whether it asks nothing of anyone (`asks_nothing`).
- `code_prefixes`: the starts of the codes made as the engine runs, such as `design-`, with
  their route.
- `output_schemas`: the schemas the commands' `output` names, by file name.

### Arguments

A command's `arguments` are a JSON Schema object with one property for each argument, keyed by
the name the parser keeps it under (its `dest`). JSON Schema's own words say what each takes:
`type`, `enum`, `items`, `minItems`, `default`, `required` and `description`. These say the rest:

- `x-argv`: how the argument is written. `{"option": "--stage"}` is an option, always in full,
  since the engine takes no abbreviation; `{"position": 0}` is the first positional. An option
  written once for each of its values has `"each": true`, and a flag has `"sets"`, the value it
  gives when it is written.
- `x-kind`: what a string is: `path`, `seconds` or `text`. The front end checks nothing of it;
  the command does.
- `x-const`: for an option that can be given without its value, the value it then means.
- `x-default`: a default said in words where it is no value JSON holds. Most commands take the
  folder they run in as their project, and the document says so rather than giving the path
  of the folder `serve` was started in.
- `x-exclusive`, on the object: the arguments that cannot be given together.

To run a command, a front end writes the command line from the values a person filled in, as
`manuscript_guard.serve.arguments.command_line` does: the options first, each that takes one
value as `--option=value`, then `--`, then the positionals.

## An app's map, and `parity`

A front end keeps a map of what it shows. Its schema is
[`app-map.schema.json`](../src/manuscript_guard/contracts/schemas/app-map.schema.json):

```json
{
  "engine": "0.2.562",
  "commands": [{"name": "check", "shows": "screen"}, {"name": "trace", "shows": "generic"}],
  "gates": [{"name": "G1", "shows": "generic"}],
  "features": [{"name": "editor", "shows": "generic"}],
  "codes": [{"name": "unclassified-number", "shows": "generic"}],
  "code_prefixes": [{"name": "design-", "shows": "generic"}]
}
```

Each name says how the front end shows it: by a screen of its own (`screen`) or by the one it
draws from the engine's description (`generic`). The kinds are kept apart because a name can be
in two of them: twenty features have the name of a command. `engine` says which release the
map was written for, and is not compared.

`parity` answers with two lists, each item a `kind` and a `name`:

- `missing`: what the engine has and the map does not list. An engine release that adds a
  command fails the front end's test until someone decides how it is shown.
- `unknown`: what the map lists and the engine has not. An engine release that removes or
  renames something the front end names fails too, which is how a screen that calls a command
  that is gone is found before the front end ships.

A front end's test starts the engine it bundles, sends `parity` with its map, and fails on any
item in either list.

## Limits

- `serve` describes the commands, and runs none of them yet.
- A code's gates are listed only where the source names them where the finding is made: 691 of
  765 codes have one.
- A code `audit` or `compare` gives directly to an item of its own report, and not to a finding
  or to a helper handed the code, is not listed.
- No code has a text of help of its own. A finding carries its message and its hint, and the
  route names the skill that answers the code.
- A path, a date or a duration is a string to a front end, which checks nothing of it before the
  command does.
