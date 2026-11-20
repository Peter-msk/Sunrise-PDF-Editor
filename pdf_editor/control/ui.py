from __future__ import annotations

from .policy import ControlDecision


def show_operation_block_dialog(decision: ControlDecision) -> None:
    """Show a product-local maintenance/block message and return only after dismissal."""
    from ..ui.message_box import SunriseMessageBox as QMessageBox

    from ..ui.theme import apply_dialog_light_palette
    box = QMessageBox()
    apply_dialog_light_palette(box)
    box.setIcon(QMessageBox.Icon.Warning)
    if decision.operation == "maintenance":
        box.setWindowTitle("시스템 점검 안내")
        box.setText("현재 시스템 점검 중입니다.")
        default_message = "잠시 후 다시 실행해 주세요."
    else:
        box.setWindowTitle("프로그램 사용 안내")
        box.setText("현재 이 프로그램의 사용이 일시 중지되었습니다.")
        default_message = "공지 또는 업데이트 안내를 확인해 주세요."
    box.setInformativeText(decision.message or default_message)
    close_button = box.addButton("종료", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(close_button)
    box.setEscapeButton(close_button)
    box.exec()
