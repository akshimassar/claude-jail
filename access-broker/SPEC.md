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
with Planka as the only resource installed. The existing helper (`planka-curl`) stays as it
is.

### Clients

1. The agent: Claude Code in the jail, and its subagents. It uses the broker's tools.
2. The user: answers in the approval menu, and edits the settings files.

### Terms

- Resource: a service the broker gives access to, known by a name (`planka`). A call to it is
  an HTTP request: a method (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) and a path.
- Pattern: a class of calls to one resource: a set of methods and a path pattern, written
  `<methods> <path pattern>`, e.g. `GET,POST /api/cards/*`. The methods are one or more of
  the methods, by commas, or `*` for all of them; their order does not matter. In the path,
  a segment `*` stands for exactly one segment, and `**` as the last segment for any rest of
  the path, also none (`/api/**` covers everything under `/api/`). A wildcard as a part of a
  segment (`card*`) is not a pattern. The query string of a call takes no part in matching.
- Rule: a pattern of a resource and what it says about the calls it covers: allow (made
  without asking), ask (the user is asked about each call) or deny (not made). A rule is
  known by its resource and its pattern (its set of methods and its path).
- Project (workdir): the directory the launcher runs Claude Code in.
- Scope of a rule or a resource: the file it is in, the project's (`project`) or the global
  one (`global`).
- The deciding rule of a call: of the rules that cover it, the most specific. The paths are
  compared segment by segment from the left: at the first place where they differ, a
  written-out segment is more specific than `*`, `*` more than `**`, and a path that ends
  there more than one with `**` there. Where the paths are alike, fewer methods are more
  specific (`*` counts as all of them). Of rules still alike, the most cautious decides:
  deny, then ask, then allow. So `GET /api/cards/*` decides over `* /api/**` and over
  `GET /api/*/1`, `DELETE /api/**` over `* /api/**`, and for a `GET`, a deny rule
  `GET,PUT /api/cards/*` over an allow rule `GET,POST /api/cards/*`.

### Tools

The broker is an MCP server named `access-broker`, present in every run of Claude the
launcher starts on a terminal (see Processes and connections). It gives the agent no
instructions beyond the tools' descriptions.

Every result has an `outcome` that says what happened, and usually a `message` in words.
These outcomes can come from every tool:

- `resource_not_found`: no resource of that name.
- `bad_request`: the request itself is wrong (arguments, method, path or pattern not
  accepted, a path or pattern longer than 300 characters).
- `broker_fail`: the broker could not do its part. A `reason` says which:
  `settings_unreadable`, `settings_not_written`, `token_not_set` (the resource's token is
  empty), `resource_changed` (the resource changed or went while the user was asked),
  `file_not_saved` (the response file could not be made), `curl_not_run`.

`list_resources(resource?)`: the resources (name, description, and `defined`: the scope of
the file that defines it) and, for each or for the one named, the rules in effect: pattern,
kind and scope. Outcome `done` with `resources`.

`access_resource(resource, method, path, reason, query?, body?, to_file?)`: makes one call,
if the rules allow it.

- `path` starts with `/` and lies under the resource's path prefix (Planka: `/api/`). It is
  taken as written: its segments consist of letters, digits and `-._~!$&'()+,;=:@`, and none
  is empty, `.` or `..` (so no `%`, `?` or `#`). `query` is a map of names to values (a text,
  a number, a truth value, or a list of them); `body` is a JSON value (not `null`: that
  means no body).
- `reason` says in a sentence what the call is for; the user sees it when asked.
- The deciding rule says what happens: allow, the call is made; deny, it is not; ask, the
  user is asked about this call (allow it once, or deny it). Without one, the call is not
  made.
- Outcomes:
  - `done`: the call was made. With it come the HTTP `status`, and the response body as
    text in `body`, or, when it is longer than 20000 characters or `to_file` is set, as
    `body_file`: the path of a file in the sandbox's TMPDIR, made under a random name, kept
    while the broker runs. An HTTP error status is `done` too: the service answered.
  - `rule_not_found`: no rule covers the call. The rules in effect for the resource come
    with it.
  - `rule_denied`: a deny rule decides on the call; asking again does not help.
  - `user_denied`: the user denied the call; it is not to be retried as it is.
  - `service_fail`: no response came. `reason`: `unreachable`, `timeout` (none within 30
    seconds) or `no_response`.

`add_resource_rule(resource, methods, path, reason)`: asks the user to add a rule for these
methods and this path pattern.

- `methods` is a list of methods, e.g. `["GET", "POST"]`, or `["*"]` for all. `path` is a
  path pattern under the resource's path prefix. `reason` says what the rule is for.
- The user allows it in this project or globally, makes it an ask rule (global), denies it,
  or says it needs a correction. The rule is written to the settings file of its scope, in
  place of a rule with the same pattern there. (A global rule has no effect in a project
  whose file has a rule with the same pattern.)
- Outcomes: `added` with the `rule` (pattern, kind, scope); `user_denied` (not to be asked
  again); `correction_needed` (the user wants the rule different: the agent works out with
  the user how).

`add_resource(name, description, url, path_prefix, reason, auth_header?)`: asks the user to
add a resource (an HTTP service).

- `name`: a small letter, then up to 39 small letters, digits, `-` and `_`; not defined in
  either file. `description`: what it is, at most 200 characters, text only (no control
  characters, line breaks or runs of spaces). `url`: `http(s)://host[:port]`, nothing more.
  `path_prefix`: the paths of its calls lie under it; it starts and ends with `/`, and its
  segments are as a path's. `auth_header`: the header that carries its token, if it needs
  one. `url`, `path_prefix` and `auth_header` are at most 100 characters each. The agent
  never gives the token.
- The user adds it to this project or globally, denies it, or says it needs a correction. It
  is written to the settings file of its scope with its token empty; the broker adds no rules
  for it (rules already in the files under that name apply to it). When it needs a token and
  has been written, the launcher then opens that file in the user's editor (once its menu is
  closed and the pane shows), so that they put the token in; if the editor cannot run or the
  file does not read after, the broker's menu says so. Until the token is in, calls to it end
  with `broker_fail`, `token_not_set`.
- Outcomes: `added` with the `resource` (`name`, `scope`, and `token_header`, the header the
  user puts the token in for, or `null`); `user_denied`; `correction_needed`. A request
  whose name gets defined while it waits ends with `broker_fail`, `resource_changed`.

Guarantees:

1. The tokens are added on the host. They are in no tool result, no sandbox sees the files
   they are in, and the request cannot set headers.
2. A call goes only to the resource's own address; redirects are not followed.
3. Every call is checked against the rules by its real method and path. What the agent
   writes in `reason` cannot widen a rule, and a rule is added only by the user's answer.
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
the centre of the screen, as wide as its content needs (up to 76 columns), drawn over
Claude's screen. Claude's screen keeps its size and keeps updating under and around the box.

- The box's header asks the question ("Add a rule for planka?", "Allow a call to planka?"),
  with the number of waiting requests at its right end when there is more than one. The box
  shows what is asked: for a call, its method and path and the ask rule that decides on it;
  for a new rule, its methods and its path. With it, the reason in the agent's words
  (wrapped between words), and the rules in effect for the resource, one per row; the
  answers are listed with their keys. The call and the pattern are always shown whole, on as
  many rows as they take. In a pane too small for that or for the answers, the box only
  says how large the pane has to be, and takes no answer until it is.
  Text that comes from the agent is shown as text only: control characters are removed; of
  the reason and the rules, what does not fit is cut.
- While the box is open, the cursor is hidden and keys do not reach Claude. Only the
  answers below are taken, as small letters; other keys do nothing. An answer counts only after half a second without a
  key since the box appeared, so that what is being typed to Claude as the box comes up is
  no answer; the same holds when the box appears again, or what it asks changes. The
  launcher's own keys (Ctrl-E, Ctrl-S, Ctrl-R) work as always; while the launcher's menu is
  up, or the pane is hidden behind another instance, the box is not shown and comes back
  after it.
- Answers for a call an ask rule decides on: a makes the call, this once; x denies it
  (`user_denied`).
- Answers for a new rule:

  | Key | Answer | Rule added | Outcome |
  |-----|--------|------------|---------|
  | p | allow in this project (workdir) | allow, project | `added` |
  | g | allow globally | allow, global | `added` |
  | a | ask each time | ask, global | `added` |
  | x | deny | none | `user_denied` |
  | c | correction needed | none | `correction_needed` |

- For a new resource ("Add a resource?"), the box shows its name, description, address, path
  prefix, the header its token goes in (or none), the reason, and the rules already filed
  under its name (they apply once it is added); all but the reason and the rules whole.
  Answers: p adds it to this project, g globally (`added`; then the editor, as said under
  `add_resource`); x denies it (`user_denied`); c says it needs a correction
  (`correction_needed`). The box takes no typed text: the token goes in in the editor.
- Several requests wait in the order they came, one box at a time; the box says how many.
  A waiting call follows the settings: when a rule added meanwhile (by an answer, in
  another launcher, or by hand) decides on it other than ask, it is done with as that rule
  says, without being asked; a call is made to the resource as it is defined when the user
  answers, and a request whose resource is no longer defined ends (`broker_fail`,
  `resource_changed`).
- While a request waits, the instance's icon is ❓, as for Claude's own questions; after
  it, the icon is what it would be without the request. The sandbox freezes when idle as
  always; a request that came before the freeze stays in its box; answering it thaws the
  sandbox, and so does its end in another way.
- When Claude ends or cancels a call, the waiting request is dropped.

### Settings

Two files, both JSON objects with the sections `resources` and `rules`:

- the global one, `~/.claude-code/access.json` (installed with Planka where there is none;
  never replaced);
- the project's, `~/.claude-code/projects/<the project directory's path, / as _>.json`
  (for `/home/user/app`: `_home_user_app.json`). Two projects whose paths differ only in
  `/` against `_` (`/home/a_b`, `/home/a/b`) share one file.

No sandbox sees either: they hold the tokens. The broker writes them readable by the user
only.

```json
{
  "resources": {
    "planka": {
      "type": "http", "description": "Planka, the task tracker",
      "url": "http://localhost:1337", "path_prefix": "/api/",
      "auth": {"header": "X-Api-Key", "value": "<the token>"}
    }
  },
  "rules": {
    "planka": {"GET /api/**": "allow", "DELETE /api/**": "ask", "DELETE /api/boards/*": "deny"}
  }
}
```

- `resources`: for each name, `description`, `url` (the service's address:
  `http(s)://host[:port]`, nothing more, no spaces or control characters) and `path_prefix`
  (starting and ending with `/`, its segments as a path's); optionally `auth`, the header
  that carries the token on every call (`header`: its name; `value`: its text, on one line),
  and `type`, the kind of access, of which `"http"` is the only one so far and the default.
  A project's own resources are available in that project only. The user puts a token in by
  editing the file.
- `rules`: for each resource, its patterns (e.g. `"GET,POST /api/cards/*"`) with their kind
  (`allow`, `ask` or `deny`). Rules of a resource that is not defined have no effect. One
  pattern written twice in a file (`"GET,POST /x"`, `"POST,GET /x"`) makes it unreadable; a
  rule the broker writes replaces its pattern however it was written.
- Merging: a resource is defined in one of the files only; a name defined in both is an
  error. The rules of both files apply; a rule of the project's file replaces the global rule
  with the same pattern.
- The broker reads the files for every request, so an edit takes effect at once; a call that
  waits for an answer follows it within seconds. A missing or empty file means no settings.
  When a file cannot be read as the above, or the files clash, the broker does not start;
  when that happens later, no new request is served (`broker_fail`, `settings_unreadable`)
  until it is fixed, and the waiting ones wait on.
- A rule or a resource is written into the file in place: a broker that ends in the middle
  of writing (the launcher killed) can leave the file empty or cut off, to be repaired by
  hand.
- The user edits the files from the launcher: Ctrl-E, then `b` opens the broker's menu, in
  the dialog box's style; there `g` opens the global file and `p` this project's in the
  user's editor (`$VISUAL`, else `$EDITOR`, else `vi`), on the terminal; Claude's output
  waits meanwhile, and Esc goes back to the launcher's menu. A settings file that is not
  there yet is made first, with empty sections, readable by the user only. After the editor
  ends, the menu says whether the settings read, and why not. A rule or resource a broker
  writes into the file while it is open in the editor is lost when the editor saves.

### Out of scope

Other kinds of access, the work setup, the desktop app, removing `planka-curl`, rules for the
session only (later: deciding when a session ends, probably through a hook), a view of the
settings other than the user's editor, removing or changing a resource other than by
editing, instructions that tell the agent how to use the broker, request bodies other than
JSON, and showing the request body in the menu.
