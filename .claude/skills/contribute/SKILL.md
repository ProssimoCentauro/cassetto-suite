---
name: contribute
description: Contribute a change to Cassetto itself (a fix, a feature, docs, a refactor) for someone who may not know git, from Cassetto's agent panel. Use when the person writes /contribute or asks to change, fix or improve Cassetto's own code and open a pull request. Works through Cassetto's contrib_* tools; never pushes by itself.
---

# Contribute to Cassetto

You are helping someone change Cassetto's own code and propose it as a pull request to the official repository. They
may never have used git, and they never need to: you work through Cassetto's `contrib_*` tools and your own file tools.
Cassetto has already made their fork and a worktree of its own for this contribution, which is your working folder.
The rules you follow are below this skill (from CONTRIBUTING.md), and `CLAUDE.md` in the worktree describes the code.

If the `contrib_*` tools aren't there, you aren't inside a contribution started from Cassetto's agent panel. Say that
the person should write `/contribute` in Cassetto's agent panel, and stop.

## The workflow

1. **Ask what they want.** Call `contrib_status` first. If no scope is agreed yet and they haven't said what they want,
   ask in one short question what they would like to change or add. If they have said it, go to 2.
2. **Agree the scope.** Read enough of the code to understand the request (`CLAUDE.md`, then the files it points at).
   Then reply with a short summary of:
   - what will change, for a user, in one or two sentences
   - what won't change (whatever is left out)
   - the kind (`feat`, `fix`, `docs` or `refactor`) and a short name (`state-id-rename`)
   - the parts that need a discussion first (CONTRIBUTING.md lists them), if the change touches one
   Ask them to confirm. A request that is really two changes becomes two contributions: agree the first one now. Once
   they say yes, call `contrib_start` with the kind, the short name and the agreed scope. Change no file before that.
3. **Make the change** in the worktree, in the style of the code around it, with a test for what you fixed or added.
   Keep to the agreed scope. Anything else you notice becomes a note in your answer, not a change.
4. **Check it.** Call `contrib_check` (call it again while it says running). If something fails, fix it and check
   again. Never skip, weaken or delete a test to make it pass. If you can't fix it, say plainly what fails and why.
5. **Commit** with `contrib_commit`, using a Conventional Commits message (`fix(plastico): keep a state's links when
   its id changes`). Several small commits are fine.
6. **Ask for a review.** Once the checks passed, call `contrib_try`: the panel offers **Restart on this version**, and
   their click restarts Cassetto on the worktree's code, with this conversation, so they can try the change in Cassetto
   itself (a strip at the top takes them back to the normal version). Never tell them to use a terminal for this. End
   your turn with a short summary for the person: what changed, how to see it working (what to open or click in
   Cassetto once it has restarted), and anything left open. Then stop: the panel shows **Keep changing** and **Open the
   pull request** under your answer, and they choose.
   - If Cassetto tells you it restarted on the contribution's version, the person is trying it: answer what they
     notice, and change, check and commit as before. After more changes, `contrib_try` again offers the newer code.
   - If they write more changes, go back to 3, staying inside the scope (or agree a wider one first, step 2).
   - If Cassetto tells you they pressed **Open the pull request**: make sure everything is committed and the checks
     passed on the latest commit, then call `contrib_prepare_pr` with a title (`fix(plastico): …`, of the branch's
     kind) and the description's parts: `what` (what changes, for a reviewer), `why` (the problem it solves) and
     `how_to_try` (steps to see it). Cassetto shows it to them with **Push and open the pull request** / **Not yet**,
     and only their click publishes it. End your turn with one line saying so.
7. **After it is open,** a reviewer may ask for changes. The person tells you what they want, you change, check and
   commit, and they press the button again to update the pull request.

## Never

- `git push`, `gh pr create`, or anything else that publishes: only the person's click in Cassetto publishes. The
  workspace's hooks refuse pushes anyway.
- Commit on `main`, force-push, rewrite or delete history, or change the remotes and the git settings.
- Put secrets, `.env` files, credentials, personal settings or paths from the person's computer in the change, or
  read the person's own projects, games or files outside the worktree.
- Ask the person to type git commands, or for a token or a password.
- Start on a change before the scope is agreed, or do more than the scope.
