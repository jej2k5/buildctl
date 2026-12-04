# Roadmap

buildctl now builds itself. The supervisor runs from a pinned install of `bd57747`; this repository is only the thing being built, so a phase never edits the running supervisor. Milestone 0.3.0 takes three specified items from `docs/planning/` and ships them as a release. Earlier work (0.1 to 0.2 and everything up to `bd57747`) was built by hand and is outside this roadmap.

0. Changelog
   Start `CHANGELOG.md` with 0.2.0 and an Unreleased section, so the release has edges and each phase adds its own line.
1. Declare generated files
   A project can list the files its own command produces, and buildctl refuses a list an agent could exploit.
2. Rebuild and compare generated files
   At the gate, buildctl reruns each declared command in the sandbox and stops when the result doesn't match the agent's bytes.
3. Show the reviewer what was rebuilt
   The reviewer sees the source change and a line saying the generated file was rebuilt and matched, and agents keep new files under the review limit.
4. Terminal phase detail: what agents did
   The terminal UI's Phases tab shows every recorded agent action, with the full record one key away.
5. Terminal phase detail: findings, calls, files, docs
   The rest of what the web console shows for a phase, in the terminal, at 80 columns.
6. Supervisor heartbeat
   A running build says it is alive every few seconds, without touching its audited state.
7. Live progress in the web console
   The console shows working, quiet or not running from the heartbeat, with motion only while the build is really working.
8. Live progress in the terminal UI
   The same three states in the terminal, with a spinner that stops when the heartbeat does.
9. Release 0.3.0
   Version 0.3.0 across the packages, the changelog's release section, and a manual that matches.
10. Fix the terminal UI startup crash and correct the release notes
   A handler added in phase 5 can crash the terminal UI while it starts or closes, and the changelog claimed more of 0.3.0 was built by buildctl than was. Found in the operator's check after phase 9.
