import logging
from datetime import datetime

import flet as ft
from core.config import config
from services.localization import localization
from ui.builders.base import Builder

logger = logging.getLogger(__name__)


class SettingsBuilder(Builder):
    """Build the settings view covering language, currency, theme and diagnostics."""

    def __init__(self, page: ft.Page) -> None:
        super().__init__(page)

    def build_settings_view(self) -> ft.View:
        """Construct the settings view with grouped preference cards and report upload.

        Returns:
            ft.View: Settings view with a global navigation bar.
        """

        def rebuild_view() -> None:
            new_view = self.build_settings_view()
            if self.page.views:
                self.page.views[-1] = new_view
            else:
                self.page.views.append(new_view)
            self.page.update()

        async def on_language_change(e: ft.ControlEvent) -> None:
            try:
                selected_language = e.control.value
                await self.prefs.set("language_code", selected_language)
                localization.language = selected_language
                localization.load_lang(selected_language)
                logger.info(f"Language changed to '{selected_language}'.")
                rebuild_view()
            except Exception:
                logger.exception("Failed to change language in settings.")

        async def on_currency_change(e: ft.ControlEvent) -> None:
            try:
                selected_currency = e.control.value
                await self.prefs.set("currency", selected_currency)
                localization.currency = selected_currency
                logger.info(f"Currency changed to '{selected_currency}'.")
            except Exception:
                logger.exception("Failed to change currency in settings.")

        async def on_theme_mode_change(e: ft.ControlEvent) -> None:
            try:
                selected_theme_mode = e.control.value
                await self.prefs.set("theme_mode", selected_theme_mode)
                self.page.theme_mode = selected_theme_mode
                logger.info(f"Theme mode changed to '{selected_theme_mode}'.")
                rebuild_view()
            except Exception:
                logger.exception("Failed to change theme mode in settings.")

        def setting_row(
            icon: str,
            label: str,
            control: ft.Control,
        ) -> ft.Row:
            return ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Row(
                        spacing=10,
                        expand=True,
                        controls=[
                            ft.Icon(
                                icon,
                                size=20,
                                color=ft.Colors.PRIMARY,
                            ),
                            ft.Text(
                                label,
                                size=15,
                                weight=ft.FontWeight.W_500,
                                color=ft.Colors.ON_SURFACE,
                            ),
                        ],
                    ),
                    control,
                ],
            )

        current_theme_value = (
            self.page.theme_mode.value
            if isinstance(self.page.theme_mode, ft.ThemeMode)
            else (self.page.theme_mode or "system")
        )

        language_dropdown = ft.Dropdown(
            options=[
                ft.DropdownOption(key="ru", text="Русский"),
                ft.DropdownOption(key="en", text="English"),
                ft.DropdownOption(key="zh", text="中文"),
            ],
            value=localization.language,
            width=165,
            border_radius=10,
            on_select=on_language_change,
        )

        currency_dropdown = ft.Dropdown(
            options=[
                ft.DropdownOption(key="₽", text="RUB ₽"),
                ft.DropdownOption(key="$", text="USD $"),
                ft.DropdownOption(key="¥", text="CNY ¥"),
                ft.DropdownOption(key="KGS", text="KGS"),
            ],
            value=localization.currency,
            width=165,
            border_radius=10,
            on_select=on_currency_change,
        )

        theme_dropdown = ft.Dropdown(
            options=[
                ft.DropdownOption(key="system", text=localization.default),
                ft.DropdownOption(key="light", text=localization.light),
                ft.DropdownOption(key="dark", text=localization.dark),
            ],
            value=current_theme_value,
            width=165,
            border_radius=10,
            on_select=on_theme_mode_change,
        )

        preferences_card = ft.Container(
            padding=16,
            border_radius=14,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            content=ft.Column(
                spacing=12,
                controls=[
                    ft.Text(
                        localization.settings,
                        size=13,
                        weight=ft.FontWeight.BOLD,
                        color=ft.Colors.PRIMARY,
                    ),
                    setting_row(
                        ft.Icons.LANGUAGE,
                        localization.word_language,
                        language_dropdown,
                    ),
                    ft.Divider(height=1, color=ft.Colors.OUTLINE_VARIANT),
                    setting_row(
                        ft.Icons.PAYMENTS_OUTLINED,
                        localization.word_currency,
                        currency_dropdown,
                    ),
                    ft.Divider(height=1, color=ft.Colors.OUTLINE_VARIANT),
                    setting_row(
                        ft.Icons.PALETTE_OUTLINED,
                        localization.theme,
                        theme_dropdown,
                    ),
                ],
            ),
        )

        # --- Блок отправки отчёта (логов) ---
        report_comment = ft.TextField(
            label=localization.report_comment_label,
            hint_text=localization.report_comment_hint,
            multiline=True,
            min_lines=2,
            max_lines=4,
            max_length=500,
            border_radius=10,
        )
        sending_spinner = ft.ProgressRing(
            width=18,
            height=18,
            stroke_width=2,
            visible=False,
        )

        async def on_send_report(e: ft.ControlEvent) -> None:
            send_report_btn.disabled = True
            sending_spinner.visible = True
            self.page.update()

            try:
                ok, error_msg = await self.connector.send_report(
                    comment=report_comment.value or ""
                )
            finally:
                send_report_btn.disabled = False
                sending_spinner.visible = False

            if ok:
                report_comment.value = ""
                snack = ft.SnackBar(
                    content=ft.Text(localization.report_sent_success),
                    bgcolor=ft.Colors.GREEN_600,
                    open=True,
                )
            else:
                snack = ft.SnackBar(
                    content=ft.Text(error_msg or localization.report_send_failed),
                    bgcolor=ft.Colors.ERROR,
                    open=True,
                )
            self.page.overlay.append(snack)
            self.page.update()

        send_report_btn = ft.Button(
            localization.send_report,
            icon=ft.Icons.SEND,
            on_click=on_send_report,
        )

        report_card = ft.Container(
            padding=16,
            border_radius=14,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            content=ft.Column(
                spacing=12,
                controls=[
                    ft.Row(
                        spacing=10,
                        controls=[
                            ft.Icon(
                                ft.Icons.BUG_REPORT_OUTLINED,
                                color=ft.Colors.PRIMARY,
                                size=22,
                            ),
                            ft.Column(
                                spacing=2,
                                expand=True,
                                controls=[
                                    ft.Text(
                                        localization.report_title,
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.ON_SURFACE,
                                    ),
                                    ft.Text(
                                        localization.report_subtitle,
                                        size=12,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                ],
                            ),
                        ],
                    ),
                    report_comment,
                    ft.Row(
                        alignment=ft.MainAxisAlignment.END,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=10,
                        controls=[sending_spinner, send_report_btn],
                    ),
                ],
            ),
        )

        title = ft.AppBar(
            leading=ft.Icon(
                icon=ft.Icons.SETTINGS,
                size=32,
                color=ft.Colors.ON_SURFACE_VARIANT,
            ),
            title=ft.Text(
                localization.settings,
                size=26,
                weight=ft.FontWeight.BOLD,
            ),
        )

        footer = ft.Text(
            f"{localization.app_name} • v{config.app_version}",
            size=12,
            color=ft.Colors.ON_SURFACE_VARIANT,
            text_align=ft.TextAlign.CENTER,
        )

        general_tab_content = ft.Container(
            padding=16,
            expand=True,
            content=ft.Column(
                [
                    preferences_card,
                    report_card,
                    ft.Container(
                        content=footer, alignment=ft.Alignment.CENTER, padding=8
                    ),
                ],
                spacing=16,
                scroll=ft.ScrollMode.AUTO,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
        )

        # --- Вкладка "Данные": резервная копия и очистка ---
        backup_picker = ft.FilePicker()
        backup_spinner = ft.ProgressRing(
            width=18,
            height=18,
            stroke_width=2,
            visible=False,
        )

        async def on_create_backup(e: ft.ControlEvent) -> None:
            backup_btn.disabled = True
            backup_spinner.visible = True
            self.page.update()

            try:
                zip_bytes = await self.connector.create_backup_bytes()
                default_name = f"cars_rental_backup_{datetime.now():%Y%m%d_%H%M%S}.zip"
                saved_path = await backup_picker.save_file(
                    dialog_title=localization.save_backup_dialog_title,
                    file_name=default_name,
                    file_type=ft.FilePickerFileType.CUSTOM,
                    allowed_extensions=["zip"],
                    src_bytes=zip_bytes,
                )
                if saved_path:
                    logger.info(f"Backup saved to '{saved_path}'.")
                    snack = ft.SnackBar(
                        content=ft.Text(localization.backup_saved_success),
                        bgcolor=ft.Colors.GREEN_600,
                        open=True,
                    )
                    self.page.overlay.append(snack)
                else:
                    logger.info("Backup save cancelled by user.")
            except Exception:
                logger.exception("Failed to create or save backup archive.")
                snack = ft.SnackBar(
                    content=ft.Text(localization.backup_create_failed),
                    bgcolor=ft.Colors.ERROR,
                    open=True,
                )
                self.page.overlay.append(snack)
            finally:
                backup_btn.disabled = False
                backup_spinner.visible = False
                self.page.update()

        backup_btn = ft.Button(
            localization.create_backup,
            icon=ft.Icons.DOWNLOAD,
            on_click=on_create_backup,
        )

        backup_card = ft.Container(
            padding=16,
            border_radius=14,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            content=ft.Column(
                spacing=12,
                controls=[
                    ft.Row(
                        spacing=10,
                        controls=[
                            ft.Icon(
                                ft.Icons.BACKUP_OUTLINED,
                                color=ft.Colors.PRIMARY,
                                size=22,
                            ),
                            ft.Column(
                                spacing=2,
                                expand=True,
                                controls=[
                                    ft.Text(
                                        localization.backup_title,
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.ON_SURFACE,
                                    ),
                                    ft.Text(
                                        localization.backup_subtitle,
                                        size=12,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                ],
                            ),
                        ],
                    ),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.END,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=10,
                        controls=[backup_spinner, backup_btn],
                    ),
                ],
            ),
        )

        # --- Восстановление из резервной копии ---
        restore_picker = ft.FilePicker()
        restore_spinner = ft.ProgressRing(
            width=18,
            height=18,
            stroke_width=2,
            visible=False,
        )

        async def on_restore_backup(e: ft.ControlEvent) -> None:
            try:
                files = await restore_picker.pick_files(
                    allow_multiple=False,
                    file_type=ft.FilePickerFileType.CUSTOM,
                    allowed_extensions=["zip"],
                )
            except Exception:
                logger.exception("Failed to pick backup ZIP file.")
                return

            if not files or not files[0].path:
                return

            selected_path = files[0].path

            def close_restore_dialog(ev: ft.ControlEvent) -> None:
                restore_dialog.open = False
                self.page.update()

            async def confirm_restore(ev: ft.ControlEvent) -> None:
                restore_dialog.open = False
                restore_btn.disabled = True
                restore_spinner.visible = True
                self.page.update()

                try:
                    ok, err_msg = await self.connector.restore_backup(selected_path)
                    if ok:
                        snack = ft.SnackBar(
                            content=ft.Text(localization.restore_success),
                            bgcolor=ft.Colors.GREEN_600,
                            open=True,
                        )
                    else:
                        snack = ft.SnackBar(
                            content=ft.Text(err_msg or localization.restore_failed),
                            bgcolor=ft.Colors.ERROR,
                            open=True,
                        )
                    self.page.overlay.append(snack)
                except Exception:
                    logger.exception("Failed to restore backup archive.")
                    self.page.overlay.append(
                        ft.SnackBar(
                            content=ft.Text(localization.restore_failed),
                            bgcolor=ft.Colors.ERROR,
                            open=True,
                        )
                    )
                finally:
                    restore_btn.disabled = False
                    restore_spinner.visible = False
                    self.page.update()

            restore_dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text(localization.restore_confirm_title),
                content=ft.Text(localization.restore_confirm_message),
                actions=[
                    ft.TextButton(localization.cancel, on_click=close_restore_dialog),
                    ft.TextButton(
                        localization.yes,
                        on_click=confirm_restore,
                        style=ft.ButtonStyle(color=ft.Colors.PRIMARY),
                    ),
                ],
            )
            if restore_dialog not in self.page.overlay:
                self.page.overlay.append(restore_dialog)
            restore_dialog.open = True
            self.page.update()

        restore_btn = ft.Button(
            localization.restore_backup_btn,
            icon=ft.Icons.RESTORE,
            on_click=on_restore_backup,
        )

        restore_card = ft.Container(
            padding=16,
            border_radius=14,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            content=ft.Column(
                spacing=12,
                controls=[
                    ft.Row(
                        spacing=10,
                        controls=[
                            ft.Icon(
                                ft.Icons.SETTINGS_BACKUP_RESTORE,
                                color=ft.Colors.PRIMARY,
                                size=22,
                            ),
                            ft.Column(
                                spacing=2,
                                expand=True,
                                controls=[
                                    ft.Text(
                                        localization.restore_title,
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.ON_SURFACE,
                                    ),
                                    ft.Text(
                                        localization.restore_subtitle,
                                        size=12,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                ],
                            ),
                        ],
                    ),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.END,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=10,
                        controls=[restore_spinner, restore_btn],
                    ),
                ],
            ),
        )

        # --- Очистка всех данных с подтверждением "ПОДТВЕРДИТЬ" ---
        confirm_word = localization.confirm_word

        def on_clear_confirm_change(e: ft.ControlEvent) -> None:
            is_ready = (clear_confirm_input.value or "").strip() == confirm_word
            if clear_confirm_btn.disabled == is_ready:
                clear_confirm_btn.disabled = not is_ready
                clear_confirm_btn.update()

        clear_confirm_input = ft.TextField(
            hint_text=confirm_word,
            on_change=on_clear_confirm_change,
        )

        async def on_confirm_clear_data(e: ft.ControlEvent) -> None:
            if (clear_confirm_input.value or "").strip() != confirm_word:
                logger.warning("Clear data rejected: confirmation word mismatch.")
                return
            self.page.pop_dialog()
            ok = await self.connector.clear_all_data()
            if ok:
                snack = ft.SnackBar(
                    content=ft.Text(localization.all_data_cleared),
                    bgcolor=ft.Colors.GREEN_600,
                    open=True,
                )
            else:
                snack = ft.SnackBar(
                    content=ft.Text(localization.clear_data_failed),
                    bgcolor=ft.Colors.ERROR,
                    open=True,
                )
            self.page.overlay.append(snack)
            self.page.update()

        def on_cancel_clear_data(e: ft.ControlEvent) -> None:
            self.page.pop_dialog()

        clear_confirm_btn = ft.TextButton(
            localization.yes,
            on_click=on_confirm_clear_data,
            disabled=True,
            style=ft.ButtonStyle(color=ft.Colors.ERROR),
        )

        clear_dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(localization.clear_all_data_dialog_title),
            content=ft.Column(
                [
                    ft.Text(
                        f"{localization.clear_all_data_warning}\n"
                        f"{localization.confirm_action_hint.format(confirm_word=confirm_word)}"
                    ),
                    clear_confirm_input,
                ],
                tight=True,
                spacing=12,
            ),
            actions=[
                ft.TextButton(localization.cancel, on_click=on_cancel_clear_data),
                clear_confirm_btn,
            ],
        )

        def open_clear_data_dialog(e: ft.ControlEvent) -> None:
            clear_confirm_input.value = ""
            clear_confirm_btn.disabled = True
            self.page.show_dialog(clear_dialog)

        clear_data_btn = ft.Button(
            localization.clear_data_btn,
            icon=ft.Icons.DELETE_FOREVER,
            bgcolor=ft.Colors.ERROR,
            color=ft.Colors.ON_ERROR,
            on_click=open_clear_data_dialog,
        )

        clear_data_card = ft.Container(
            padding=16,
            border_radius=14,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border=ft.Border.all(1, ft.Colors.ERROR),
            content=ft.Column(
                spacing=12,
                controls=[
                    ft.Row(
                        spacing=10,
                        controls=[
                            ft.Icon(
                                ft.Icons.DELETE_FOREVER_OUTLINED,
                                color=ft.Colors.ERROR,
                                size=22,
                            ),
                            ft.Column(
                                spacing=2,
                                expand=True,
                                controls=[
                                    ft.Text(
                                        localization.clear_data_title,
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.ERROR,
                                    ),
                                    ft.Text(
                                        localization.clear_data_subtitle,
                                        size=12,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                ],
                            ),
                        ],
                    ),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.END,
                        controls=[clear_data_btn],
                    ),
                ],
            ),
        )

        data_tab_content = ft.Container(
            padding=16,
            expand=True,
            content=ft.Column(
                [
                    backup_card,
                    restore_card,
                    clear_data_card,
                ],
                spacing=16,
                scroll=ft.ScrollMode.AUTO,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
        )

        tabs = ft.Tabs(
            length=2,
            expand=True,
            content=ft.Column(
                expand=True,
                controls=[
                    ft.TabBar(
                        tabs=[
                            ft.Tab(label=localization.tab_general, icon=ft.Icons.TUNE),
                            ft.Tab(label=localization.tab_data, icon=ft.Icons.STORAGE),
                        ]
                    ),
                    ft.TabBarView(
                        expand=True,
                        controls=[
                            general_tab_content,
                            data_tab_content,
                        ],
                    ),
                ],
            ),
        )

        return ft.View(
            route="/settings",
            appbar=title,
            navigation_bar=self.get_nav_bar(4),
            data="custom_scroll",
            controls=[tabs],
        )
