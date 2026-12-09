import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from buildctl.buildctl import main
from buildctl.supervisor.git import GitManager, GitSafetyError
from buildctl.supervisor.lesson_files import LessonError, new_lesson, parse_lesson, read_lesson, write_lesson
from buildctl.supervisor.lesson_layout import project_short_name, read_project_lessons, validate_shared_repository
from buildctl.supervisor.lesson_scope import matching_lessons, phase_languages, project_languages
from buildctl.supervisor.trust import TrustStore
from tests.helpers import git, repository
from tests.test_kernel_trust import governed_repository

FIXTURE = Path(__file__).parent / "fixtures" / "lessons"
LESSON = FIXTURE / "L-4.md"


class LessonFilesTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.raw = LESSON.read_bytes()

    def parse(self, raw):
        return parse_lesson(LESSON, raw)

    def test_round_trip_preserves_bytes(self):
        original = self.raw.replace(b"\n", b"\r\n").rstrip(b"\r\n")
        target = self.root / LESSON.name
        write_lesson(target, self.parse(original))
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(read_lesson(target).raw, original)
        with self.assertRaises(FileExistsError):
            write_lesson(target, self.parse(self.raw))

    def test_missing_required_fields(self):
        for key in ("id", "title", "kind", "status", "applies_to", "languages", "paths", "roles",
                    "decided", "check", "evidence", "project", "phase", "ref"):
            with self.subTest(key=key):
                removed = [key.encode() + b":"]
                if key == "applies_to":
                    removed += [b"languages:", b"paths:", b"roles:"]
                if key == "evidence":
                    removed += [b"- project:", b"phase:", b"kind:", b"ref:"]
                lines = [line for line in self.raw.splitlines(keepends=True)
                         if not line.lstrip().startswith(tuple(removed))
                         or (key == "evidence" and line.startswith(b"kind:"))]
                if key == "project":
                    lines = [line.replace(b"    phase:", b"  - phase:") for line in lines
                             if not line.startswith(b"  - project:")]
                with self.assertRaisesRegex(LessonError, f"missing required field {key}"):
                    self.parse(b"".join(lines))
        with self.assertRaisesRegex(LessonError, "missing required field kind"):
            self.parse(self.raw.replace(b"    kind: regression\n", b""))

    def test_missing_evidence_refuses_empty_list(self):
        start = self.raw.index(b"evidence:")
        stop = self.raw.index(b"check:")
        with self.assertRaisesRegex(LessonError, "evidence must contain"):
            self.parse(self.raw[:start] + b"evidence: []\n" + self.raw[stop:])

    def test_practice_needs_operator_and_date(self):
        start = self.raw.index(b"evidence:")
        stop = self.raw.index(b"check:")
        practice = (self.raw[:start] + self.raw[stop:]).replace(b"kind: lesson", b"kind: practice")
        with self.assertRaisesRegex(LessonError, "missing required field decided_by"):
            self.parse(practice)
        accepted = practice.replace(b"decided:", b"decided_by: Example Operator\ndecided:")
        self.assertEqual(self.parse(accepted).decided_by, "Example Operator")
        with self.assertRaisesRegex(LessonError, "decided must be a date"):
            self.parse(accepted.replace(b"2026-12-06", b"2026-02-30"))
        created = new_lesson(
            LESSON, id="L-4", title="Title", kind="practice", status="active", decided="2026-12-06",
            check="Check this", languages=("any",), paths=("docs/[a,b].md",), roles=("reviewer",),
            body="The house rule.", decided_by="Example Operator",
        )
        self.assertEqual(created.paths, ("docs/[a,b].md",))

    def test_outside_subset_names_file_and_line(self):
        with self.assertRaisesRegex(LessonError, r"L-4\.md:2: line outside"):
            self.parse(self.raw.replace(b"id: L-4", b"# heading"))
        with self.assertRaisesRegex(LessonError, r"L-4\.md:8: invalid list for paths"):
            self.parse(self.raw.replace(b'["buildctl/"]', b"[buildctl/]]"))

    def test_bad_role_is_refused(self):
        with self.assertRaisesRegex(LessonError, "unknown role arbiter"):
            self.parse(self.raw.replace(b"implementer", b"arbiter"))

    def test_widen_paths_tools_or_checks_is_refused(self):
        for key in ("allowed_paths", "tools", "commands", "skipped_checks"):
            with self.subTest(key=key), self.assertRaisesRegex(LessonError, f"L-4.md:.*unknown field {key}"):
                self.parse(self.raw.replace(b"id: L-4", f"id: L-4\n{key}: any".encode()))

    def test_languages_from_phase_and_project(self):
        (self.root / "view.tsx").touch()
        (self.root / "query.SQL").touch()
        (self.root / "no-extension").touch()
        (self.root / ".git").mkdir()
        (self.root / ".git" / "hook.py").touch()
        self.assertEqual(project_languages(self.root), {"typescript", "sql"})
        self.assertEqual(phase_languages(("*.py", "src/**/*.go", "folder.rs/"), ("a.js", "notes.md")),
                         {"python", "go", "javascript", "markdown"})

    def test_matching_checks_role_language_path_and_status(self):
        lesson = self.parse(self.raw)
        retired = self.parse(self.raw.replace(b"status: active", b"status: retired"))
        self.assertEqual(matching_lessons((lesson, retired), "reviewer", {"python"}, ["buildctl/a.py"]), (lesson,))
        for role, language, path in (("discover", "python", "buildctl/a.py"),
                                     ("reviewer", "go", "buildctl/a.py"),
                                     ("reviewer", "python", "elsewhere/a.py")):
            self.assertFalse(matching_lessons((lesson,), role, {language}, [path]))
        wildcard = read_lesson(FIXTURE / "L-5.md")
        self.assertEqual(matching_lessons((wildcard,), "reviewer", (), ()), (wildcard,))

    def test_list_and_show_are_read_only_and_report_bad_folders(self):
        for args, phrase in ((["list"], "L-4"), (["show", "L-4"], "Reviewer check:")):
            for folder, code, expected in ((FIXTURE, 0, phrase),
                                           (FIXTURE.with_name("lessons-widening"), 2, "allowed_paths"),
                                           (self.root / "missing", 2, "folder does not exist")):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(main(["lessons", *args, "--repo", str(folder)]), code)
                self.assertIn(expected, (out if code == 0 else err).getvalue())
                self.assertNotIn("Traceback", err.getvalue())
        (self.root / "other").mkdir()
        with self.assertRaisesRegex(LessonError, "other"):
            read_project_lessons(self.root)

    def test_shared_ids_retirements_and_duplicates(self):
        (self.root / LESSON.name).write_bytes(self.raw)
        shared = self.root / "shared"
        shared.mkdir()
        shared_id = "S-sample-4"
        shared_file = shared / f"{shared_id}.md"
        shared_file.write_bytes(self.raw.replace(b"id: L-4", f"id: {shared_id}".encode()))
        self.assertEqual([item.id for item in read_project_lessons(self.root)], ["L-4", shared_id])
        retired = self.root / "retired"
        retired.mkdir()
        (retired / f"{shared_id}.json").write_text(json.dumps({"id": shared_id, "reason": "Retired in this project."}))
        self.assertEqual([item.id for item in read_project_lessons(self.root)], ["L-4"])
        shared_file.write_bytes(self.raw)
        with self.assertRaisesRegex(LessonError, "duplicate lesson id L-4"):
            read_project_lessons(self.root)

    def test_shared_layout_and_duplicate_project_names(self):
        self.assertEqual(project_short_name({}, "example.org/team/Sample.git"), "sample")
        folder = self.root / "lessons"
        folder.mkdir()
        (folder / "S-sample-4.md").write_bytes(self.raw.replace(b"id: L-4", b"id: S-sample-4"))
        registry = self.root / "projects.json"
        first = {"id": "example.org/team/sample", "name": "sample", "fetch": "../sample", "label": "Sample"}
        registry.write_text(json.dumps([first]))
        lessons, projects = validate_shared_repository(self.root)
        self.assertEqual(lessons[0].id, "S-sample-4")
        self.assertEqual(projects, (first,))
        registry.write_text(json.dumps([first, {**first, "id": "example.org/other/sample"}]))
        with self.assertRaisesRegex(LessonError, "duplicate project name sample"):
            validate_shared_repository(self.root)

    def test_trust_pins_root_lessons_and_shared_copy_byte_for_byte(self):
        root, _ = governed_repository(self.root)
        folder = root / "lessons" / "shared"
        folder.mkdir(parents=True)
        path = folder / "S-sample-4.md"
        raw = self.raw.replace(b"id: L-4", b"id: S-sample-4").replace(b"\n", b"\r\n")
        path.write_bytes(raw)
        git(root, "add", "lessons")
        git(root, "commit", "-qm", "Add project lessons")
        sha = git(root, "rev-parse", "HEAD")
        store = TrustStore(root, self.root / "control")
        anchor = store.initialize(sha, sha)
        self.assertEqual(anchor["manifest"]["lessons/shared/S-sample-4.md"], hashlib.sha256(raw).hexdigest())
        self.assertEqual((store.snapshot / "lessons/shared/S-sample-4.md").read_bytes(), raw)

    def test_phase_write_to_root_lessons_is_refused(self):
        directory, root = repository()
        self.addCleanup(directory.cleanup)
        manager = GitManager(root, {})
        workspace = manager.create_isolated_clone(manager.current_sha(), self.root / "phase")
        before = manager.manifest(workspace)
        fixture = workspace / "tests" / "fixtures" / "lessons"
        fixture.mkdir(parents=True)
        (fixture / LESSON.name).write_bytes(self.raw)
        delta = manager.attributed_delta(workspace, before, ("tests/", "lessons/"))
        self.assertEqual(delta.added_or_modified, ("tests/fixtures/lessons/L-4.md",))
        (workspace / "lessons").mkdir()
        (workspace / "lessons" / LESSON.name).write_bytes(self.raw)
        with self.assertRaisesRegex(GitSafetyError, "governance path: lessons/L-4.md"):
            manager.attributed_delta(workspace, before, ("tests/", "lessons/"))
