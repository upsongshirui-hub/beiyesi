"""Launcher regression checks use isolated files and never start or stop a server."""
import ast
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

SPEC = importlib.util.spec_from_file_location("platform_launcher", Path(__file__).parents[1] / "start_platform.py")
launcher = importlib.util.module_from_spec(SPEC)
# Importing the launcher reads backend/.env. Restore the caller environment so
# collecting these tests cannot enable real providers in unrelated unit tests.
with patch.dict(os.environ):
    SPEC.loader.exec_module(launcher)


class LauncherTests(unittest.TestCase):
    @contextmanager
    def isolated_runtime_tree(self, prefix):
        with tempfile.TemporaryDirectory(prefix=prefix, dir=os.environ.get("JINKE_VERIFY_SCRATCH")) as folder:
            base = Path(folder).resolve()
            backend = base / "backend"
            env_file = backend / ".env"
            try:
                (backend / "app").mkdir(parents=True)
                (backend / "app/config.py").write_text("# synthetic application configuration\n", encoding="utf-8")
                env_file.write_text("DEEPSEEK_API_KEY=fixture-only\n", encoding="utf-8")
                entry = base / "tools/start_platform.py"
                entry.parent.mkdir()
                entry.write_text("# synthetic launcher source\n", encoding="utf-8")
                yield {"ROOT": base, "BACKEND": backend, "STATE": base / "state", "__file__": str(entry)}
            finally:
                # Linux's rmtree may use a relative '.env' with dir_fd; the guard
                # cannot identify that as our scratch file. Remove it by absolute path.
                env_file.unlink(missing_ok=True)

    def test_dependency_plan_uses_actual_package_metadata_and_installation_path(self):
        with tempfile.TemporaryDirectory(prefix="jinke-launcher-") as folder:
            base = Path(folder)
            backend = base / "backend"
            backend.mkdir()
            (backend / "requirements-lock.txt").write_text("", encoding="utf-8")
            (backend / "pyproject.toml").write_text('[project]\nname = "zhixu-backend"\n', encoding="utf-8")
            distribution = Mock()
            distribution.metadata = {"Name": "Zhixu_Backend"}
            distribution.read_text.return_value = json.dumps({"url": backend.as_uri(), "dir_info": {"editable": True}})
            with patch.object(launcher, "ROOT", base), patch.object(launcher, "BACKEND", backend), \
                    patch.object(launcher, "read_json", return_value={}), \
                    patch.object(launcher.importlib.metadata, "distributions", return_value=[distribution]):
                self.assertEqual(launcher.dependency_plan()[1:], (False, False))
                distribution.read_text.return_value = json.dumps({"url": (base / "other").as_uri(), "dir_info": {"editable": True}})
                self.assertEqual(launcher.dependency_plan()[1:], (False, True))

    def test_windows_browser_opens_the_verified_local_url_in_a_visible_window(self):
        with tempfile.TemporaryDirectory(prefix="jinke-browser-") as folder:
            browser = Path(folder) / "Microsoft/Edge/Application/msedge.exe"
            browser.parent.mkdir(parents=True)
            browser.touch()
            # Simulate the launcher branch without changing pathlib's host OS.
            windows = SimpleNamespace(name="nt", environ={"ProgramFiles(x86)": folder})
            url = "http://127.0.0.1:8000/login"
            with patch.object(launcher, "os", windows), \
                    patch.object(launcher.subprocess, "Popen") as popen, \
                    patch.object(launcher.webbrowser, "open") as default_browser:
                self.assertTrue(launcher.open_platform_browser(url))
                popen.assert_called_once_with([str(browser), "--new-window", url], close_fds=True)
                default_browser.assert_not_called()

    def test_browser_launch_failure_keeps_the_running_service_available(self):
        with patch.object(launcher.Path, "is_file", return_value=False), \
                patch.object(launcher.webbrowser, "open", side_effect=OSError("association failed")), \
                patch("builtins.print") as output:
            launcher.show_url(8123, False)
            self.assertTrue(any("浏览器未能自动打开" in str(call) for call in output.call_args_list))

    def test_direct_start_uses_the_same_database_and_defaults_as_double_click(self):
        expected = {"DATABASE_URL": "sqlite:///./backend/data/jinke.db",
                    "ALLOWED_ORIGINS": "http://127.0.0.1:8000,http://localhost:8000",
                    "SMS_MODE": "development"}
        with self.isolated_runtime_tree("jinke-runtime-defaults-") as paths:
            with patch.multiple(launcher, **paths):
                with patch.dict(os.environ, {}, clear=True):
                    launcher.configure_runtime_defaults(8000)
                    direct = launcher.runtime_digest()
                    for key, value in expected.items():
                        self.assertEqual(os.environ[key], value)
                with patch.dict(os.environ, expected, clear=True):
                    launcher.configure_runtime_defaults(8000)
                    self.assertEqual(launcher.runtime_digest(), direct)
                self.assertTrue((paths["STATE"] / "fingerprints.json").is_file())

    def test_runtime_defaults_respect_explicit_configuration_and_selected_port(self):
        with patch.dict(os.environ, {"DATABASE_URL": "sqlite:///custom.db", "SMS_MODE": "disabled"}, clear=True):
            launcher.configure_runtime_defaults(8123)
            self.assertEqual(os.environ["DATABASE_URL"], "sqlite:///custom.db")
            self.assertEqual(os.environ["SMS_MODE"], "disabled")
            self.assertEqual(os.environ["ALLOWED_ORIGINS"], "http://127.0.0.1:8123,http://localhost:8123")

    def test_manifest_detects_deleted_renamed_and_changed_sources_even_with_old_timestamps(self):
        with tempfile.TemporaryDirectory(prefix="jinke-launcher-") as folder:
            base = Path(folder)
            source = base / "中文助教.tsx"
            source.write_text("first", encoding="utf-8")
            timestamp = source.stat().st_mtime
            original = launcher.fingerprint(base, [base])
            source.write_text("second", encoding="utf-8")
            os.utime(source, (timestamp, timestamp))
            self.assertNotEqual(original, launcher.fingerprint(base, [base]))
            renamed = source.with_name("新的中文助教.tsx")
            before_rename = launcher.fingerprint(base, [base])
            source.rename(renamed)
            self.assertNotEqual(before_rename, launcher.fingerprint(base, [base]))
            before_delete = launcher.fingerprint(base, [base])
            renamed.unlink()
            self.assertNotEqual(before_delete, launcher.fingerprint(base, [base]))

    def test_frontend_manifest_validates_output_and_reuses_installed_dependencies(self):
        with tempfile.TemporaryDirectory(prefix="jinke-launcher-") as folder:
            base = Path(folder)
            frontend = base / "qianduan"
            state = base / "state"
            for name in ("yuanma", "dist/assets", "node_modules/typescript/bin", "node_modules/vite/bin", "node_modules/.pnpm"):
                (frontend / name).mkdir(parents=True, exist_ok=True)
            for name, content in {"yuanma/助教.tsx": "avatar", "dist/rukou.html": "page", "dist/assets/entry.js": "bundle",
                                  "node_modules/typescript/bin/tsc": "tool", "node_modules/vite/bin/vite.js": "tool",
                                  "package.json": "{}", "pnpm-lock.yaml": "lock", "node_modules/.pnpm/lock.yaml": "lock"}.items():
                (frontend / name).write_text(content, encoding="utf-8")
            with patch.object(launcher, "FRONTEND", frontend), patch.object(launcher, "STATE", state):
                sources, dependencies, install, build = launcher.frontend_plan()
                self.assertFalse(install)
                self.assertTrue(build)
                launcher.save_json(state / "student-build.json", {"sources": sources, "dependencies": dependencies,
                                                                  "publication": launcher.PUBLICATION_VERSION,
                                                                  "output": launcher.fingerprint(frontend, [frontend / "dist"])})
                self.assertEqual(launcher.frontend_plan()[2:], (False, False))
                (frontend / "dist/assets/entry.js").unlink()
                self.assertEqual(launcher.frontend_plan()[2:], (False, True))
                (frontend / "dist/assets/entry.js").write_text("bundle", encoding="utf-8")
                (frontend / "yuanma/助教.tsx").unlink()
                self.assertEqual(launcher.frontend_plan()[2:], (False, True))
                (frontend / "package.json").write_text('{"changed":true}', encoding="utf-8")
                self.assertEqual(launcher.frontend_plan()[2:], (True, True))

    def staged_app(self, base):
        stage = base / "stage"
        (stage / "assets").mkdir(parents=True)
        (stage / "rukou.html").write_text('<script type="module" src="/student/assets/entry-new.js"></script>', encoding="utf-8")
        (stage / "assets/entry-new.js").write_text('import("./course-new.js")', encoding="utf-8")
        (stage / "assets/course-new.js").write_text("new course", encoding="utf-8")
        launcher.save_json(stage / ".vite/manifest.json", {
            "rukou.html": {"file": "assets/entry-new.js", "isEntry": True, "dynamicImports": ["course"]},
            "course": {"file": "assets/course-new.js"},
        })
        return stage

    def test_publish_retains_old_lazy_chunks_and_only_switches_entry_after_all_new_assets_exist(self):
        with tempfile.TemporaryDirectory(prefix="jinke-publish-") as folder:
            base = Path(folder)
            stage = self.staged_app(base)
            live = base / "dist"
            (live / "assets").mkdir(parents=True)
            (live / "assets/course-old.js").write_text("open-tab course", encoding="utf-8")
            (live / "rukou.html").write_text("old entry", encoding="utf-8")
            original_replace = Path.replace
            def replace(source, target):
                if target == live / "rukou.html":
                    self.assertEqual((live / "rukou.html").read_text(), "old entry")
                    self.assertTrue((live / "assets/entry-new.js").is_file())
                    self.assertTrue((live / "assets/course-new.js").is_file())
                return original_replace(source, target)
            with patch.object(Path, "replace", replace):
                launcher.publish_student_build(stage, live)
            self.assertEqual((live / "assets/course-old.js").read_text(), "open-tab course")
            self.assertEqual((live / "rukou.html").read_bytes(), (stage / "rukou.html").read_bytes())

    def test_incomplete_lazy_graph_or_failed_publish_keeps_the_existing_entry(self):
        with tempfile.TemporaryDirectory(prefix="jinke-publish-") as folder:
            base = Path(folder)
            stage = self.staged_app(base)
            live = base / "dist"
            live.mkdir()
            (live / "rukou.html").write_text("old entry", encoding="utf-8")
            (stage / "assets/course-new.js").unlink()
            with self.assertRaisesRegex(RuntimeError, "构建不完整"):
                launcher.publish_student_build(stage, live)
            self.assertEqual((live / "rukou.html").read_text(), "old entry")
            self.assertFalse((live / "assets").exists())
            (stage / "assets/course-new.js").write_text("course", encoding="utf-8")
            with patch.object(launcher.shutil, "copyfile", side_effect=OSError("copy failed")):
                with self.assertRaises(OSError):
                    launcher.publish_student_build(stage, live)
            self.assertEqual((live / "rukou.html").read_text(), "old entry")
            self.assertFalse(list(live.rglob("*.tmp")))

    def test_failed_vite_build_uses_temporary_output_without_touching_live_dist(self):
        with tempfile.TemporaryDirectory(prefix="jinke-build-") as folder:
            base = Path(folder)
            (base / "user-cache").mkdir()
            (base / "dist").mkdir()
            (base / "dist/rukou.html").write_text("current page", encoding="utf-8")
            def fail_build(arguments, **kwargs):
                staging = Path(kwargs["env"]["JINKE_BUILD_DIR"])
                self.assertNotEqual(staging, base / "dist")
                self.assertTrue(staging.is_relative_to(base))
                build_temp = Path(kwargs["env"]["TEMP"])
                self.assertTrue(build_temp.is_relative_to(base / "user-cache"))
                self.assertFalse(build_temp.is_relative_to(staging))
                self.assertTrue(build_temp.is_dir())
                self.assertEqual(kwargs["env"]["TMP"], str(build_temp))
                self.assertIn(str(launcher.ROOT / "tools/esbuild_pipe.cjs"), arguments)
                self.assertIn("--manifest", arguments)
                raise launcher.subprocess.CalledProcessError(1, "vite")
            with patch.object(launcher, "FRONTEND", base), \
                    patch.object(launcher, "frontend_plan", return_value=("source", "deps", False, True)), \
                    patch.object(launcher, "student_build_temp_root", return_value=base / "user-cache"), \
                    patch.object(launcher, "run"), patch.object(launcher.shutil, "which", return_value="node"), \
                    patch.object(launcher.subprocess, "run", side_effect=fail_build), patch.object(launcher, "save_json") as save:
                with self.assertRaises(launcher.subprocess.CalledProcessError):
                    launcher.prepare_frontend(False)
                save.assert_not_called()
            self.assertEqual((base / "dist/rukou.html").read_text(), "current page")
            self.assertFalse(list(base.glob(".startup-build-*")))

    def test_esbuild_delete_failure_retries_once_in_a_new_user_cache(self):
        with tempfile.TemporaryDirectory(prefix="jinke-build-retry-") as folder:
            base = Path(folder)
            cache = base / "user-cache"
            cache.mkdir()
            scratch = []
            def build(arguments, **kwargs):
                scratch.append(kwargs["env"]["TEMP"])
                if len(scratch) == 1:
                    raise launcher.subprocess.CalledProcessError(
                        1, arguments, stderr="[vite:esbuild-transpile] remove esbuild-tmp: Access is denied.")
                return launcher.subprocess.CompletedProcess(arguments, 0, "built", "")
            with patch.object(launcher, "student_build_temp_root", return_value=cache), \
                    patch.object(launcher.subprocess, "run", side_effect=build), patch.object(launcher.time, "sleep"):
                launcher.run_student_build("node", base / "staging")
            self.assertEqual(len(set(scratch)), 2)
            self.assertTrue(all(Path(path).is_relative_to(cache) for path in scratch))

    def test_persistent_esbuild_delete_failure_is_bounded_and_described(self):
        with tempfile.TemporaryDirectory(prefix="jinke-build-retry-") as folder:
            cache = Path(folder)
            error = launcher.subprocess.CalledProcessError(
                1, "vite", stderr="[vite:esbuild-transpile] remove esbuild-tmp: Access is denied.")
            with patch.object(launcher, "student_build_temp_root", return_value=cache), \
                    patch.object(launcher.subprocess, "run", side_effect=error) as build, \
                    patch.object(launcher.time, "sleep"):
                with self.assertRaisesRegex(RuntimeError, "已换用独立构建缓存并重试一次"):
                    launcher.run_student_build("node", cache / "staging")
                self.assertEqual(build.call_count, 2)

    def test_build_cache_avoids_redirected_localappdata_and_inherited_temp(self):
        with tempfile.TemporaryDirectory(prefix="jinke-user-cache-") as folder:
            with patch.dict(os.environ, {"LOCALAPPDATA": "protected-packaged-app", "TEMP": "protected-project"}), \
                    patch.object(launcher, "STATE", Path(folder)):
                self.assertEqual(launcher.student_build_temp_root(), (Path(folder) / "build-cache").resolve())

    def test_valid_bundled_student_build_is_usable_without_node_modules(self):
        with tempfile.TemporaryDirectory(prefix="jinke-prebuilt-") as folder:
            base = Path(folder)
            frontend = self.staged_app(base)
            # Make a normal frontend tree from the validated staged output.
            (frontend / "dist").mkdir()
            for name in ("assets", ".vite", "rukou.html"):
                (frontend / name).replace(frontend / "dist" / name)
            (frontend / "yuanma").mkdir()
            (frontend / "yuanma/app.tsx").write_text("source", encoding="utf-8")
            (frontend / "package.json").write_text("{}", encoding="utf-8")
            (frontend / "pnpm-lock.yaml").write_text("lock", encoding="utf-8")
            with patch.object(launcher, "FRONTEND", frontend), patch.object(launcher, "STATE", base / "state"):
                sources, dependencies, _, _ = launcher.frontend_plan()
                launcher.save_json(frontend / launcher.PREBUILT_STAMP, {
                    "sources": sources, "dependencies": dependencies,
                    "publication": launcher.PUBLICATION_VERSION,
                    "output": launcher.fingerprint(frontend, [frontend / "dist"])})
                self.assertEqual(launcher.frontend_plan()[2:], (False, False))
                (frontend / "dist/assets/course-new.js").unlink()
                self.assertEqual(launcher.frontend_plan()[2:], (True, True))

    def test_protected_cleanup_is_best_effort_without_permission_reset_recursion(self):
        with tempfile.TemporaryDirectory(prefix="jinke-cleanup-") as folder:
            with patch.object(launcher.shutil, "rmtree") as cleanup:
                with launcher.build_workspace(Path(folder), "build-") as workspace:
                    self.assertTrue(workspace.is_relative_to(Path(folder).resolve()))
                cleanup.assert_called_once_with(workspace, ignore_errors=True)

    def test_runtime_rejects_other_project_pid_reuse_or_another_listener(self):
        identity = {"pid": 123, "created": 456, "executable": "python.exe"}
        record = {"root": str(launcher.ROOT), "identity": identity, "token": "owned"}
        with patch.object(launcher, "process_identity", return_value=identity):
            self.assertTrue(launcher.verified_runtime(record, {123}))
            self.assertFalse(launcher.verified_runtime({**record, "root": "another-project"}, {123}))
            self.assertFalse(launcher.verified_runtime(record, {124}))
            self.assertFalse(launcher.verified_runtime(record, {123, 124}))
            self.assertFalse(launcher.verified_runtime({**record, "token": ""}, {123}))
        with patch.object(launcher, "process_identity", return_value={**identity, "created": 789}):
            self.assertFalse(launcher.verified_runtime(record, {123}))

    def test_skip_build_never_accepts_stale_ai_tutor(self):
        with patch.object(launcher, "frontend_plan", return_value=("source", "dependency", False, True)):
            with self.assertRaisesRegex(RuntimeError, "不能跳过构建"):
                launcher.prepare_frontend(True)

    def test_editable_build_uses_isolation_for_a_fresh_or_outdated_build_backend(self):
        missing = launcher.importlib.metadata.PackageNotFoundError("setuptools")
        for version, expected in [(missing, []), ("68.2.2", []), ("69.0.0", ["--no-build-isolation"])]:
            def installed(name):
                if name == "setuptools":
                    if isinstance(version, Exception):
                        raise version
                    return version
                return "0.45.1"
            with self.subTest(version=str(version)), patch.object(launcher.importlib.metadata, "version", side_effect=installed):
                self.assertEqual(launcher.editable_build_flags(), expected)
        with patch.object(launcher.importlib.metadata, "version", side_effect=["69.0.0", missing]):
            self.assertEqual(launcher.editable_build_flags(), [])

    def test_every_platform_setting_and_ai_provider_environment_change_invalidates_runtime(self):
        config_tree = ast.parse((launcher.BACKEND / "app/config.py").read_text(encoding="utf-8"))
        settings_keys = {node.args[0].value for node in ast.walk(config_tree)
                         if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                         and node.func.attr == "getenv" and node.args and isinstance(node.args[0], ast.Constant)}
        keys = settings_keys | {"ZHIPU_API_KEY", "MOONSHOT_API_KEY", "ARK_API_KEY", "AI_ZHUJIAO_LLM_PROVIDERS",
                                "XFYUN_APP_ID", "TENCENTCLOUD_SECRET_KEY", "MODEL_READ_TIMEOUT_SECONDS"}
        with self.isolated_runtime_tree("jinke-runtime-environment-") as paths:
            with patch.multiple(launcher, **paths), patch.dict(os.environ, {}, clear=True):
                baseline = launcher.runtime_digest()
                for key in keys:
                    with self.subTest(key=key), patch.dict(os.environ, {key: "test-config-value"}):
                        self.assertNotEqual(baseline, launcher.runtime_digest())
                self.assertTrue((paths["STATE"] / "fingerprints.json").is_file())

    def test_shutdown_preserves_identity_until_worker_really_finishes(self):
        with tempfile.TemporaryDirectory(prefix="jinke-shutdown-") as folder:
            record, stop = Path(folder) / "runtime.json", Path(folder) / "restart.json"
            launcher.save_json(record, {"token": "owned"})
            launcher.save_json(stop, {"token": "owned"})
            server = SimpleNamespace(should_exit=False, force_exit=False)
            worker = Mock()
            worker.is_alive.side_effect = [True, True, False]
            def join(**_kwargs):
                self.assertTrue(record.exists(), "runtime identity must survive every wait")
                self.assertTrue(stop.exists())
            worker.join.side_effect = join
            launcher.shutdown_server(server, worker, record, stop, "owned")
            self.assertTrue(server.should_exit)
            self.assertTrue(server.force_exit)
            self.assertEqual(worker.join.call_count, 3)
            self.assertFalse(record.exists())
            self.assertFalse(stop.exists())

    def test_interrupted_shutdown_keeps_runtime_identity_for_the_live_worker(self):
        with tempfile.TemporaryDirectory(prefix="jinke-shutdown-") as folder:
            record, stop = Path(folder) / "runtime.json", Path(folder) / "restart.json"
            launcher.save_json(record, {"token": "owned"})
            worker = Mock()
            worker.is_alive.return_value = True
            worker.join.side_effect = [None, None, KeyboardInterrupt()]
            with self.assertRaises(KeyboardInterrupt):
                launcher.shutdown_server(SimpleNamespace(), worker, record, stop, "owned")
            self.assertEqual(launcher.read_json(record).get("token"), "owned")

    @unittest.skipUnless(os.name == "nt", "Windows process identity API")
    def test_windows_process_identity_is_stable_and_records_real_pid(self):
        identity = launcher.process_identity(os.getpid())
        self.assertEqual(identity["pid"], os.getpid())
        self.assertGreater(identity["created"], 0)
        self.assertTrue(identity["executable"].endswith("python.exe"))
        self.assertEqual(identity, launcher.process_identity(os.getpid()))


if __name__ == "__main__":
    unittest.main()
