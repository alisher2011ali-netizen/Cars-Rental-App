import logging
from datetime import date, timedelta
from typing import Any

import flet as ft
from sqlalchemy.orm import joinedload

from app.core.models import Car, Rental, session_factory

logger = logging.getLogger(__name__)


def build_rentals_view(self) -> ft.View:
    """Build the rentals calendar (chessboard) and list view."""
    # Константы размеров сетки (легко менять под мобилку или десктоп)
    CAR_COL_WIDTH = 115
    DAY_WIDTH = 64
    ROW_HEIGHT = 56
    DAYS_COUNT = 30
    # Диапазон дат: 3 дня назад + 27 дней вперед
    today = date.today()
    start_date = today - timedelta(days=3)
    dates_list = [start_date + timedelta(days=i) for i in range(DAYS_COUNT)]
    end_date = dates_list[-1]
    # Загружаем машины и аренды из БД сразу со связанными арендаторами (избегаем DetachedInstanceError)
    with session_factory() as db:
        cars = db.query(Car).all()
        rentals = (
            db.query(Rental)
            .options(joinedload(Rental.tenant))
            .filter(
                Rental.end_date >= start_date,
                Rental.start_date <= end_date,
            )
            .all()
        )
    # Группируем аренды по ID машины для быстрого построения строк
    rentals_by_car: dict[int, list[Any]] = {car.id: [] for car in cars}
    for rental in rentals:
        if rental.car_id in rentals_by_car:
            rentals_by_car[rental.car_id].append(rental)
    # Флаг для защиты от бесконечной рекурсии при синхронизации скролла
    is_syncing_scroll = False

    async def sync_dates_scroll(e: ft.OnScrollEvent) -> None:
        """Синхронизирует прокрутку сетки при скролле шапки с датами."""
        nonlocal is_syncing_scroll
        if is_syncing_scroll:
            return
        is_syncing_scroll = True
        await grid_scroll_row.scroll_to(offset=e.pixels, duration=0)
        is_syncing_scroll = False

    async def sync_grid_scroll(e: ft.OnScrollEvent) -> None:
        """Синхронизирует прокрутку шапки с датами при скролле сетки."""
        nonlocal is_syncing_scroll
        if is_syncing_scroll:
            return
        is_syncing_scroll = True
        await dates_scroll_row.scroll_to(offset=e.pixels, duration=0)
        is_syncing_scroll = False

    async def on_empty_cell_click(e: ft.ControlEvent) -> None:
        """Обработчик нажатия на пустую ячейку для создания новой аренды."""
        cell_data = e.control.data
        car_id = cell_data["car_id"]
        clicked_date = cell_data["date"]
        logger.info(f"Create rental clicked: car_id={car_id}, date={clicked_date}")
        # Переход на страницу добавления аренды (можно сохранить предвыбранные данные в self)
        self.selected_car_id = car_id
        self.selected_start_date = clicked_date
        await self.page.push_route("/add_rental")

    async def on_rental_bar_click(e: ft.ControlEvent) -> None:
        """Обработчик нажатия на плашку существующей аренды."""
        rental_id = e.control.data
        logger.info(f"Open rental details: rental_id={rental_id}")
        await self.page.push_route(f"/rental/{rental_id}")

    def show_help_dialog(e: ft.ControlEvent) -> None:
        """Открывает компактное окно с подсказкой по работе с шахматкой."""
        dialog = ft.AlertDialog(
            title=ft.Text("Работа с календарем"),
            content=ft.Text(
                "• Нажмите на пустую ячейку, чтобы создать новую аренду на выбранную машину и дату.\n"
                "• Нажмите на цветную плашку, чтобы открыть подробности аренды."
            ),
            actions=[
                ft.TextButton("Понятно", on_click=lambda _: self.page.close(dialog))
            ],
        )
        self.page.open(dialog)

    def create_rental_bar(rental: Any) -> ft.Container:
        """Создает цветную плашку аренды с расчетом позиции left и ширины width."""
        # Приводим к date на случай, если в модели хранится datetime
        r_start = (
            rental.start_date.date()
            if hasattr(rental.start_date, "date")
            else rental.start_date
        )
        r_end = (
            rental.end_date.date()
            if hasattr(rental.end_date, "date")
            else rental.end_date
        )
        # Обрезаем края плашки, если аренда выходит за пределы видимых 30 дней
        visible_start = max(r_start, start_date)
        visible_end = min(r_end, end_date)
        offset_days = (visible_start - start_date).days
        duration_days = (visible_end - visible_start).days + 1
        # Проверка на просрочку или долг для выбора цвета плашки
        tenant_name = rental.tenant.name if rental.tenant else "Без имени"
        is_overdue = getattr(rental, "is_overdue", False) or (
            rental.tenant and getattr(rental.tenant, "debt_sum", 0) > 0
        )
        bar_color = ft.Colors.RED_600 if is_overdue else ft.Colors.BLUE_600
        bar_icon = (
            ft.Icons.WARNING_AMBER_ROUNDED if is_overdue else ft.Icons.ATTACH_MONEY
        )
        return ft.Container(
            left=offset_days * DAY_WIDTH + 2,
            top=6,
            width=duration_days * DAY_WIDTH - 4,
            height=ROW_HEIGHT - 12,
            bgcolor=bar_color,
            border_radius=8,
            padding=ft.padding.symmetric(horizontal=8),
            alignment=ft.alignment.center_left,
            data=rental.id,
            on_click=on_rental_bar_click,
            content=ft.Row(
                controls=[
                    ft.Icon(bar_icon, size=15, color=ft.Colors.WHITE),
                    ft.Text(
                        tenant_name,
                        size=12,
                        weight=ft.FontWeight.BOLD,
                        color=ft.Colors.WHITE,
                        no_wrap=True,
                        overflow=ft.TextOverflow.ELLIPSIS,
                        expand=True,
                    ),
                ],
                spacing=4,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )

    # 1. ШАПКА ДАТ (верхняя прокручиваемая полоса)
    date_headers: list[ft.Control] = []
    for d in dates_list:
        is_today = d == today
        date_headers.append(
            ft.Container(
                width=DAY_WIDTH,
                height=36,
                alignment=ft.alignment.center,
                border=ft.border.only(
                    bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)
                ),
                content=ft.Text(
                    d.strftime("%d.%m"),
                    size=12,
                    weight=ft.FontWeight.BOLD if is_today else ft.FontWeight.NORMAL,
                    color=ft.Colors.PRIMARY
                    if is_today
                    else ft.Colors.ON_SURFACE_VARIANT,
                ),
            )
        )
    dates_scroll_row = ft.Row(
        controls=date_headers,
        spacing=0,
        scroll=ft.ScrollMode.HIDDEN,
        on_scroll=sync_dates_scroll,
        expand=True,
    )
    calendar_header = ft.Row(
        controls=[
            # Пустой фиксированный угол над колонкой машин
            ft.Container(
                width=CAR_COL_WIDTH,
                height=36,
                border=ft.border.only(
                    right=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                    bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                ),
            ),
            dates_scroll_row,
        ],
        spacing=0,
    )
    # 2. ТЕЛО КАЛЕНДАРЯ (левая колонка машин + правая сетка со Stack)
    car_cells: list[ft.Control] = []
    grid_rows: list[ft.Control] = []
    for car in cars:
        # Ячейка машины слева (госномер + марка/модель)
        plate_text = car.plate_number
        model_text = f"{car.brand} {car.model}"
        car_cells.append(
            ft.Container(
                width=CAR_COL_WIDTH,
                height=ROW_HEIGHT,
                padding=ft.padding.symmetric(horizontal=8, vertical=6),
                alignment=ft.alignment.center_left,
                border=ft.border.only(
                    right=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                    bottom=ft.BorderSide(0.5, ft.Colors.OUTLINE_VARIANT),
                ),
                content=ft.Column(
                    controls=[
                        ft.Text(
                            str(plate_text),
                            size=12,
                            weight=ft.FontWeight.BOLD,
                            no_wrap=True,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        ft.Text(
                            str(model_text),
                            size=11,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                            no_wrap=True,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                    ],
                    spacing=2,
                    alignment=ft.MainAxisAlignment.CENTER,
                ),
            )
        )
        # Слой 1: Фоновые пустые ячейки по дням
        bg_day_cells: list[ft.Control] = []
        for d in dates_list:
            is_today = d == today
            bg_day_cells.append(
                ft.Container(
                    width=DAY_WIDTH,
                    height=ROW_HEIGHT,
                    bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.PRIMARY)
                    if is_today
                    else None,
                    border=ft.border.only(
                        right=ft.BorderSide(0.5, ft.Colors.OUTLINE_VARIANT),
                        bottom=ft.BorderSide(0.5, ft.Colors.OUTLINE_VARIANT),
                    ),
                    data={"car_id": car.id, "date": d},
                    on_click=on_empty_cell_click,
                )
            )
            # Слой 2: Цветные плашки аренд этой машины
            rental_bars = [create_rental_bar(r) for r in rentals_by_car.get(car.id, [])]
            # Собираем строку машины в Stack
            grid_rows.append(
                ft.Stack(
                    width=DAY_WIDTH * DAYS_COUNT,
                    height=ROW_HEIGHT,
                    controls=[
                        ft.Row(controls=bg_day_cells, spacing=0),
                        *rental_bars,
                    ],
                )
            )
        cars_left_column = ft.Column(controls=car_cells, spacing=0)
        grid_scroll_row = ft.Row(
            controls=[ft.Column(controls=grid_rows, spacing=0)],
            spacing=0,
            scroll=ft.ScrollMode.AUTO,
            on_scroll=sync_grid_scroll,
            expand=True,
        )
        # Единый вертикальный скролл для синхронного движения списка машин и строк сетки вниз
        calendar_body = ft.Column(
            controls=[
                ft.Row(
                    controls=[cars_left_column, grid_scroll_row],
                    spacing=0,
                    vertical_alignment=ft.CrossAxisAlignment.START,
                )
            ],
            spacing=0,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )
        # Контейнер самой шахматки
        chessboard_container = ft.Column(
            controls=[calendar_header, calendar_body],
            spacing=0,
            expand=True,
        )
        # Заглушка для режима «Список» (переключается кнопками сверху)
        list_container = ft.Container(
            content=ft.Text("Режим списка аренд"),
            alignment=ft.alignment.center,
            visible=False,
            expand=True,
        )

        def switch_display_mode(mode: str) -> None:
            """Переключает отображение между шахматкой и списком."""
            is_chess = mode == "chess"
            chessboard_container.visible = is_chess
            list_container.visible = not is_chess
            btn_chess.bgcolor = (
                ft.Colors.PRIMARY if is_chess else ft.Colors.SURFACE_CONTAINER_HIGHEST
            )
            btn_chess.content.color = (
                ft.Colors.ON_PRIMARY if is_chess else ft.Colors.ON_SURFACE
            )
            btn_list.bgcolor = (
                ft.Colors.PRIMARY
                if not is_chess
                else ft.Colors.SURFACE_CONTAINER_HIGHEST
            )
            btn_list.content.color = (
                ft.Colors.ON_PRIMARY if not is_chess else ft.Colors.ON_SURFACE
            )
            self.page.update()

        # 3. ВЕРХНЯЯ ПАНЕЛЬ (заголовок, компактная сводка, чипы-фильтры, переключатель)
        top_bar = ft.Row(
            controls=[
                ft.Text("Аренды", size=24, weight=ft.FontWeight.BOLD),
                ft.Row(
                    controls=[
                        ft.IconButton(
                            icon=ft.Icons.HELP_OUTLINE,
                            tooltip="Подсказка",
                            on_click=show_help_dialog,
                        ),
                        ft.IconButton(
                            icon=ft.Icons.ADD,
                            tooltip="Добавить аренду",
                            on_click=lambda _: self.page.run_task(
                                self.page.push_route, "/add_rental"
                            ),
                        ),
                    ],
                    spacing=0,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        )
        # Компактные чипы вместо огромного блока из 4 карточек
        filter_chips_row = ft.Row(
            controls=[
                ft.FilterChip(
                    label=ft.Text("Все"), selected=True, on_select=lambda _: None
                ),
                ft.FilterChip(label=ft.Text("Выдачи · 1"), on_select=lambda _: None),
                ft.FilterChip(label=ft.Text("Возвраты · 1"), on_select=lambda _: None),
                ft.FilterChip(label=ft.Text("Просрочка · 1"), on_select=lambda _: None),
            ],
            spacing=8,
            scroll=ft.ScrollMode.HIDDEN,
        )
        btn_chess = ft.Container(
            content=ft.Text(
                "Шахматка",
                size=13,
                weight=ft.FontWeight.BOLD,
                color=ft.Colors.ON_PRIMARY,
            ),
            bgcolor=ft.Colors.PRIMARY,
            padding=ft.padding.symmetric(horizontal=16, vertical=8),
            border_radius=20,
            on_click=lambda _: switch_display_mode("chess"),
        )
        btn_list = ft.Container(
            content=ft.Text("Список", size=13, color=ft.Colors.ON_SURFACE),
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            padding=ft.padding.symmetric(horizontal=16, vertical=8),
            border_radius=20,
            on_click=lambda _: switch_display_mode("list"),
        )
        mode_switcher = ft.Row(controls=[btn_chess, btn_list], spacing=8)
        # Собираем весь экран в главный Column
        main_layout = ft.Container(
            padding=ft.padding.only(left=16, right=16, top=12, bottom=0),
            expand=True,
            content=ft.Column(
                controls=[
                    top_bar,
                    filter_chips_row,
                    mode_switcher,
                    ft.Divider(height=1),
                    chessboard_container,
                    list_container,
                ],
                spacing=10,
                expand=True,
            ),
        )
        return ft.View(
            route="/rentals",
            navigation_bar=self.get_nav_bar(0),  # 0 — индекс вкладки «Аренды»
            controls=[main_layout],
        )
