# Access broker

Planka card: "Access-broker MCP in the Claude launcher with per-request approval".

## Brief

The launcher gets a built-in access broker. It is the one door through which the agent in
the jail asks for anything outside it: local services such as Home Assistant, Grafana, Planka
and the printers, host directories and ports, extra internet hosts, and commands run on the
host. The broker holds the credentials and does the access itself, so the agent never sees a
token.

The agent works out what it needs. It asks in simple terms what it wants to reach and which
class of access that is. How broad a class should be is set per resource. For example,
Planka might get full access with no approvals, while in Grafana deletes need approval,
editing existing dashboards is fine, and creating a new dashboard needs approval. The agent
can see what has already been granted for a resource and chooses how broad to ask based on
that. When nothing has been granted yet for a resource, it first asks the user how broad its
requests there should be.

The user answers in the launcher's terminal, in a menu that shows the request and its class.
The user can grant it for the session, for the directory or globally, or set it to "always
ask". They can also deny it, or send it back asking for a narrower or broader class. In that
case, the agent asks again with the class adjusted, or asks the user what they meant. Until
the user answers, the agent waits.

Grants for a directory and global grants are remembered. Per-directory settings also cover
things like extra shared directories and which MCPs are available. How the user views and
changes what is remembered is not part of this brief.

The broker is a second gate: the written rules on when the agent may use a service still
apply. It is for the home and work setups.

Rationale: every service now has its own helper script, and the token sits in the jail.
Sharing a directory or port, or opening a host, takes a separate command run host-side. The
broker puts all access behind one place where the user approves it, and keeps secrets out of
the jail.

## Spec: core, with Planka

The first part of the broker: the requests, the rules, the approval menu and the settings,
with Planka as the first resource, added by the agent's request in the pilot run. The existing
helper (`planka-curl`) stays as it is.

### Clients

1. The agent: Claude Code in the jail, and its subagents. It uses the broker's tools.
2. The user: answers in the approval menu, and edits the settings files.

### Terms

- Resource: a service the broker gives access to, known by a name (`planka`). A call to it is
  an HTTP request: a method (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) and a path. A resource
  has its settings (what the service is, its address, how its secret is sent), its secret,
  and its rules.
- Pattern: a class of calls to one resource: a set of methods and a path pattern. The methods
  are one or more of the methods, or `*` for all of them; their order does not matter. In the
  path, a segment `*` stands for exactly one segment, and `**` as the last segment for any
  rest of the path, also none (`/api/**` covers everything under `/api/`). A wildcard as a
  part of a segment (`card*`) is not a pattern. The query string of a call takes no part in
  matching. Written out (in the dialog box, in messages): `<methods, by commas> <path>`, e.g.
  `GET,POST /api/cards/*`.
- Rule: a pattern of a resource, what it says about the calls it covers: allow (made without
  asking), ask (the user is asked about each call) or deny (not made), and a description of
  what it is there for. A rule is known by its pattern (its set of methods and its path).
- Rule set: all the rules of a resource that apply together.
- Project (workdir): the directory the launcher runs Claude Code in.
- Scope of a resource: the file that defines it, the project's (`project`) or the global one
  (`global`). The rule set in effect for a resource comes from one file only: the project's,
  when it has a rule set of its own for the resource, else the file that defines it.
- The deciding rule of a call: of the rules of the set in effect that cover it, the most
  specific. The paths are compared segment by segment from the left: at the first place where
  they differ, a written-out segment is more specific than `*`, `*` more than `**`, and a
  path that ends there more than one with `**` there. Where the paths are alike, fewer methods
  are more specific (`*` counts as all of them). Of rules still alike, the most cautious
  decides: deny, then ask, then allow. So `GET /api/cards/*` decides over `* /api/**` and
  over `GET /api/*/1`, `DELETE /api/**` over `* /api/**`, and for a `GET`, a deny rule
  `GET,PUT /api/cards/*` over an allow rule `GET,POST /api/cards/*`.

### Tools

The broker is an MCP server named `access-broker`, present in every run of Claude the
launcher starts on a terminal (see Processes and connections). It gives the agent no
instructions beyond the tools' descriptions. What the requests carry has the form it has in
the settings files (see Settings), less the secret.

Every result has an `outcome` that says what happened, and usually a `message` in words.
These outcomes can come from every tool:

- `resource_not_found`: no resource of that name.
- `bad_request`: the request itself is wrong (arguments, method, path or pattern not
  accepted, a path or pattern longer than 300 characters, a change that changes nothing).
- `broker_fail`: the broker could not do its part. A `reason` says which:
  `settings_unreadable`, `settings_not_written`, `secret_not_set` (the resource takes a
  secret that is not set), `resource_changed` (the resource changed or went while the user
  was asked), `file_not_saved` (the response file could not be made), `curl_not_run`.

The tools that ask the user (all but `list_resources`, and `access_resource` under an ask
rule) wait for the answer. Their outcomes, besides those above: `user_denied` (the user
denied it; not to be asked again as it is) and `correction_needed` (the user wants it
different: the agent works out with the user how).

`list_resources(resource?)`: the resources, or the one named: for each, its `name`,
`defined` (its scope), its settings (`type`, `description`, `url`, and where it has them,
`auth` and `secret_instructions`), `secret_set` (whether its secret is set, where it takes
one), its rule set in effect as `rules`, and `rules_from`: the file that set comes from.
Outcome `done` with `resources`.

`access_resource(resource, method, path, reason, query?, body?, to_file?)`: makes one call,
if the rules allow it.

- `path` starts with `/`. It is taken as written: its segments consist of letters, digits
  and `-._~!$&'()+,;=:@`, and none is empty, `.` or `..` (so no `%`, `?` or `#`). `query` is
  a map of names to values (a text, a number, a truth value, or a list of them); `body` is a
  JSON value (not `null`: that means no body).
- `reason` says in a sentence what the call is for; the user sees it when asked.
- The deciding rule says what happens: allow, the call is made; deny, it is not; ask, the
  user is asked about this call (allow it once, or deny it). Without one, the call is not
  made.
- Outcomes:
  - `done`: the call was made. With it come the HTTP `status`, and the response body as
    text in `body`, or, when it is longer than 20000 characters or `to_file` is set, as
    `body_file`: the path of a file in the sandbox's TMPDIR, made under a random name, kept
    while the broker runs. An HTTP error status is `done` too: the service answered.
  - `rule_not_found`: no rule covers the call. The rule set in effect comes with it.
  - `rule_denied`: a deny rule decides on the call; asking again does not help.
  - `user_denied`: the user denied the call.
  - `service_fail`: no response came. `reason`: `unreachable`, `timeout` (none within 30
    seconds) or `no_response`.

`set_resource_rules(resource, rules)`: asks the user to make `rules` the resource's whole
rule set, in place of the set in effect.

- `rules`: a list of rules, each `{methods, path, kind, description}`: `methods` a list of
  methods, e.g. `["GET", "POST"]`, or `["*"]` for all; `path` a path pattern; `kind` allow,
  ask or deny; `description` what the rule is there for, text only (no control characters,
  line breaks or runs of spaces), at most 2000 characters (empty only for a rule of the set
  in effect without one, given back as it is). No two with the same pattern; at most 100;
  not the same set as in effect.
- The user sets it for this project or globally, denies it, or says it needs a correction.
  For this project, it becomes the project's own rule set for the resource (in place of the
  global one, there only); globally, the rule set in the file that defines the resource.
  Global is not offered for a resource the project defines or has its own set for.
- Outcome `changed` with the `name` and `rules_from`: the file the set went to.

`add_resource(name, resource)`: asks the user to add a resource (an HTTP service), with no
rules.

- `name`: a small letter, then up to 39 small letters, digits, `-` and `_`; not defined in
  either file. `resource`: its settings, as in the files: `type` (`"http"`), `description`
  (what it is and what it is there for, text only, at most 2000 characters), `url`
  (`http(s)://host[:port]`, nothing more); where it takes a secret, `auth` (`header`, and
  `value` with `{secret}` once, where the secret goes, e.g. `"Bearer {secret}"`) and
  `secret_instructions` (how the user gets the secret, text only, at most 2000 characters).
  `url` and each of `auth`'s are at most 100 characters. The agent never gives the secret.
- The user adds it to this project or globally, denies it, or says it needs a correction.
  Where it takes a secret, the user then types or pastes it in (or declines: nothing is
  added). Then it is written, whole, to the settings file of its scope.
- Outcome `added` with the `name` and the `scope`. A request whose name gets defined while it
  waits ends with `broker_fail`, `resource_changed`.

`update_resource(name, resource)`: asks the user to make `resource`, settings as
`add_resource` takes them, the settings of the resource `name`. Its secret and its rules stay.
The user applies the change, denies it, or says it needs a correction. Outcome `changed` with
the `name`.

`request_resource_secret(resource)`: asks the user to type or paste in a new secret for a
resource that takes one (or to decline). Outcome `changed` with the `name` and `secret_set`.

Guarantees:

1. The secrets are added on the host. They are in no tool result, no sandbox sees the files
   they are in, and the request cannot set headers. The user types them into the dialog box;
   the agent never gives one.
2. A call goes only to the resource's own address; redirects are not followed.
3. Every call is checked against the rules by its real method and path. What the agent
   writes in `reason` cannot widen a rule, and rules, resources and secrets change only by
   the user's answer (or the user's own edit of the files).
4. While the user has not answered, the tool call does not return: the agent waits, and
   the broker sets no time limit. So that Claude Code keeps waiting too, the launcher
   turns off, for the tool calls of every MCP server in the sandbox, the move to the
   background after 2 minutes and the end after 30 minutes without progress; Claude
   Code's own limit of about 28 hours for a tool call stays.
5. Only the sandbox of its own launcher reaches a broker: the socket is outside the
   directory the sandboxes of one project share, and only that sandbox is given it.

### Processes and connections

Participants:

1. The launcher (`claude`), on the host: it starts everything below and draws the dialog
   box.
2. The broker: runs on the host inside the launcher's process, in a thread of its own. Each
   launcher (each instance) has one.
3. The sandbox, in which Claude Code runs.
4. `socat`, in the sandbox: the relay Claude Code starts to reach the broker.

Start, before Claude Code's first run:

1. The launcher starts the broker. The broker reads the settings, and creates the socket
   `/tmp/<jail name>.sock` (only the user may connect) and listens on it. When it cannot (the
   settings cannot be read, the socket cannot be made, the broker is not installed), the
   launcher says why in a line on the terminal and Claude Code runs without a broker.

Each run of Claude Code:

1. The launcher starts the sandbox with Claude Code. Its command line gives Claude Code, as
   JSON (`--mcp-config`), the MCP server `access-broker` and how to reach it: `socat STDIO
   UNIX-CONNECT:/tmp/<jail name>.sock`. It also gives firejail the socket for this sandbox
   only, and sets the two time limits off (guarantee 4).
2. Claude Code starts `socat`, which connects to the socket; through it, Claude Code calls
   the broker's tools.
3. The broker hands the launcher what the dialog box is to show, and the launcher hands the
   broker the user's answer, within the launcher's process.
4. When Claude Code ends or is restarted, its connection ends, and with it the requests it
   was waiting on; the dialog box goes. The broker keeps running for the next run, with its
   socket.

A run without a terminal (as with piped output) and a subcommand have no broker: nobody could
answer.

End: when the launcher ends, so does the broker: the connections end, and the socket and the
response files are removed. A broker that ends on its own, by an error, ends its requests and
its dialog box; Claude Code's calls to it fail from then on. The launcher starts a new one
with the next run of Claude Code, and says so in a line on the terminal.

### Approval menu

When the user has to be asked, the menu opens at once in the pane of that instance: a box at
the centre of the screen, as wide as its content needs (up to 100 columns), drawn over
Claude's screen. Claude's screen keeps its size and keeps updating under and around the box.

- The box's header asks the question ("Change the rules for planka?", "Allow a call to
  planka?"), with the number of waiting requests at its right end when there is more than
  one. Below it, what is asked, and the answers with their keys. In a pane too small for what
  has to be shown whole and for the answers, the box only says how large the pane has to be,
  and takes no answer until it is. Text that comes from the agent is shown as text only:
  control characters are removed.
- While the box is open, the cursor is hidden and keys do not reach Claude. Only the
  answers below are taken, as small letters; the arrow keys move a highlight over them (the
  first one at the start), Enter answers with the one highlighted, and Esc denies (x); other
  keys do nothing. A key counts only after half a second without a key since the box
  appeared, so that what is being typed to Claude as the box comes up is no answer; the same
  holds when the box appears again, or what it asks changes. Once a key that moves the
  highlight or types a secret has counted, the next ones count at once. The launcher's own keys (Ctrl-E, Ctrl-S, Ctrl-R) work as always;
  while the launcher's menu is up, or the pane is hidden behind another instance, the box is
  not shown and comes back after it.
- A call an ask rule decides on: the box shows the call (method and path) and the ask rule,
  whole; the reason in the agent's words and the rule set in effect, cut to what fits. a
  makes the call, this once; x denies it (`user_denied`).
- A rule set: the box says where the set in effect comes from (the global set, or this
  project's own), then what changes: each rule added, changed (with its kind before and
  after) and removed, with its pattern and kind whole and its description cut to what fits;
  rules that stay as they are are not shown. Answers:

  | Key | Answer | Outcome |
  |-----|--------|---------|
  | p | set for this project (workdir) | `changed` |
  | g | set globally | `changed` |
  | x | deny | `user_denied` |
  | c | correction needed | `correction_needed` |

  g is not offered where the project defines the resource or has its own set for it.

- A new resource ("Add a resource?"): its name, address and auth whole, its description and
  secret instructions cut to ten rows. p adds it to this project, g globally; x denies it, c
  says it needs a correction. Where it takes a secret, the box then asks for it ("Secret for
  planka"): it shows the auth, the secret instructions and which settings it goes to, and the
  keys edit the secret, shown as typed, six rows of it around the cursor (an inverted cell,
  the terminal's own cursor stays hidden). They are readline's: a key or a paste goes in at
  the cursor; Left/Right, Ctrl-B/F, Home/End, Ctrl-A/E and by word Ctrl- or Alt-Left/Right,
  Alt-B/F move it; Backspace, Delete, Ctrl-D, Ctrl-U (to the start), Ctrl-K (to the end),
  Ctrl-W (the word before, up to a space), Alt- or Ctrl-Backspace and Alt-D (by word)
  delete; in any form the terminal sends them (plain, modifyOtherKeys, CSI u).
  Enter saves it, with the resource (`added`); Esc declines (`user_denied`), and nothing is
  added.
- A change to a resource's settings ("Change the resource planka?"): each setting that
  changes, as it will be and, below, as it was. a applies it (`changed`), x denies it, c says
  it needs a correction.
- A new secret ("Secret for planka"), as after a new resource: Enter saves it (`changed`), Esc
  declines (`user_denied`).
- Several requests wait in the order they came, one box at a time; the box says how many.
  A waiting request follows the settings: when a rule set changed meanwhile (by an answer, in
  another launcher, or by hand) decides on a waiting call other than ask, it is done with as
  that rule says, without being asked; a call is made to the resource as it is defined when
  the user answers; the changes shown for a rule set or settings are those from the settings
  as they are now; and a request whose resource is no longer defined (or, for a new one, has
  been defined) ends (`broker_fail`, `resource_changed`).
- While a request waits, the instance's icon is ❓, as for Claude's own questions; after
  it, the icon is what it would be without the request. The sandbox freezes when idle as
  always; a request that came before the freeze stays in its box; answering it thaws the
  sandbox, and so does its end in another way.
- When Claude ends or cancels a call, the waiting request is dropped.

### Settings

Two files, both JSON objects with one section, `resources`:

- the global one, `~/.claude-jail/broker/global.json`;
- the project's, `~/.claude-jail/broker/projects/<the project directory's path, / as _>.json`
  (for `/home/user/app`: `_home_user_app.json`). Two projects whose paths differ only in
  `/` against `_` (`/home/a_b`, `/home/a/b`) share one file.

No sandbox sees either: they hold the secrets. The broker writes them readable by the user
only. The installer puts nothing in them: resources come from the agent's requests the user
approves, or from the user's own edits.

```json
{
  "resources": {
    "planka": {
      "type": "http",
      "description": "Planka, the task tracker on this host. Its REST API (v2) is under /api/.",
      "url": "http://localhost:1337",
      "auth": {"header": "X-Api-Key", "value": "{secret}"},
      "secret_instructions": "An API key of the Planka user the agent acts as.",
      "secret": "<the secret>",
      "rules": [
        {"methods": ["GET"], "path": "/api/**", "kind": "allow",
         "description": "Reading boards and cards for task work."},
        {"methods": ["DELETE"], "path": "/api/boards/*", "kind": "deny",
         "description": "No board is deleted."}
      ]
    }
  }
}
```

- A resource: `description` and `url` (the service's address: `http(s)://host[:port]`,
  nothing more, no spaces or control characters); optionally `type` (the kind of access, of
  which `"http"` is the only one so far and the default), `auth` (the header that carries the
  secret on every call: `header`, its name; `value`, its text on one line, with `{secret}`
  once, where the secret goes), `secret_instructions` (how the user gets the secret),
  `secret` (on one line, at most 4000 characters; empty or left out: not set) and `rules`
  (its rule set: a list of `{methods, path, kind, description?}`; one pattern twice in a set,
  however its methods are ordered, makes the file unreadable). A project's own resources are
  available in that project only.
- A project's own rule set for a resource the global file defines: an entry in the project's
  file with `rules` only. It is the resource's rule set in that project, in place of the
  global one. One for a resource defined nowhere has no effect, and keeps a resource of that
  name from being added until the user removes it (a resource is added with no rules).
- A resource is defined in one of the files only; a name defined in both is an error.
- The broker reads the files for every request, so an edit takes effect at once; a request
  that waits for an answer follows it within seconds. A missing or empty file means no
  settings. When a file cannot be read as the above, or the files clash, the broker does not
  start; when that happens later, no new request is served (`broker_fail`,
  `settings_unreadable`) until it is fixed, and the waiting ones wait on.
- What the user approves is written into the file in place: a broker that ends in the middle
  of writing (the launcher killed) can leave the file empty or cut off, to be repaired by
  hand.
- The user edits the files from the launcher: Ctrl-E, then `b` opens the broker's menu, in
  the dialog box's style; there `g` opens the global file and `p` this project's in the
  user's editor (`$VISUAL`, else `$EDITOR`, else `vi`), on the terminal; Claude's output
  waits meanwhile (the arrow keys and Enter pick an item too), and Esc goes back to the
  launcher's menu. A settings file that is not there yet is made first, with no resources,
  readable by the user only. After the editor ends, the menu says whether the settings read,
  and why not. A change a broker writes into the file while it is open in the editor is lost
  when the editor saves.

### Out of scope

Other kinds of access, the work setup, the desktop app, removing `planka-curl`, rules for the
session only (later: deciding when a session ends, probably through a hook), a view of the
settings other than the user's editor, removing a resource other than by editing,
instructions that tell the agent how to use the broker, request bodies other than JSON, and
showing the request body in the menu.
