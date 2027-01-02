# The macOS App

Metabrowser opens each folder or GitHub repository in its own Mac window.
You can open folders from Finder, switch between recent items, and return to your
windows when you next launch the app.
Each window shows the same files, history, and pull requests as the web browser, served
by the `metab` the app runs for that folder.

For a compatible app and CLI pair, check the
[release status](guide-installation.md#release-status).
The [installation guide](guide-installation.md#the-macos-app) covers downloading the
signed, notarized release, guided CLI setup, and building from source.
Once the app is open:

- Press **Command-O** to open a folder or file.
  To explore its contents, see [Browsing Files](reference-files.md).
- Press **Command-L** to open a GitHub repository or pull request.
  See [Opening GitHub Links](#opening-github-links).
- To show a file or review from a terminal, see
  [Opening From a Terminal or an Agent](#opening-from-a-terminal-or-an-agent).
- If a folder fails to start, use [Help > Check Setup…](#checking-the-setup) to inspect
  the `metab` CLI and tools, and **Help > Open Logs Folder** to read that folder’s
  server output.
- Choose **Metabrowser > Check for Updates…** at any time to check for newer
  `Metabrowser.app` and `metab` releases.
- If a running server is slow or a request fails, **Help > Open Event Log** shows
  request timings and errors.
  See [Browsing the Log](dev-realtime-debugging.md#browsing-the-log).

`Metabrowser.app` and the `metab` CLI discover each other automatically regardless of
install order: you can install `metab` beforehand or open the app first and follow its
guided setup in **Settings > CLI Setup (`⌘,`)**, which covers all three setup parts in
one place:

1. **`metab` CLI (required):** Installed via `uv`; local folders and local Git history
   work immediately once connected.
2. **GitHub CLI (`gh`) (optional for local files; required for GitHub features):** Local
   folders and local Git history work completely fine without `gh`. Install and sign in
   with `gh auth login --hostname github.com` for GitHub pull requests, issues, private
   repositories, and cloud mirrors.
3. **Agent Skill (optional, for coding agents):** Install with
   `metab skill install --global` so coding agents can inspect workspaces and open
   targets in Metabrowser.

Follow [Git and GitHub Setup](guide-installation.md#git-and-github-setup) when setting
up GitHub features, then use **Settings > CLI Setup > Refresh** or **Help > Check
Setup…** (`metab doctor`) to inspect all three parts.
**Help > Metabrowser Website** and **Help > Metabrowser Documentation** open the project
website and documentation in your default browser, and **Help > Metabrowser Code** opens
`jlevy/metabrowser` as a cloud mirror window inside Metabrowser.

## Opening Folders and Files

- **File > Open Folder…** (Command-O) chooses one or more folders or files.
  It shows hidden folders and files, such as `~/.claude` with an agent’s logs;
  Command-Shift-Period hides them in the panel.
- **Finder’s Open With and the Dock icon** accept folders.
  A file opens through File > Open Folder…, a drop on a window, or
  `open -a Metabrowser path/to/file`.
- **A file opens in its folder:** in the most specific open folder that contains it, or
  else in its own folder, as `metab serve FILE` serves the file’s folder.
  A symbolic link opens where it points.
- **A drop on a window:** a dropped folder opens as a folder of its own, and a dropped
  file opens as above.
  Dropped text and web links stay with the page.
- **A folder already open** brings its window forward instead of starting a second
  server.

Each folder has one server.
Closing a folder’s last window stops it, so reopening the folder starts a new one.
**File > Close Folder** closes the folder the front window shows in every window that
shows it; each of those windows shows the folder open in the background that you looked
at last, or closes if there is none.
While a dialog or panel is open on one of those windows, it does nothing.
If a server stops answering or fails to start, the window says so and offers Retry, Open
Server Log, **CLI Setup…**, and **Check Setup…**.

Opening a folder in Desktop, Documents, Downloads, iCloud Drive, or on another volume
asks once for access, in Metabrowser’s name, because the app starts the server that
reads it.

## Window Shortcuts

- **Command-M** minimizes the front window to the Dock (Window > Minimize).
- **Fn-Control-F** fills the desktop in the current Space (Window > Fill).
- **Control-Command-F** enters or exits full screen (View > Enter Full Screen or Exit
  Full Screen).

See
[Apple’s window tiling shortcuts](https://support.apple.com/en-us/guide/mac-help/mchl9674d0b0/mac).

## Opening From a Terminal or an Agent

```shell
metab open ./notes
metab open ./notes/report.md
metab open https://github.com/owner/repo/pull/123
```

`metab open TARGET` asks the installed app to open a folder, file, or GitHub URL and
starts the app if needed.
With the default settings, it opens a browser when no app is installed.
Use `--open-in app` to require the app.
The [command-line guide](reference-cli.md#presenting-a-target-metab-open) describes the
report, exit codes, and `--dry-run`, which checks a target without sending it.

- **Which app:** `metab open` asks LaunchServices, so it finds the app wherever macOS
  has registered it: an installed release first, then a development build, which is what
  every build from source is.
  `--app-bundle-id` or `METABROWSER_APP_BUNDLE_ID` names another.
- **Only the installed app:** `metab open` sends only to a current build installed in
  the system’s or your own Applications folder, so install the app there and open it
  once. A build elsewhere, such as one left where it was built, is refused with
  `app_not_installed`, a build without the handoff marker or another app an override
  names with `app_not_marked`, and an older app release below the CLI’s minimum
  compatible app version with `app_too_old`, rather than send what it would drop or run.
  [The command-line guide](reference-cli.md#presenting-a-target-metab-open) lists the
  checks and the developer setting that lifts the first.
- **A file:** a file named alone joins the most specific folder the app has open that
  holds it, and otherwise opens in its own folder.
  A file named with `--path` inside a folder opens in that folder, unless a folder
  inside it that holds the file is open already, where the file then shows.
- **A folder inside another:** the app opens each folder in a window of its own, so
  `--path` naming a folder is not sent to it; open that folder itself.
- **No app, or a browser by choice:** when no app takes the target on an interactive
  terminal, `metab open` runs a local `metab serve` server in the foreground and opens
  your browser until Ctrl-C; in non-interactive mode or with `--json`/`--yaml`, pass
  `--detach` to start a detached background server that prints its address, process ID,
  and log. Set `open_in` to `app` to send only to the app, or to `browser` to skip it, in
  `config.yml`, `METABROWSER_OPEN_IN`, or `--open-in`
  ([choosing the app or a browser](reference-cli.md#choosing-the-app-or-a-browser)).
- **No confirmation yet:** the app does not answer, so `metab open` reports what
  LaunchServices accepted, never that a window shows it.
- **In an agent’s sandbox,** LaunchServices may not answer; the report says
  `lookup_failed` or `open_failed`, with its own exit status, rather than that no app is
  installed.
  [Working with agents](guide-working-with-agents.md#let-an-agent-reach-the-app-from-a-sandbox)
  has the settings that let an agent run `metab open` outside its sandbox, and the
  `metabrowser` skill uses `metab open` to hand you pages.

## Opening GitHub Links

The app opens the GitHub links `metab serve URL` opens in a browser: a repository, a
pull request and its tabs, a commit, and a file or folder at a branch, tag, or commit.
File > Open URL… (Command-L) opens one you paste or type, `metab open URL` sends one to
the app, and so does `open -b io.github.jlevy.metabrowser URL`
(`io.github.jlevy.metabrowser.dev` for a development build).
`metab` reads each link first, and the app shows what `metab` makes of it.

- **File > Open URL…** takes a GitHub URL or a bare repository shortcut such as
  `jlevy/metabrowser`. When you press Open, the field shows the full URL. `owner/repo`
  expands to `https://github.com/owner/repo`, and `github.com/owner/repo`,
  `//github.com/owner/repo`, and `http://github.com/…` also open over HTTPS. Use the
  GitHub URL for a pull request, commit, file, or folder.
  A space or a letter outside ASCII in the path is sent encoded, as a browser sends it,
  so a file named `Design Notes.md` opens as it does with `metab serve URL`. Open checks
  the URL with `metab`. The panel shows progress until the repository window opens.
  If Metabrowser is still finding or checking the `metab` CLI, the panel waits for it.
  If the URL check fails, no usable `metab` CLI is available, or Metabrowser cannot open
  the repository window, the panel keeps your text and shows the reason under the field.
  Server startup progress and errors appear in the repository window.
- **Always the mirror:** a link opens Metabrowser’s own copy of the repository, its
  mirror in `metab`’s cache, never a checkout of it that you have open
  ([Open Modes](project/architecture/arch-open-modes.md)).
- **A window of its own:** the mirror opens in a new window, as every folder does, also
  while a window shows a checkout of the same repository, which keeps showing your
  working tree.
- **External links ask before a first clone.** A link sent by Terminal or another app
  asks before it clones a repository the cache does not hold.
  The dialog names the repository and says that Metabrowser will read it and its pull
  requests with your `gh` sign-in.
  Cancel is the default button.
  Other links go on opening while the question waits, and more links into the same
  repository wait for your one answer, which opens the newest.
  After Cancel, links into that repository sent in the same burst are not opened, and
  the app says how many; a link sent later asks again.
  A repository the cache holds opens without asking.
  Submitting Open URL… or choosing a repository from a native recent menu or the folder
  chooser gives permission for that open, so Metabrowser skips the clone dialog.
- **One window per repository:** a repository opens in one window, on its default
  branch, whatever link opened it, and every link into the repository opens in that
  window: a second pull request goes to its page in the same window, and a link to a
  branch, a commit, a folder, or a file goes to its page at the revision it names.
  Each link also refreshes the repository from GitHub, so what it shows is current.
  The window’s server keeps running, so this takes a moment, not a restart; when a link
  names another branch or commit than the window shows, the window switches to it, and
  its other windows offer to reload on it.
  A start under way, such as a first clone, finishes first, and the newest link sent
  meanwhile opens then.
  Without a window, a new one opens, and its server clones the repository, or uses the
  clone the cache has.
- **A branch or commit the copy lacks:** a link to a branch, tag, or commit pushed since
  the copy was last fetched waits for the refresh the link starts, then goes to the
  link’s page. If GitHub does not have it either, the window stays where it was and the
  app says so.
- **A first clone** of a large repository can take minutes.
  The window says it is starting meanwhile, with the clone’s progress under it, as
  `metab` reports it in Terminal: how far the clone has got, how fast, and for how long,
  then that it is done, and then that it is reading the pull request the link names.
  File > Open Server Log shows the whole account.
  The app waits for as long as the clone keeps reporting progress, up to `metab`’s own
  bound on a clone, and gives up on one that stops; the window then offers Retry.
  Folders you open meanwhile start at once; another repository waits for the clone, and
  its window says so.
- **When GitHub is the problem,** the window of a repository or pull request that could
  not be opened identifies the cause: GitHub CLI (`gh`) is missing, `gh` is older than
  `metab` requires, `gh` is signed out (or lacks the `repo` scope or repository access),
  the repository was not found, the connection to GitHub failed, or GitHub limited
  requests or answered with an error.
  Local folders and local Git history keep working without `gh`. The window shows
  `metab`’s message and copyable fix commands (such as installing or upgrading `gh`, or
  running `gh auth login --hostname github.com`), **Copy Message** to copy all of it,
  and buttons to open **CLI Setup…** or **Check Setup…** (`metab doctor`). When `gh` is
  installed and the failure requires signing in, run the commands in Terminal and switch
  back: Metabrowser tries again automatically, as Retry does, and the window says so.
  Any other failure waits for Retry, since trying again on every switch could restart a
  long clone from the beginning or ask GitHub again while it asks for fewer requests.
  After installing or upgrading `gh`, click **Refresh** in **Settings > CLI Setup** (or
  **Run Doctor Again** in **Check Setup**, which re-resolves tool paths) and then
  **Retry**.
- **A link `metab` refuses**, such as an issues page, shows `metab`’s message, which
  says what to do. A link to another site, an `http` link, and a link with a user name, a
  password, or a port other than 443 show the app’s own message.
- **Many links at once** are read one at a time, a link sent again while it waits opens
  once, and what could not be opened is said in one message at the end, never over
  another message or question.
- **Not restored:** a repository’s window does not come back with the last session.

## Windows

- **Titles:** each window is titled with its folder’s short name, or its full name while
  another open folder has the same short name.
  The title’s tooltip gives the full name and whether the folder is a local folder, a
  local Git checkout, or a cloud mirror; Command-click or right-click a local folder’s
  title for its path menu.
- **Switching folders:** click a window’s title, marked by the small chevron after it,
  for the folder chooser.
  It lists the open folders, in the order you opened them, with a check mark beside the
  name of the window’s own, then the recent folders that are not open.
  Each row’s mark stands beside the name: a cloud for a GitHub repository, a folder with
  Git’s branch for a Git checkout, and a folder with a dot for any other folder, the
  same marks as at the top of the page’s navigation column, and the row’s location, or
  “In another window”, is the line below the name; a location too long for that line is
  cut in the middle, and its tooltip gives all of it.
  Choosing a folder or repository brings its window forward or opens a separate window
  for it. A folder open in the background keeps its page and server when it gets a window
  of its own. **Close Background Folders** at the foot of the chooser closes every folder
  no window shows. Dragging the title still moves the window; a double-click on it opens
  the chooser too, where the rest of the title bar zooms the window.
- **Switching by keyboard:** View > Switch Folder… (Shift-Command-O) opens a panel over
  the window that lists the same folders, the one you looked at last first, so
  Shift-Command-O then Return goes back to it.
  Type to filter by name or path, Return to go to the selected folder (in this window,
  or by bringing forward the window that shows it), Option-Return to open it in a new
  window, and Escape to close the panel.
  Command-Delete clears what you typed; with nothing typed, it closes the selected open
  folder.
- **A window per folder:** every folder opens in a window of its own, from File > Open
  Folder…, Open URL…, Open Recent, the Dock, Finder, `metab open`, or the folder
  chooser, and a window never becomes a tab of another.
  Window > Merge All Windows and the tab bar are not offered, and System Settings >
  Desktop & Dock > “Prefer tabs when opening documents” does not apply.
  A folder already open brings its window forward instead.
- **Links:** a link to the same server stays in the window, and Command-click opens it
  in a new window of the same folder, which shares its server.
  Links to other sites open in your default browser.
  Turn on **External URL clicks open as preview popover** in **Settings > General** to
  preview those links in Metabrowser.
  The preview keeps navigation on the original site and suppresses JavaScript dialogs.
  The preview’s **Open in Browser** button opens the original URL in your default
  browser. Hover over a link to see its destination.
  The **View on GitHub** button has its own popover.
  [View on GitHub](#view-on-github)
- **Open:** a PDF’s view has Open, which opens the PDF in the app your Mac uses for
  PDFs, Preview unless you chose another; Download saves a copy instead.
  In a folder, Open opens the file itself.
  For a pinned revision or a GitHub repository, which have no file on your Mac, it opens
  a read-only copy that Metabrowser downloads to its caches folder and removes at a
  later launch; a copy of a file without an extension takes the one its type has, so a
  PDF named `untitled` opens as `untitled.pdf`. Open opens only PDFs, images, audio, and
  video, never a script, an app, or an installer.
  When no app on your Mac opens that kind of file, Open saves a copy in Downloads
  instead, under a new name if the name is taken, and offers Show in Finder; the first
  time, macOS asks whether Metabrowser may use Downloads.
- **Folders in the background:** each window keeps its page, minimized or not, and so do
  the three background folders shown most recently.
  Any other folder open in the background gives up its page to save memory and reloads
  it when a window shows it again, at the top of the page and without its Back and
  Forward history.

The menus add what a browser would: File > Restart Server, Open in Default Browser, Open
Server Log (each folder has its own log), and Print; View > Back, Forward, Reload Page,
and zoom, which the app remembers; Edit > Find; and Help > Metabrowser Website,
Metabrowser Documentation, Metabrowser Code (which opens `jlevy/metabrowser` as a cloud
mirror window in the app), Check Setup…, Open Logs Folder, and Open Event Log, which
opens Metabrowser’s own [event log](dev-realtime-debugging.md#browsing-the-log), the
record of what the servers it runs did and how long each took, at its newest segment in
a window on the log’s own folder, which Open Recent does not list.
The mark at the title bar’s trailing end opens a menu with those same three Metabrowser
items.

Back and Forward sit in a fixed position to the right of the project chooser slot so
they never shift as folder or repository names change length; long names truncate with
an ellipsis before the chooser chevron, and empty space between a short name and Back
drags or zooms the window like the rest of the title bar.
Hold either button or secondary-click it to open a menu of pages in that direction,
nearest first. Choose a page to jump directly to it.

Two-finger trackpad swipes left and right also step Back and Forward when macOS’s
Trackpad “Swipe between pages” setting is on and the content under the pointer cannot
scroll further horizontally (so wide diffs, code blocks, and tables still scroll
normally). Instead of sliding the whole window frame and sidebar, a translucent
rounded-square edge chevron matching the title-bar buttons tracks your fingers, and only
the preview pane updates with a subtle directional transition.
Use **Command-[** / **Command-]** or **Command-Left Arrow** / **Command-Right Arrow**
outside text editing to step Back and Forward; inside the Find bar and page text inputs,
Command-Left and Command-Right keep standard macOS beginning- and end-of-line cursor
motion. View on GitHub popovers keep their own Back and Forward navigation unchanged.

On the right side of the title bar beside the project mark sit two frameless buttons
with matching hover highlights and native tooltips (leaving the center of the title bar
open for dragging): a link icon to copy the full local Metabrowser server URL, and a
compact clickable URL button with a trailing outward arrow that abbreviates long
addresses and opens the full URL in your default browser.

Edit > Find (Command-F) opens a find bar above the page.
It searches as a browser’s find does: the whole page, the navigation pane included,
without regard to case, wrapping at either end, and it searches the page as it is now,
after you open another file in place.
Typing searches as you go; Return or Command-G finds the next match, Shift-Return or
Shift-Command-G the previous one; Command-E makes the selected text the search string;
and Escape or Done closes the bar.
The search string is the one other apps’ Find shares.

## View on GitHub

A page whose file, folder, pull request, or commit has a page on github.com shows a View
on GitHub button, the GitHub mark and a chevron, directly after its title
([Browsing Files](reference-files.md)). In the app, clicking the mark opens that page on
github.com in a popover below the button, over most of the window, without leaving
Metabrowser’s page.

- **Closing it:** Escape, Command-W, or a click outside the popover closes it.
  Opened again soon after for the same item, it is as you left it, with its Back and
  Forward history; after it has stayed closed a while, it loads the page again, unless
  you had typed a comment or other text there and not sent it, which it keeps.
  A page that did not load, offline say, loads again when you open the popover or press
  Command-R.
- **In the popover:** a header holds Back and Forward, the github.com location the
  popover shows, Copy Link, and Open in Browser, which opens that page in your default
  browser and closes the popover.
  While the popover has the keyboard, View > Back, Forward, Reload Page, and zoom act on
  it, and so does File > Open in Default Browser; File > Print and Edit > Find are off.
  Its zoom is its own: it starts at actual size and is not remembered.
- **The button’s menu:** Copy Link copies the github.com address, and Open in Browser
  opens it in your default browser instead of the popover.
  A Command-click on the button opens your browser too.
- **Files and dialogs:** a file panel GitHub asks for, such as “click to add files” on a
  comment box, and a question it asks, such as whether to discard an edit, open over the
  popover, which stays open behind them.
- **Links in the popover:** pages on github.com and on GitHub’s content and asset sites
  (githubusercontent.com and githubassets.com) stay in the popover.
  A link to any other site, and a download, opens in your default browser.
  A file you drop on the popover, such as a screenshot on a comment box, goes to
  github.com.
- **Opening a GitHub URL directly** with File > Open URL…, `metab open URL`, or
  `open -b` opens Metabrowser’s view of it.
  [Opening GitHub Links](#opening-github-links)

### Signing In to GitHub

Sign in to github.com once, in any window’s popover, and you stay signed in in every
window, and after you quit and reopen the app.
The popover keeps what github.com stores, its sign-in cookies, cache, and other site
data, in its own store across all **View on GitHub** popovers.
Ordinary external previews use temporary website data.
macOS keeps GitHub’s store under `~/Library/WebKit` in the app’s folder.
It is apart from your browser, from Metabrowser’s own pages and settings, and from your
`gh` sign-in, which is what Metabrowser reads repositories and pull requests with.
A development build keeps a store of its own.

- **Who can use it:** as with a browser, anyone using your Mac account can open the app
  and act as you on github.com.
- **Signing out:** sign out on github.com in the popover, or choose Metabrowser > Clear
  Website Data…, pick `github.com` or All Websites, and Clear.
  That removes everything the sites you picked stored in the app, signs you out of them
  in every window, and reloads each popover showing one of them.
  It leaves your `gh` sign-in, your browser, and Metabrowser’s settings as they were.
- **Ways to sign in:** a password, with GitHub’s two-factor code, signs in within the
  popover. A sign-in that goes through another site, such as an organization’s single
  sign-on, opens that site in your default browser, so it signs you in there and not in
  the app.

## Recent Items

File > Open Recent, the Dock icon’s menu, and the folder chooser’s Recent section list
what you opened lately, most recent first: the folders and GitHub repositories you
opened in the app, in either build of it, and those `metab` served in Terminal.
It is `metab`’s own list of [recent targets](reference-cli.md#recent-targets), so
`metab recent list` shows the same entries, and a folder stays in it however many others
you open, up to the list’s length.

- **A file** adds the folder it opened in.
- **A GitHub link** adds its repository, which reopens on its default branch.
- **A folder that is gone** stays listed, since the app never looks at a listed folder
  until you choose it; choosing it says the folder is gone, and removes it.
- **Clear Menu** empties the list, for `metab` too.
  It also clears this app’s saved port preferences.
  Running `metab recent clear` in Terminal clears only the shared list.
  Neither command closes windows or clears the session the app restores at launch.
- **Port preferences** help the app reuse WebKit’s cache.
  The app saves a salted identifier for each folder or cached repository after its
  server starts, with the port and time, for up to 30 days.
  The file contains no paths or repository addresses.
  Launching the app with `METABROWSER_RECORD_RECENT=0` clears these preferences and
  prevents new entries in either record for that launch.
- **Only an open changes the order:** File > Open Folder…, Open URL…, Open Recent, a
  drop, Open With, a GitHub link, a folder chosen in the folder chooser or Switch
  Folder…, or `metab` in Terminal.
  Each open moves its folder to the top once, as it opens, even if its server then
  fails. The windows the app brings back at launch, and a server it restarts, leave the
  list as it was.
- **Only your opens are listed.** A `metab` that an agent, a test, or a tool runs has no
  terminal, so the folders it serves stay out of the list.
  A folder an agent shows you with `metab open` is listed, since the app cannot tell it
  from one you opened.
  A development build that `make macos-run` starts lists nothing it opens, since agents
  start the app that way for their checks.
- **The Dock icon’s menu** lists the same items while the app is running, as the app
  last read them; it reads them again each time the menu is opened, for the next time.

## The Last Session

The app saves its folder windows as you work and once more at quit: each window’s frame,
folder, and page. It keeps the file in its folder under `~/Library/Application Support`.

At the next launch the windows come back.
The servers start one at a time, the front window’s first.

- **From an earlier version:** a window that an earlier version saved with several
  folders in its tabs comes back as a window per folder.
  The folder it showed comes back at its frame and in front, and loads its page; each of
  the others loads its page when you bring its window forward.
- **Privacy prompts:** a folder in a location macOS protects (Desktop, Documents,
  Downloads, iCloud Drive and other cloud storage, another volume, or a folder holding
  one, such as your home folder) starts only when you bring its window forward, so a
  launch raises no prompt for a folder nobody is looking at.
- **A moved folder:** a saved folder that now leads somewhere else through a symbolic
  link waits until you bring its window forward, then opens where the link leads.
- **Folders in the background** come back in the background, and each starts its server
  when a window shows it.
  If no window was open, the one you looked at last opens in a window of its own.
- **The budget:** a launch rebuilds at most the front 20 windows and 50 pages, a folder
  in the background counting as one.
- **Turning it off:** clear **Settings > General** > “Reopen the last session’s folders
  when Metabrowser opens”.
  The session is still saved.

A restore brings back windows, frames, and pages, but not full screen, Spaces, minimized
windows, or each window’s Back and Forward history.

## Settings

**Metabrowser > Settings…** opens at the last selected tab, or **CLI Setup** on first
launch. Resize the window in either direction; changing tabs or loading a report keeps
the size you chose. Each pane scrolls when its contents need more room.
Path values stay on one line, with the middle shortened when necessary to retain the
filename. Select a path and use **Edit > Copy** to copy it without truncation, or hover
to read the full path.
Invisible characters are shown safely.

- **CLI Setup:** the unified three-part setup hub covering **(1) `metab` CLI** (required
  for the app: installed version alongside what this app recommends, `uv` detection,
  path, how it was found, copyable
  `uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'` command,
  watched tool directory, and update banners), **(2) GitHub CLI (`gh`)** (optional for
  local folders and local Git history; live status showing ready, missing, outdated, or
  signed out with copyable install, upgrade, or `gh auth login --hostname github.com`
  commands, alongside `git` and optional `fdu` tool paths), and **(3) Agent and Skill
  Setup** (optional: live status of the bundled Agent Skill with copyable
  `metab skill install --global` command and **Copy Instructions for Agent**). Click
  **Check Setup…** to open the full `metab doctor` report, **Refresh** (in either **CLI
  Setup** or **Plugins**) to re-scan for `metab`, Git, `gh`, `fdu`, and skill status,
  **Choose metab…** to select an executable (confirming with a neutral notice for a
  trusted binary and offering **Restart Open Folders** when open windows run a different
  version), and **Places looked** to list every location checked.
  After installing `fdu`, check its path here and choose **File > Restart Server** in
  each open folder where you want to use Code Analysis.
- **General:** everyday window and link preferences under **Windows & Links**: **Reopen
  the last session’s folders when Metabrowser opens**
  ([The Last Session](#the-last-session)) and **External URL clicks open as preview
  popover** ([Windows](#windows)).
- **Folders:** the local directories Metabrowser uses (**Plugins**, the built-in plugins
  folder for the selected `metab`; **Cache**, `~/.cache/metabrowser`; and **Logs**,
  `~/Library/Logs/Metabrowser`), each with an **Open** button to browse it in
  Metabrowser, plus a note pointing to the Metabrowser CLI (`metab`) or a coding agent
  for cache management.
  The app offers Finder when it cannot serve a folder, including when the CLI is
  unavailable or the folder window’s server fails to start.
- **Plugins:** the plugins a new server started with the selected `metab` discovers,
  each with its name, ID, version, source, availability status (marking disabled plugins
  with their summary and a copyable install or update command when available), and the
  plugins it requires, then any discovery errors.
  The app runs [the CLI’s plugin inventory](plugin-sdk-reference.md#inspecting-plugins)
  with the same environment it uses to start its servers, and reuses the result across
  **Folders** and **Plugins** until **Refresh**, so the list is the inventory
  `metab plugins list` reports for that `metab` installation.
  **Open Built-in Plugins Folder** opens its installed plugin directory in Metabrowser.
- **Check Setup:** the [setup report](#checking-the-setup), matching **Help > Check
  Setup…**.
- **Updates:** *(macOS app release paired with `metab` 0.22.0 or later)* the same view
  opened by **Metabrowser > Check for Updates…**, right below **Settings…** (`⌘,`) in
  the app menu. Opening **Updates** directly uses the cached `metab updates --json`
  result when available; choosing **Check for Updates…** or clicking **Check Again**
  runs a fresh `metab updates --json --refresh` check against the latest releases and
  this app’s recommended CLI minimum.
  Native app updates appear first with an **Open metabrowser.dev** button and plain
  quit-and-replace steps, and CLI updates link directly to **Open CLI Setup**.

**Metabrowser > About Metabrowser** shows the native app build, the connected `metab`
CLI version when available, and links to the
[Metabrowser GitHub repository](https://github.com/jlevy/metabrowser).

## Choosing a metab

At first launch, and again on Refresh in Settings > CLI Setup or Plugins, the app looks
for `metab` in several places, among them the one it used last, `METABROWSER_METAB`, and
where uv and Homebrew install commands; Places looked lists them in the order tried.
Your login shell’s `PATH` comes last: the login shell runs only when the other places
miss `metab`, `git`, or `gh`, and it runs your shell’s startup files in the app’s name,
which can take seconds.

- **The version:** see the [current requirement](guide-installation.md#release-status).
  The app verifies each candidate’s version and prompts you to update an older
  installation.
- **Trust:** the app runs a `metab` it found only if no other account can change it.
  A standard Homebrew prefix, writable by the `admin` group, fails that rule.
  **Settings > CLI Setup** lists each file the app skips and explains why.
- **Choose metab…** runs the file you pick even so, such as a source checkout’s
  `.venv/bin/metab`. `open --env METABROWSER_METAB=/path/to/metab -a Metabrowser`
  instead names a `metab` for the search to try, under the same trust rule.
- **When it applies:** folders opened afterwards use the new choice; already-open
  folders keep their previous version until you click **Restart Open Folders** in
  **Settings > CLI Setup** or choose **File > Restart Server**.
- **Updates:** when the `metab` executable updates while folders are open, the app
  checks the new version and offers **Restart Folder** (for one open folder) or
  **Restart Folders** (for multiple), with **Later** to defer.
  Restarting reloads each open window’s page on the updated CLI.

## Checking the Setup

**Help > Check Setup…** (also reachable from **Settings > CLI Setup**, failure screens,
and the Welcome prompt) runs `metab doctor --json` with the executable and tools the app
uses for its servers.
The tab shows the selected `metab` path, version, and command, inspecting all three
setup parts (`metab`, Git and `gh`, and the Agent Skill) alongside optional tools.
Use the results to see which capabilities are available, which need attention, and what
to do next. The report preserves `metab doctor`’s structured remedy for each check,
including a link to [GitHub Releases](https://github.com/jlevy/metabrowser/releases)
when the running app is older than the selected `metab` requires and links to the
[installation guide](guide-installation.md) for CLI setup.
**Run Doctor Again** re-resolves tool paths and repeats the checks after a fix or a CLI
change, so a newly installed or upgraded `gh` is detected immediately without restarting
the app.

If you want help from an agent, use **Copy Report** and include the action that failed.
The report identifies the app and `metab` CLI and shows the command and results.
A shell outside the app can select different tools or configuration.
Review the report for private paths or account names before you share it.
If the command fails to return a report, the tab shows the reason and available process
output. Without a selected CLI, **Copy Report** includes discovery results.
[Diagnose Your Setup](guide-installation.md#diagnose-your-setup) gives the CLI workflow.

## What the App Shows Without a Usable metab

At launch, Metabrowser checks your local `metab` installation and runs a non-blocking
background update check (`metab updates --json`, respecting cache settings and
`METABROWSER_OFFLINE=1`):

- **First launch of a new app version (everything current):** Metabrowser opens a brief
  **Welcome to Metabrowser `<version>`** window confirming that both the app and `metab`
  are up to date (or ready to use when offline), pointing to **Settings > CLI Setup
  (`⌘,`)** for the three-part setup (`metab`, optional `gh`, and the Agent Skill) and
  **Check Setup…** (`metab doctor`) for diagnostics, and listing links to the website
  and documentation (**Help** menu).
  Subsequent launches open your folders quietly with no interruption.
- **When setup or an update is needed:** Whether on first launch or a later launch,
  Metabrowser shows a non-modal prompt with a situation-specific headline (missing
  `metab`, outdated `metab`, unreadable `metab`, untrusted location, or a newer
  `Metabrowser.app` release) and prioritized paragraphs: native app updates appear first
  with an **Open metabrowser.dev** button and quit-and-replace guidance, followed by CLI
  setup or update guidance with **Open CLI Setup** and **Check Setup…** buttons (or
  **Not Now** to dismiss).

Click **Open CLI Setup** to open **Settings > CLI Setup**, which shows all three setup
parts (`metab`, optional `gh`, and the Agent Skill), detects whether `uv` is already
installed, explains why discovery skipped or rejected any candidates it found, provides
the copyable `uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'`
command, and offers **Copy Instructions for Agent** to copy self-contained setup and
verification instructions for a coding agent.
After installing or updating `metab`, click **Refresh** or use **Choose metab…** to
select your installation.

Because the startup prompt is non-modal, the app keeps watching while you install or
update `metab`: as soon as a usable `metab` appears, the prompt closes automatically and
the app restores your session or opens the folders waiting to start.
It only runs uv to locate the tool directory, using an executable that passes its trust
check.

## Moving the App to Applications

A copy opened from a disk image or from a temporary download location stops working once
the disk image is ejected and cannot receive targets from `metab open`. At launch such a
copy shows “Move Metabrowser to Applications”: drag **Metabrowser.app** to
**Applications** in Finder, quit the temporary copy, and open it from **Applications**.
Its first button opens the Applications folder and, for a disk image, also shows the app
on the image; Continue goes on, and “Don’t remind me” stops the notice.
The app moves nothing itself.

## Updating and Uninstalling

- **Updating `Metabrowser.app`:** Choose **Metabrowser > Check for Updates…** (or run
  `metab updates` with `metab` 0.22.0 or later, or check
  [GitHub Releases](https://github.com/jlevy/metabrowser/releases) directly) to check
  for newer releases. Download the latest signed disk image from
  [metabrowser.dev](https://metabrowser.dev) or
  [GitHub Releases](https://github.com/jlevy/metabrowser/releases), **quit Metabrowser
  (`⌘Q`) first**, drag **Metabrowser.app** to **Applications** and choose **Replace**,
  then reopen it. Signed upgrades preserve your settings, saved session, and folder
  permissions. See [Update the macOS App](guide-installation.md#update-the-macos-app).
- **Uninstalling:** If you want to remove saved GitHub popover website data, run
  **Metabrowser > Clear Website Data…** while the app is still open, then quit
  Metabrowser (`⌘Q`), move `/Applications/Metabrowser.app` to the Trash, and follow the
  remaining cleanup steps in [Uninstall](guide-installation.md#uninstall).

## Known Limitations

- The View on GitHub popover cannot be resized: it takes most of the window each time it
  opens, so a larger window gives a larger popover.
- Text typed in the View on GitHub popover and not sent is lost when its window or its
  folder closes, when its window switches to another folder while another window shows
  this one, or when its folder, open in the background, gives up its page to save
  memory.
- A server may restart on a different port.
  Another folder can use a previous port once its server stops.
- Open on a pinned revision or a GitHub repository opens a read-only copy: to change the
  file, open it from a folder on your Mac.
- The app does not pass the cache’s location variables (`XDG_CACHE_HOME`,
  `METABROWSER_CACHE_DIR`) or `XDG_CONFIG_HOME` to its servers, so they always use the
  default cache. It does pass on a `METABROWSER_CONFIG_DIR` it was launched with, as in
  `open --env METABROWSER_CONFIG_DIR=/path/to/config -a Metabrowser`, so that launch
  keeps its recent targets and `config.yml` there.
  Launched from Finder or the Dock, it uses the default configuration directory, unless
  launchd’s own environment sets one (`launchctl setenv`); a terminal’s `export` does
  not reach it. A `metab` in Terminal that `METABROWSER_CONFIG_DIR` or `XDG_CONFIG_HOME`
  points elsewhere keeps recent targets of its own, which File > Open Recent does not
  show.
- A repository that another `metab`, in Terminal say, is cloning at the same moment does
  not open until that clone ends: the window’s start is given up on meanwhile, and Retry
  then opens it from the cache.
  A repository opened while another repository’s first clone runs starts once that clone
  ends, and so do a link into a repository that is already open and File > Restart
  Server in one of its windows: its other windows keep working meanwhile, and the window
  the link brought forward, or the one you chose Restart Server in, says it waits.
- A folder opens as the folder named, even inside a Git repository, and File > Open URL…
  opens the repository’s mirror without offering a checkout of it that you have open.
  Opening the repository’s root instead, and that offer, are planned in
  [Open Modes](project/architecture/arch-open-modes.md#the-file-menu).
- There is no automatic in-place updater (check for updates with **Metabrowser > Check
  for Updates…** or `metab updates`, then quit and replace the app in Applications) and
  no URL scheme, and an agent can hand the app a target with
  [`metab open`](#opening-from-a-terminal-or-an-agent) but cannot yet learn which window
  shows it or move a page that is already open; the
  [native macOS app plan](project/specs/active/plan-2026-11-10-native-macos-app.md) has
  what comes next.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
