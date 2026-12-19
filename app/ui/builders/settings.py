import logging

import flet as ft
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
            label="Комментарий (необязательно)",
            hint_text="Опишите проблему или действия перед ошибкой...",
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
                    content=ft.Text("Отчёт успешно отправлен!"),
                    bgcolor=ft.Colors.GREEN_600,
                    open=True,
                )
            else:
                snack = ft.SnackBar(
                    content=ft.Text(error_msg or "Не удалось отправить отчёт."),
                    bgcolor=ft.Colors.ERROR,
                    open=True,
                )
            self.page.overlay.append(snack)
            self.page.update()

        send_report_btn = ft.Button(
            "Отправить отчёт",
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
                                        "Отчёт о работе",
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.ON_SURFACE,
                                    ),
                                    ft.Text(
                                        "Отправляет файл журнала (app.log) разработчику",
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
            f"{localization.app_name} • v0.1 Alfa",
            size=12,
            color=ft.Colors.ON_SURFACE_VARIANT,
            text_align=ft.TextAlign.CENTER,
        )

        content = ft.Column(
            [
                preferences_card,
                report_card,
                ft.Container(content=footer, alignment=ft.Alignment.CENTER, padding=8),
            ],
            spacing=16,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )

        return ft.View(
            route="/settings",
            appbar=title,
            navigation_bar=self.get_nav_bar(4),
            scroll=ft.ScrollMode.AUTO,
            controls=[
                ft.Container(content=content, padding=16),
            ],
        )
