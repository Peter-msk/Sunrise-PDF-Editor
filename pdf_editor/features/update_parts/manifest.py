from __future__ import annotations

from ._imports import *


class UpdateManifestMixin:
    def check_update_async(self, silent: bool = False) -> None:
        control_decision = getattr(self, "_control_decision", None)
        if str(getattr(control_decision, "update", "allow") or "allow") == "block":
            if not silent:
                QMessageBox.information(
                    self,
                    "업데이트 안내",
                    "현재 중앙 운영 정책에 따라 업데이트가 일시 중지되어 있습니다.",
                )
            self.statusBar().showMessage("Sunrise Control 정책으로 업데이트가 일시 중지되어 있습니다.", 5000)
            return
        self._update_check_silent = silent
        self._fetch_text_thread([UPDATE_MANIFEST_URL, *UPDATE_MANIFEST_FALLBACK_URLS], "update")

    def _apply_control_update_ui_policy(self) -> None:
        """Reflect update=block in the product-local update entry points."""
        blocked = str(getattr(getattr(self, "_control_decision", None), "update", "allow") or "allow") == "block"
        action = getattr(self, "check_update_action", None)
        if action is not None:
            action.setEnabled(not blocked)
            action.setToolTip("중앙 운영 정책에 따라 업데이트가 일시 중지되어 있습니다." if blocked else "")
        button = getattr(self, "update_check_button", None)
        if button is not None:
            button.setEnabled(not blocked)
            button.setToolTip("중앙 운영 정책에 따라 업데이트가 일시 중지되어 있습니다." if blocked else "")

    def _control_requires_update_now(self) -> bool:
        return bool(getattr(getattr(self, "_control_decision", None), "update_required_now", False))

    def _required_update_lookup_failed(self, message: str) -> None:
        QMessageBox.warning(
            self,
            "필수 업데이트 안내",
            message + "\n\n현재 버전은 중앙 정책의 최소 지원 버전보다 낮아 프로그램을 계속 사용할 수 없습니다.",
        )
        if not self.close():
            QTimer.singleShot(0, lambda: self._required_update_lookup_failed(message))

    def _handle_update_manifest(self, data: dict) -> None:
        silent = bool(getattr(self, "_update_check_silent", False))
        if not isinstance(data, dict):
            if self._control_requires_update_now():
                self._required_update_lookup_failed("필수 업데이트 정보 형식이 올바르지 않습니다.")
            elif not silent:
                QMessageBox.warning(self, "업데이트 조회", "업데이트 정보 형식이 올바르지 않습니다.")
            return

        if data.get("_error"):
            if self._control_requires_update_now():
                self._required_update_lookup_failed("필수 업데이트 정보를 가져오지 못했습니다.")
            elif not silent:
                QMessageBox.warning(self, "업데이트 조회", str(data.get("_error")))
            return

        try:
            manifest = parse_manifest(data)
        except (ValueError, TypeError, OverflowError):
            if self._control_requires_update_now():
                self._required_update_lookup_failed("필수 업데이트 정보에 잘못된 항목이 있습니다.")
            elif not silent:
                QMessageBox.warning(self, "업데이트 조회", "업데이트 정보에 잘못된 항목이 있습니다.")
            return
        if not manifest.version:
            if self._control_requires_update_now():
                self._required_update_lookup_failed("필수 업데이트 정보에 버전 값이 없습니다.")
            elif not silent:
                QMessageBox.information(
                    self,
                    "업데이트 조회",
                    "업데이트 정보에 버전 값이 없어 확인할 수 없습니다."
                )
            return

        self._latest_update_manifest = manifest
        self._latest_update_version = manifest.version
        update_values = {
            "update/last_checked": datetime.now().isoformat(timespec="seconds"),
            "update/last_known_version": manifest.version,
            "update/last_known_version_name": manifest.version_name or manifest.version,
        }
        if hasattr(self.settings, "setValues"):
            self.settings.setValues(update_values)
        else:
            for key, value in update_values.items():
                self.settings.setValue(key, value)

        self._update_available = is_update_available(manifest, APP_VERSION)
        self._refresh_notice_status_bar()

        if self._update_available:
            # v4.6.3 contract: automatic, periodic, and manual checks share one mandatory
            # decision dialog. A detected new version cannot be postponed while the
            # application remains open. If Control requires a minimum version, the
            # offered release must actually satisfy that minimum before it is shown.
            if self._control_requires_update_now():
                minimum = str(getattr(getattr(self, "_control_decision", None), "minimum_version", "") or "").strip()
                if minimum:
                    from ...control import version_tuple
                    try:
                        if version_tuple(manifest.version) < version_tuple(minimum):
                            self._required_update_lookup_failed(
                                f"확인된 최신 버전 {manifest.version}이 중앙 정책의 최소 지원 버전 {minimum}보다 낮습니다."
                            )
                            return
                    except Exception:
                        self._required_update_lookup_failed("필수 업데이트 버전 정보를 비교하지 못했습니다.")
                        return
            self._prompt_update_available(manifest, automatic=silent)
        else:
            if self._control_requires_update_now():
                self._required_update_lookup_failed("중앙 정책이 요구하는 최소 버전을 제공하는 업데이트를 확인하지 못했습니다.")
            elif not silent:
                QMessageBox.information(
                    self,
                    "업데이트 조회",
                    f"현재 최신 버전입니다.\n\n현재 버전: {APP_VERSION}\n최신 버전: {manifest.version}"
                )

    def _prompt_update_available(self, manifest, automatic: bool = False) -> None:
        """Show the mandatory two-outcome update decision for every detected release.

        The existing updater contract is preserved. The only policy change is that a
        detected newer version cannot be postponed: choose update, or close/exit.
        """
        del automatic  # automatic and manual checks intentionally share the same UI contract
        if bool(getattr(self, "_update_prompt_active", False)):
            return
        target_name = manifest.version_name or f"{APP_NAME} v{manifest.version}"

        validation_error = self._validate_manifest_for_updater(manifest)
        if validation_error:
            QMessageBox.warning(
                self,
                "업데이트 안내",
                validation_error
                + "\n\n새 버전이 확인된 상태이므로 안전한 업데이트 정보를 확보하기 전까지 프로그램을 계속 사용할 수 없습니다.",
            )
            self.statusBar().showMessage("업데이트 정보를 검증하지 못해 프로그램을 종료합니다.", 6000)
            if not self.close():
                QTimer.singleShot(0, lambda: self._prompt_update_available(manifest, automatic=True))
            return

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("업데이트 안내")
        box.setText("새 버전이 있습니다.")
        detail = (
            f"현재 버전: {APP_VERSION}\n"
            f"최신 버전: {target_name}\n"
        )
        if manifest.release_notes:
            detail += f"\n변경 사항:\n{manifest.release_notes[:1200]}\n"
        detail += (
            "\n업데이트를 진행하면 프로그램을 종료한 뒤 기존 업데이트 절차가 시작됩니다.\n"
            "업데이트 창에서 [닫기]를 선택하거나 창을 닫으면 Sunrise PDF Editor도 종료됩니다.\n"
            "편집 중인 PDF가 있으면 종료 과정에서 저장 여부를 확인합니다."
        )
        box.setInformativeText(detail)
        proceed_btn = box.addButton("업데이트 진행", QMessageBox.ButtonRole.AcceptRole)
        exit_btn = box.addButton("닫기", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(proceed_btn)
        box.setEscapeButton(exit_btn)

        self._update_prompt_active = True
        try:
            box.exec()
            clicked = box.clickedButton()
        finally:
            self._update_prompt_active = False

        prompt_values = {
            "update/last_prompted_version": manifest.version,
            "update/last_prompted_at": datetime.now().isoformat(timespec="seconds"),
        }
        if hasattr(self.settings, "setValues"):
            self.settings.setValues(prompt_values)
        else:
            for key, value in prompt_values.items():
                self.settings.setValue(key, value)

        if clicked == proceed_btn:
            terminal = bool(self._launch_updater_and_exit(manifest))
            if not terminal:
                # Missing updater, request-file failure, or a cancelled dirty-document
                # shutdown must not become a hidden "continue using old version" path.
                QTimer.singleShot(0, lambda: self._prompt_update_available(manifest, automatic=True))
            return

        self.statusBar().showMessage("업데이트를 진행하지 않아 프로그램을 종료합니다.", 3000)
        if not self.close():
            # A dirty-document shutdown dialog may be cancelled to prevent data loss.
            # Do not convert that safety choice into a way to keep using an outdated
            # version: restore the mandatory update decision immediately.
            QTimer.singleShot(0, lambda: self._prompt_update_available(manifest, automatic=True))

    def _validate_manifest_for_updater(self, manifest) -> str:
        generic_error = "업데이트 정보를 확인할 수 없어 진행할 수 없습니다.\n잠시 후 다시 시도해 주세요."
        if not manifest.download_url:
            return generic_error
        if not self._is_allowed_update_download_url(manifest.download_url):
            return generic_error
        if not manifest.sha256 or not re.fullmatch(r"[A-Fa-f0-9]{64}", str(manifest.sha256).strip()):
            return generic_error
        if manifest.product_id != APP_PRODUCT_ID:
            return generic_error
        if (manifest.channel or "").lower() != "stable":
            return generic_error
        if manifest.security_profile != APP_SECURITY_PROFILE:
            return generic_error
        if manifest.update_policy != APP_RUNTIME_POLICY:
            return generic_error
        return ""

    def _is_allowed_update_download_url(self, url: str) -> bool:
        try:
            parsed = urllib.parse.urlsplit(url)
            host = parsed.netloc.lower()
            path = parsed.path.lower()
            if parsed.scheme.lower() != "https":
                return False
            if host != "github.com":
                return False
            prefix = "/peter-msk/sunrise-pdf-editor/releases/download/"
            rest = path[len(prefix):] if path.startswith(prefix) else ""
            return bool(rest and len(rest.split("/")) == 2 and rest.endswith(".exe")
                        and not parsed.query and not parsed.fragment)
        except Exception:
            return False

