from __future__ import annotations

from ._imports import *
import hashlib
import os
import shutil
import uuid


class UpdaterLaunchMixin:
    def _updater_request_path(self) -> Path:
        return app_data_dir() / UPDATE_REQUEST_FILE_NAME

    def _find_updater_executable(self) -> Path | None:
        candidates: list[Path] = []
        try:
            candidates.append(Path(sys.executable).resolve().parent / APP_UPDATER_EXE_NAME)
        except Exception:
            pass
        try:
            candidates.append(Path.cwd() / APP_UPDATER_EXE_NAME)
        except Exception:
            pass
        try:
            candidates.append(Path(__file__).resolve().parents[2] / APP_UPDATER_EXE_NAME)
        except Exception:
            pass
        for path in candidates:
            if path.exists() and path.is_file():
                return path
        return None

    def _write_updater_request(self, manifest) -> Path:
        request_path = self._updater_request_path()
        request_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "approved": True,
            "approved_at": datetime.now().isoformat(timespec="seconds"),
            "app_name": APP_NAME,
            "current_version": APP_VERSION,
            "target_version": manifest.version,
            "version_name": manifest.version_name,
            "release_url": manifest.release_url,
            "download_url": manifest.download_url,
            "sha256": manifest.sha256,
            "release_notes": manifest.release_notes,
            "force": manifest.force,
            "product_id": manifest.product_id,
            "channel": manifest.channel,
            "security_profile": manifest.security_profile,
            "update_policy": manifest.update_policy or APP_RUNTIME_POLICY,
            "updater": APP_UPDATER_EXE_NAME,
            "installed_exe_path": (
                str(Path(sys.executable).resolve())
                if Path(sys.executable).name.lower() == "sunrise_pdf_editor.exe"
                else ""
            ),
        }
        # Publish a complete approved request only after fsync.  A partial
        # request must never be consumed by the standalone updater.
        import os
        import tempfile
        temporary = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(request_path.parent),
                                             prefix=".update_request_", suffix=".tmp", delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, request_path)
            return request_path
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def _stage_updater_outside_installation(self, updater_path: Path) -> Path:
        """Run the signed onefile updater outside {app}, which Inno upgrades.

        Do not execute an updater from a path that the installer will overwrite.
        Copy the exact EXE bytes, compare hashes, and use a unique launch directory
        to avoid overwriting a running prior updater. No user document is touched.
        """
        if not updater_path.is_file() or updater_path.name.lower() != APP_UPDATER_EXE_NAME.lower():
            raise RuntimeError("Updater 실행파일을 확인할 수 없습니다.")
        stage = self._updater_request_path().parent / "updates" / "updater_launch" / uuid.uuid4().hex
        stage.mkdir(parents=True, exist_ok=False)
        output = stage / APP_UPDATER_EXE_NAME
        try:
            shutil.copy2(updater_path, output)
            def sha256(path: Path) -> str:
                digest = hashlib.sha256()
                with path.open("rb") as handle:
                    for block in iter(lambda: handle.read(1024 * 1024), b""):
                        digest.update(block)
                return digest.hexdigest()
            if output.stat().st_size <= 0 or sha256(output) != sha256(updater_path):
                raise RuntimeError("Updater 복사본 무결성 확인에 실패했습니다.")
            return output
        except Exception:
            output.unlink(missing_ok=True)
            try:
                stage.rmdir()
            except OSError:
                pass
            raise

    def _launch_updater_process(self, updater_path: Path) -> bool:
        """Start SunrisePDFEditorUpdater.exe with a direct Windows shell request.

        QDesktopServices can be too indirect for launching an
        executable during application shutdown on some Windows builds.  ShellExecuteW is
        the same Windows shell launch family used by the updater for the verified Inno
        installer, and it avoids blocked process-launch APIs.
        """
        try:
            resolved = str(updater_path.resolve())
            working_dir = str(updater_path.resolve().parent)
            if sys.platform.startswith("win"):
                import ctypes
                rc = ctypes.windll.shell32.ShellExecuteW(None, "open", resolved, "", working_dir, 1)
                return int(rc) > 32
        except Exception as exc:
            try:
                self.networkError.emit(f"updater ShellExecuteW failed: {exc}")
            except Exception:
                pass
        return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(str(updater_path.resolve()))))

    def _launch_updater_and_exit(self, manifest) -> bool:
        updater_path = self._find_updater_executable()
        if updater_path is None:
            QMessageBox.warning(
                self,
                "업데이트 실행",
                "업데이트 구성 파일을 찾을 수 없습니다.\n\n"
                "프로그램을 최신 설치본으로 다시 설치한 뒤 시도해 주세요."
            )
            return False
        try:
            request_path = self._write_updater_request(manifest)
        except Exception as exc:
            QMessageBox.warning(self, "업데이트 실행", f"업데이트 요청 파일을 만들지 못했습니다.\n\n{exc}")
            return False

        try:
            # An in-place upgrade must never replace the running updater executable.
            staged_updater = self._stage_updater_outside_installation(updater_path)
        except Exception as exc:
            try:
                request_path.unlink(missing_ok=True)
            except OSError:
                pass
            QMessageBox.warning(self, "업데이트 실행", f"업데이트 실행파일을 안전하게 준비하지 못했습니다.\n\n{exc}")
            return False

        self.statusBar().showMessage("업데이트 준비 완료. 프로그램을 종료한 뒤 업데이트 창을 엽니다.", 4000)
        closed = self.close()
        if not closed:
            # User refused to discard an unsaved document.  Revoke the current
            # approval so a later updater launch cannot consume a stale request.
            try:
                request_path.unlink(missing_ok=True)
                staged_updater.unlink(missing_ok=True)
                staged_updater.parent.rmdir()
            except OSError:
                pass
            self.statusBar().showMessage("종료가 취소되어 업데이트 결정을 다시 확인합니다.", 6000)
            return False

        ok = self._launch_updater_process(staged_updater)
        if not ok:
            try:
                staged_updater.unlink(missing_ok=True)
                staged_updater.parent.rmdir()
                request_path.unlink(missing_ok=True)
            except OSError:
                pass
            QMessageBox.warning(
                None,
                "업데이트 실행",
                "업데이트 프로그램 실행 요청을 Windows에 전달하지 못했습니다.\n\n"
                "현재 프로그램은 종료됩니다. 다시 실행한 뒤 업데이트를 다시 진행해 주세요."
            )
            app = QApplication.instance()
            if app is not None:
                QTimer.singleShot(0, app.quit)
            return True

        app = QApplication.instance()
        if app is not None:
            QTimer.singleShot(250, app.quit)
        return True

