# Terms

The project's vocabulary (skill `ubiquitous-language`). Not covered yet: the **Access
broker**'s own terms, and what happens inside an Original Claude Code process (skills,
subagents), other than the independent review; see `notes/To do - vocabulary.md`.

## Host layer

Things:
- **Host**: a computer an **Application** runs on: the home host or the work host.
  - Avoid: setup (say **Host** or **Application type**, whichever is meant)
- **Application**: what runs **Original Claude Code** or **Original Claude desktop** in a
  **Sandbox** on a **Host**.
- **Application type**: whether an **Application** is the **CLI application** or the
  **Desktop application**.
- **CLI application**: the **Application** that runs **Original Claude Code**, through the
  **Launcher**.
- **Desktop application**: the **Application** that runs **Original Claude desktop**,
  through the **Desktop launcher**.
- **Installer**: what installs this repository's files on a **Host**.

## Sandbox layer

Things:
- **Sandbox**: the environment an **Application** runs a program in, isolated from the
  **Host**'s files and network, whose processes are frozen (but the **API recorder**'s
  **Service process** in it) and stopped as one group: one per **Launcher instance**, and one
  for **Original Claude desktop**.
  - Avoid: jail; systemd scope (the mechanism of the group)
- **Firejail profile**: the settings a **Sandbox** starts with.
- **Firewall rules**: the rules that limit which network addresses a **Sandbox** can reach.
- **Dynamic chain**: the part of the **Firewall rules** that allows hosts whose
  addresses are looked up while the **Sandbox** runs.
  - Avoid: dynamic access, `DYNAMIC_ALLOW` chain
- **Curl wrapper**: a command on the **Host** that calls one service and adds its
  **Secret**.
  - Avoid: helper
- **Secret**: what gives access to a service: a password, token, API key or access code.
  - Avoid as the general name: credential, token, access code
- **Project directory**: the directory the **Launcher** runs **Original Claude Code** in.
  - Avoid: project, workdir, work directory

Actions:
- **Freeze** a **Sandbox**: suspend all its processes.
- **Thaw** a **Sandbox**: resume them.

## Launcher layer

### CLI application

Things:
- **Access broker**: the part of the **Launcher** that gives the **Agent** access to what
  is outside the **Sandbox**, with the user's approval, and holds the **Secrets** for it.
  - Avoid: broker (alone)
- **Launcher**: the program `claude` that runs **Original Claude Code** in a **Sandbox**
  and relays its terminal input and output.
- **Launcher instance**: one of the **Launchers** running for one **Project directory**,
  each with its own **Sandbox**.
  - Avoid: pane (a tmux term, used only for tmux)
- **Launcher menu**: the **Launcher**'s own screen with its settings and actions, shown in
  place of **Original Claude Code**'s screen.
  - Avoid: Ctrl-E menu
- **Access broker part of the Launcher menu**: where the **Access broker**'s settings are
  edited.
  - Avoid: broker's menu
- **Approval menu**: the part of the **Launcher menu** where the user allows or refuses a
  request of the **Access broker**.
  - Avoid: dialog box, box, approval box
- **API recorder**: the part of the **Launcher** that records the API requests of **Original
  Claude Code** and their responses.
  - Avoid: proxy, API dump (that is the file)
- **API dump**: a file the **API recorder** writes: the requests from a start of **Original
  Claude Code**, or a change of its **Session**, to the next.
- **Service process**: a program the **Launcher** runs in the background, on the **Host** or in
  the **Sandbox**, until it stops it.
- **Agent phase**: what the **Agent** is doing, as far as the **Launcher** can tell:
  starting, idle or thinking (in a turn, or while there are **Background tasks**).
  - Avoid: state, turn, working
- **User phase**: what the user is doing, as far as the **Launcher** can tell: inputting,
  waiting or away.
  - Avoid: state
- **Grace period**: how long the **Sandbox** runs after the last **Hook event** that told of
  the **Agent**'s turn or changed the **Background tasks**, before it may be frozen while the
  **Agent** is idle.
- **Session state**: what the **Launcher** keeps of a **Session** over a **Restart**: the
  **Attention** and **Autonomous mode**, with the id of the **Session** they belong to.
- **Autonomous mode**: a **Session**'s mode in which the **Agent** and its **Background
  tasks** may work without the user for a given time.
  - Avoid: autonomous mode for the skill (that is the autonomous skill)
- **Attention**: the reason the **Agent** waits for the user.
- **Attention icon**: a **Launcher instance**'s mark in the terminal title that shows the
  **Attention**.
  - Avoid: pending-review icon
- **Terminal request**: an escape sequence a program writes to the terminal to ask it for
  information, or to turn on **Terminal reports** of an event.
  - Avoid: query
- **Terminal report**: an escape sequence the terminal sends to a program because of a
  **Terminal request**: once, or each time the event happens. It is not input from the user.
  - Avoid: reply, report (alone)

Actions:
- **Restart** **Original Claude Code**: start it again in a new **Sandbox** within the
  running **Launcher**, with the same **Session** or a new one.
- **Restart** the **Launcher**: the **Launcher** stops its **Sandbox** and starts again in
  its installed version, as the same **Launcher instance**.
  - Avoid: reload

A restart is always named with what it restarts.

### Desktop application

Things:
- **Original Claude desktop**: the vendor's desktop program, run in a **Sandbox**.
  - Avoid: app, desktop app, Claude desktop app
- **Desktop launcher**: the program `claude-desktop` on the **Host** that starts and stops
  **Original Claude desktop** and shows the **Control bar**.
  - Avoid: launcher (alone: that is the **Launcher**)
- **Control bar**: the **Desktop launcher**'s window with **Original Claude desktop**'s
  state and controls.
  - Avoid: control window
- **xpra server**: the display server in the **Sandbox** that **Original Claude desktop**
  draws on.
- **xpra client**: what shows **Original Claude desktop**'s windows on the **Host**'s
  desktop; frozen and stopped with the **Sandbox**, but not isolated by it.

Actions:
- **Start** the **Sandbox**: the **Desktop launcher** starts **Original Claude
  desktop** in a new **Sandbox**.
- **Stop** the **Sandbox**: end all its processes.
  - Avoid: stop the app
- **Quit**: **Stop** the **Sandbox**, and the **Desktop launcher** exits.
- **Restart** the **Desktop launcher**: it **Stop**s its **Sandbox** and starts
  again with the same arguments.

## Agent layer

The **Agent**, and the mechanisms of **Original Claude Code** the **Launcher** uses.

Things:
- **Agent**: the role: Claude doing the work, through **Original Claude Code** or
  **Original Claude desktop**, or in a chat.
  - Avoid: as the name of a program
- **Original Claude Code**: the vendor's CLI program, run by the **Launcher** in a
  **Sandbox**.
  - Avoid: claude (other than as the command), Claude Code (alone)
- **Session**: one dialogue of the **Agent** with the user, which can be resumed later.
  Other sessions are qualified (tmux session, login session).
  - Avoid: conversation, dialog, Claude Code session, agent session
- **Transcript**: the record of a **Session** that **Original Claude Code** keeps.
- **Hook event**: something that happens in **Original Claude Code** and makes it run a
  **Hook**, e.g. `Stop`. Always called by **Original Claude Code**'s name for it.
- **Hook**: **Original Claude Code**'s mechanism that runs a command, triggered by a **Hook
  event**.
- **Background task**: work that goes on in **Original Claude Code** after the **Agent**'s turn
  ends, of any type: a subagent, a shell command, a workflow, ... The name is that of the
  list in the **Hook events** (`background_tasks`). Scheduled prompts aren't among them.
  - Avoid: background agent, background subagent (one of the types)
- **Status line**: the line in **Original Claude Code**'s screen that shows the state of
  the **Session**; its content is computed by the **Launcher**.

## Work layer

How the **Agent** makes and reviews changes, with the skills and subagents of the **Agent**
layer.

### Independent review

Things:
- **Independent reviewer**: the subagent that has a change reviewed by **Satellites**,
  composes their reports into one and gives the **Verdict**.
  - Avoid: composer, outer agent, upper-level agent
- **Satellite**: a subagent that does one review of the change for the **Independent
  reviewer**.
  - Avoid: inner agent, panelist
- **Readable files**: the files a review may read besides the change and the requirements.
  - Avoid: context, FS context
- **Readable files description**: the caller's words for which files are the **Readable
  files**; the **Independent reviewer** makes each **Satellite**'s copy from it.
- **Finding**: what a review reports: a **Defect** or a **Suggestion**.
  - Avoid: issue, comment
- **Defect**: a **Finding** that something is wrong: a **Behaviour defect**, an
  **Architecture defect** or **Insufficient information**.
- **Behaviour defect**: the behaviour differs from the expected one.
- **Architecture defect**: a Violation described in the skills `layered-architecture` or
  `ubiquitous-language`.
- **Insufficient information**: the requirements or the **Readable files** lack what is
  needed to judge a part of the change.
- **Suggestion**: a **Finding** that something could be better, though nothing is wrong.
- **Frequency**: how often a **Defect** will be encountered.
  - Avoid: likelihood
- **Consequence**: what goes wrong when a **Defect** is encountered.
- **Severity**: the product of a **Defect**'s **Frequency** and **Consequence**.
- **Verdict**: the result of a review, APPROVE or REJECT, judged by the **Severity** of the
  **Defects**.

Actions:
- **Re-evaluate** a **Defect**: the **Independent reviewer** corrects its **Frequency** and
  **Consequence** with what it knows beyond the **Satellite**'s **Readable files**.
