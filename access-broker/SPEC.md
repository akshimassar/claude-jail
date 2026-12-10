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
