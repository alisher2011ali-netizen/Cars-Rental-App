import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, time, timedelta

import flet as ft
from core.models import (
    Car,
    CarStatus,
    Payment,
    Rental,
    RentalStatus,
    Tenant,
    session_factory,
)
from services.localization import localization
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import selectinload
from ui.builders.base import Builder

logger = logging.getLogger(__name__)

RENTALS_PAGE_SIZE = 30


class RentalBuilder(Builder):
    """Build UI views for RENTALS."""

    @staticmethod
    def _rental_search_blob(rental: Rental) -> str:
        """Build a lowercase search string across rental fields and linked entities."""
        parts: list[str] = [str(rental.id)]
        if rental.car:
            parts.append(rental.car.name)
            if rental.car.plate_number:
                parts.append(rental.car.plate_number)
        if rental.tenant:
            parts.append(rental.tenant.name)
            if rental.tenant.phone_number:
                parts.append(rental.tenant.phone_number)
        if rental.notes:
            parts.append(rental.notes)
        if rental.start_date:
            parts.append(f"{rental.start_date:%d.%m.%Y}")
        return " ".join(parts).lower()

    @classmethod
    def _load_rentals_page(
        cls,
        page: int = 1,
        page_size: int = RENTALS_PAGE_SIZE,
        *,
        search_query: str = "",
        status_filter: str = "all",
    ) -> tuple[list[Rental], int, int]:
        """Load one page of rentals matching filters alongside filtered and total DB counts."""
        q = search_query.strip().lower()
        with session_factory() as db:
            db_total_count = db.scalar(select(func.count(Rental.id))) or 0

            base_stmt = select(Rental).options(
                selectinload(Rental.car),
                selectinload(Rental.tenant),
            )
            count_stmt = select(func.count(Rental.id))

            status_map = {
                "active": RentalStatus.active,
                "completed": RentalStatus.completed,
                "cancelled": RentalStatus.cancelled,
            }
            if status_filter in status_map:
                st_val = status_map[status_filter]
                base_stmt = base_stmt.where(Rental.status == st_val)
                count_stmt = count_stmt.where(Rental.status == st_val)

            base_stmt = base_stmt.order_by(Rental.start_date.desc(), Rental.id.desc())

            if not q:
                total_count = db.scalar(count_stmt) or 0
                total_pages = max(1, (total_count + page_size - 1) // page_size)
                safe_page = max(1, min(page, total_pages))
                offset = (safe_page - 1) * page_size
                items = list(
                    db.scalars(base_stmt.limit(page_size).offset(offset)).all()
                )
                return items, total_count, db_total_count

            candidates = list(db.scalars(base_stmt).all())
            filtered = [r for r in candidates if q in cls._rental_search_blob(r)]
            total_count = len(filtered)
            total_pages = max(1, (total_count + page_size - 1) // page_size)
            safe_page = max(1, min(page, total_pages))
            offset = (safe_page - 1) * page_size
            return filtered[offset : offset + page_size], total_count, db_total_count

    def build_rentals_view(self) -> ft.View:
        """Build the rentals view with Gantt calendar (default), list mode, and desktop metrics."""
        with session_factory() as db:
            cars_stmt = select(Car).options(
                selectinload(Car.rentals).selectinload(Rental.tenant),
                selectinload(Car.images),
            )
            cars_list = db.scalars(cars_stmt).all()

            rentals_stmt = (
                select(Rental)
                .options(selectinload(Rental.car), selectinload(Rental.tenant))
                .order_by(Rental.start_date.desc())
            )
            rentals_list = db.scalars(rentals_stmt).all()

        fab = self.build_fab("/add_rental", localization.add_rental)

        if not cars_list:
            return self.build_not_data_view(
                title=None,
                icon=ft.Icon(
                    ft.Icons.KEY,
                    size=60,
                    color=ft.Colors.GREY_400,
                    align=ft.Alignment.CENTER,
                ),
                text=localization.no_rentals_history,
                button_text=localization.add_rental,
                button_route="/add_rental",
                route="/rentals",
                nav_bar_idx=0,
                fab=fab,
            )

        is_mobile = (self.page.width or 1024) < 768

        def on_empty_cell_click(car_id: int, start_day: date) -> None:
            start_dt = datetime.combine(start_day, time.min)
            self.page.navigate(f"/add_rental/{car_id}/{start_dt.isoformat()}")

        def open_rental_sheet(rental: Rental) -> None:
            """Открывает всплывающую снизу панель с информацией об аренде."""
            tenant_name = (
                rental.tenant.name if rental.tenant else localization.not_specified
            )
            tenant_phone = rental.tenant.phone_number if rental.tenant else "—"
            start_str = rental.start_date.strftime("%d.%m.%Y")
            end_str = (
                rental.end_date.strftime("%d.%m.%Y")
                if rental.end_date
                else localization.open_date
            )
            _, status_label = self._rental_status_style(rental, date.today())

            def close_sheet(e: ft.ControlEvent) -> None:
                self.page.pop_dialog()

            def open_details(e: ft.ControlEvent) -> None:
                self.page.pop_dialog()
                self.page.navigate(f"/rentals/{rental.id}")

            bottom_sheet = ft.BottomSheet(
                content=ft.Container(
                    padding=20,
                    content=ft.Column(
                        tight=True,
                        spacing=12,
                        controls=[
                            ft.Row(
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                controls=[
                                    ft.Text(
                                        localization.rental_header_status.format(
                                            rental_id=rental.id,
                                            status_label=status_label,
                                        ),
                                        size=18,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.IconButton(ft.Icons.CLOSE, on_click=close_sheet),
                                ],
                            ),
                            ft.Divider(height=1),
                            ft.Text(
                                localization.driver_label.format(
                                    tenant_name=tenant_name
                                ),
                                size=15,
                                weight=ft.FontWeight.W_500,
                            ),
                            ft.Text(
                                localization.phone_label.format(
                                    tenant_phone=tenant_phone
                                ),
                                size=14,
                                color=ft.Colors.GREY_600,
                            ),
                            ft.Text(
                                localization.period_range_label.format(
                                    start_str=start_str, end_str=end_str
                                ),
                                size=14,
                            ),
                            ft.Row(
                                spacing=10,
                                controls=[
                                    ft.Button(
                                        localization.details,
                                        icon=ft.Icons.OPEN_IN_NEW,
                                        style=ft.ButtonStyle(elevation=0.5),
                                        expand=True,
                                        on_click=open_details,
                                    ),
                                ],
                            ),
                        ],
                    ),
                ),
            )
            self.page.show_dialog(bottom_sheet)

        calendar_widget, scroll_to_today = self.build_gantt_calendar(
            cars_list,
            on_empty_cell_click=on_empty_cell_click,
            on_rental_click=open_rental_sheet,
        )

        if not is_mobile:
            metrics_bar = self._build_rentals_metrics(
                cars_list, rentals_list, date.today()
            )
            calendar_content = ft.Column(
                [metrics_bar, calendar_widget],
                spacing=10,
                expand=True,
            )
        else:
            calendar_content = calendar_widget

        list_state: dict[str, object] = {
            "page": 1,
            "search": "",
            "status": "all",  # all | active | completed | cancelled
        }

        rental_cards_col = ft.Column(
            scroll=ft.ScrollMode.AUTO,
            spacing=10,
            expand=True,
        )

        def on_rentals_page_change(new_page: int) -> None:
            list_state["page"] = new_page
            logger.info(f"Rentals list page changed to {new_page}.")
            render_rentals_list_page()
            self.page.update()

        rentals_pagination_bar, update_rentals_pagination = self.build_pagination_bar(
            on_rentals_page_change
        )

        def render_rentals_list_page() -> None:
            items, total_count, db_total_count = self._load_rentals_page(
                page=int(list_state["page"]),
                page_size=RENTALS_PAGE_SIZE,
                search_query=str(list_state["search"]),
                status_filter=str(list_state["status"]),
            )
            total_pages = max(
                1, (total_count + RENTALS_PAGE_SIZE - 1) // RENTALS_PAGE_SIZE
            )
            safe_page = max(1, min(int(list_state["page"]), total_pages))
            list_state["page"] = safe_page

            rental_cards_col.controls.clear()
            if items:
                for r in items:
                    rental_cards_col.controls.append(self.create_rental_card(r))
            else:
                empty_msg = (
                    localization.no_added_rentals
                    if db_total_count == 0
                    else localization.no_rentals_filtered
                )
                rental_cards_col.controls.append(
                    ft.Container(
                        expand=True,
                        alignment=ft.Alignment.CENTER,
                        padding=32,
                        content=ft.Column(
                            alignment=ft.MainAxisAlignment.CENTER,
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=12,
                            controls=[
                                ft.Icon(
                                    ft.Icons.KEY, size=54, color=ft.Colors.GREY_400
                                ),
                                ft.Text(
                                    empty_msg,
                                    size=16,
                                    color=ft.Colors.ON_SURFACE_VARIANT,
                                    text_align=ft.TextAlign.CENTER,
                                ),
                            ],
                        ),
                    )
                )

            update_rentals_pagination(safe_page, total_pages, total_count)

        def on_rentals_search_change(e: ft.ControlEvent) -> None:
            list_state["search"] = e.control.value or ""
            list_state["page"] = 1
            render_rentals_list_page()
            self.page.update()

        def on_rentals_status_change(e: ft.ControlEvent) -> None:
            list_state["status"] = next(iter(e.control.selected), "all")
            list_state["page"] = 1
            render_rentals_list_page()
            self.page.update()

        rentals_search_field = ft.TextField(
            hint_text=localization.search_rentals_hint,
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            on_change=on_rentals_search_change,
        )

        rentals_status_filter = ft.SegmentedButton(
            selected=["all"],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            style=self.compact_segment_style(is_mobile),
            on_change=on_rentals_status_change,
            segments=[
                ft.Segment(
                    value="all",
                    label=ft.Text(
                        localization.all_items,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
                ft.Segment(
                    value="active",
                    label=ft.Text(
                        localization.active_short
                        if is_mobile
                        else localization.active_plural,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
                ft.Segment(
                    value="completed",
                    label=ft.Text(
                        localization.completed_short
                        if is_mobile
                        else localization.completed_plural,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
                ft.Segment(
                    value="cancelled",
                    label=ft.Text(
                        localization.cancelled_short
                        if is_mobile
                        else localization.cancelled_plural,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
            ],
        )

        render_rentals_list_page()

        list_content = ft.Container(
            padding=ft.Padding.symmetric(
                horizontal=4 if is_mobile else 12,
                vertical=4 if is_mobile else 8,
            ),
            expand=True,
            content=ft.Column(
                spacing=6 if is_mobile else 10,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                expand=True,
                controls=[
                    rentals_search_field,
                    rentals_status_filter,
                    rental_cards_col,
                    rentals_pagination_bar,
                ],
            ),
        )

        body_container = ft.Container(content=calendar_content, expand=True)

        today_button = (
            ft.IconButton(
                icon=ft.Icons.TODAY,
                tooltip=localization.today,
                on_click=scroll_to_today,
            )
            if is_mobile
            else ft.TextButton(
                localization.today,
                icon=ft.Icons.TODAY,
                on_click=scroll_to_today,
            )
        )

        def on_view_mode_change(e: ft.ControlEvent) -> None:
            mode = next(iter(e.control.selected), "calendar")
            is_calendar = mode == "calendar"
            body_container.content = calendar_content if is_calendar else list_content
            today_button.visible = is_calendar
            self.page.update()

        mode_toggle = ft.SegmentedButton(
            selected=["calendar"],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            style=self.compact_segment_style(is_mobile),
            on_change=on_view_mode_change,
            segments=[
                ft.Segment(
                    value="calendar",
                    icon=ft.Icon(ft.Icons.CALENDAR_MONTH),
                    label=None if is_mobile else ft.Text(localization.calendar_view),
                ),
                ft.Segment(
                    value="list",
                    icon=ft.Icon(ft.Icons.VIEW_LIST),
                    label=None if is_mobile else ft.Text(localization.list_view),
                ),
            ],
        )

        top_controls_bar = ft.Container(
            padding=ft.Padding.symmetric(
                horizontal=4 if is_mobile else 12,
                vertical=4,
            ),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[today_button, mode_toggle],
            ),
        )

        return ft.View(
            route="/rentals",
            padding=0 if is_mobile else 10,
            navigation_bar=self.get_nav_bar(0),
            data="custom_scroll",
            controls=[
                ft.Column(
                    expand=True,
                    spacing=0,
                    controls=[top_controls_bar, body_container],
                )
            ],
            floating_action_button=fab,
            floating_action_button_location=ft.FloatingActionButtonLocation.END_FLOAT,
        )

    @staticmethod
    def _rental_status_style(rental: Rental, today: date) -> tuple[str, str]:
        """Return (color, localized_label) for a rental bar based on its status."""
        if rental.status == RentalStatus.cancelled:
            return ft.Colors.RED_500, localization.cancelled
        if rental.status == RentalStatus.completed:
            return ft.Colors.BLUE_GREY_500, localization.completed
        start_d = (
            rental.start_date.date()
            if isinstance(rental.start_date, datetime)
            else rental.start_date
        )
        if start_d > today:
            return ft.Colors.BLUE_500, localization.status_upcoming
        return ft.Colors.GREEN_600, localization.active

    def _build_rentals_metrics(
        self, cars: list[Car], rentals: list[Rental], today: date
    ) -> ft.Container:
        """Build the desktop summary metrics row above the Gantt calendar."""
        occupied_car_ids = {
            r.car_id
            for r in rentals
            if r.status == RentalStatus.active
            and r.start_date.date()
            <= today
            <= (r.end_date.date() if r.end_date else today)
        }
        free_cars = sum(
            1
            for c in cars
            if c.status == CarStatus.available and c.id not in occupied_car_ids
        )
        pickups_today = sum(
            1
            for r in rentals
            if r.status != RentalStatus.cancelled and r.start_date.date() == today
        )
        returns_today = sum(
            1
            for r in rentals
            if r.status != RentalStatus.cancelled
            and r.end_date is not None
            and r.end_date.date() == today
        )

        def metric_card(icon: str, label: str, value: int, color: str) -> ft.Container:
            return ft.Container(
                expand=True,
                padding=ft.Padding.symmetric(horizontal=14, vertical=10),
                border_radius=12,
                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                content=ft.Row(
                    spacing=10,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Container(
                            padding=8,
                            border_radius=10,
                            bgcolor=ft.Colors.with_opacity(0.12, color),
                            content=ft.Icon(icon, size=20, color=color),
                        ),
                        ft.Column(
                            spacing=1,
                            expand=True,
                            controls=[
                                ft.Text(
                                    str(value),
                                    size=18,
                                    weight=ft.FontWeight.BOLD,
                                    color=ft.Colors.ON_SURFACE,
                                ),
                                ft.Text(
                                    label,
                                    size=12,
                                    color=ft.Colors.ON_SURFACE_VARIANT,
                                    max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                            ],
                        ),
                    ],
                ),
            )

        return ft.Container(
            padding=ft.Padding.only(left=12, right=12, top=8),
            content=ft.Row(
                spacing=12,
                controls=[
                    metric_card(
                        ft.Icons.DIRECTIONS_CAR_FILLED,
                        localization.free_today,
                        free_cars,
                        ft.Colors.GREEN_600,
                    ),
                    metric_card(
                        ft.Icons.LOGIN,
                        localization.pickups_today,
                        pickups_today,
                        ft.Colors.BLUE_500,
                    ),
                    metric_card(
                        ft.Icons.LOGOUT,
                        localization.returns_today,
                        returns_today,
                        ft.Colors.ORANGE_600,
                    ),
                ],
            ),
        )

    def build_gantt_calendar(
        self,
        cars: list[Car],
        on_empty_cell_click=None,
        on_rental_click=None,
    ) -> tuple[ft.Row, Callable[[ft.ControlEvent | None], Awaitable[None]]]:
        """Строит календарь-шахматку с фиксированными шапкой дат и колонкой авто.

        Returns:
            Кортеж (контрол календаря, асинхронный колбэк прокрутки к сегодняшнему дню).
        """
        calendar_dimensions = self.get_calendar_dimensions()

        DAY_WIDTH = calendar_dimensions["day_width"]
        ROW_HEIGHT = calendar_dimensions["row_height"]
        HEADER_HEIGHT = calendar_dimensions["header_height"]
        LEFT_COL_WIDTH = calendar_dimensions["left_col_width"]
        TITLE_SIZE = calendar_dimensions["title_size"]
        SUBTITLE_SIZE = calendar_dimensions["subtitle_size"]
        BAR_PADDING_V = calendar_dimensions["bar_padding_v"]

        anchor_date = date.today()
        days = [anchor_date + timedelta(days=i) for i in range(-15, 45)]
        window_start = days[0]
        window_end = days[-1]
        total_grid_width = len(days) * DAY_WIDTH
        today_idx = (anchor_date - window_start).days

        # --- 1. УГЛОВОЙ ЗАГОЛОВОК И ШАПКА ДАТ ---
        corner_cell = ft.Container(
            content=ft.Text(localization.vehicle, weight=ft.FontWeight.BOLD, size=13),
            width=LEFT_COL_WIDTH,
            height=HEADER_HEIGHT,
            padding=ft.Padding.only(left=12),
            alignment=ft.Alignment.CENTER_LEFT,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border=ft.Border.only(
                bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                right=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
            ),
        )

        date_headers = []
        for day in days:
            is_today = day == anchor_date
            date_headers.append(
                ft.Container(
                    content=ft.Text(
                        day.strftime("%d.%m"),
                        size=12,
                        color=ft.Colors.WHITE if is_today else None,
                        weight=ft.FontWeight.BOLD if is_today else ft.FontWeight.W_500,
                    ),
                    width=DAY_WIDTH,
                    height=HEADER_HEIGHT,
                    alignment=ft.Alignment.CENTER,
                    bgcolor=ft.Colors.BLUE_400
                    if is_today
                    else ft.Colors.SURFACE_CONTAINER_LOW,
                    border=ft.Border.only(
                        bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                        right=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                    ),
                )
            )

        date_header_stack = ft.Row(
            controls=date_headers,
            spacing=0,
            width=total_grid_width,
            height=HEADER_HEIGHT,
        )

        # --- 2. ЛЕВАЯ КОЛОНКА АВТОМОБИЛЕЙ И ПРАВАЯ СЕТКА ---
        left_column_controls = []
        right_rows = []

        for car in cars:
            left_column_controls.append(
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Text(
                                f"{car.plate_number or '—'} {car.region_code or ''}".strip(),
                                weight=ft.FontWeight.BOLD,
                                size=TITLE_SIZE,
                            ),
                            ft.Text(
                                car.name,
                                color=ft.Colors.GREY_600,
                                size=SUBTITLE_SIZE,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                        ],
                        spacing=2,
                        alignment=ft.MainAxisAlignment.CENTER,
                    ),
                    width=LEFT_COL_WIDTH,
                    height=ROW_HEIGHT,
                    padding=ft.Padding.symmetric(horizontal=12),
                    border=ft.Border.only(
                        bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                        right=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                    ),
                )
            )

            bg_cells = []
            for day in days:
                is_occupied = any(
                    rental.status != RentalStatus.cancelled
                    and rental.start_date.date()
                    <= day
                    <= (rental.end_date.date() if rental.end_date else anchor_date)
                    for rental in car.rentals
                )

                is_today = day == anchor_date
                bg_cells.append(
                    ft.Container(
                        width=DAY_WIDTH,
                        height=ROW_HEIGHT,
                        bgcolor=ft.Colors.with_opacity(0.25, ft.Colors.BLUE_400)
                        if is_today
                        else None,
                        border=ft.Border.only(
                            bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                            right=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                        ),
                        on_click=(
                            (lambda e, cid=car.id, d=day: on_empty_cell_click(cid, d))
                            if not is_occupied and on_empty_cell_click
                            else None
                        ),
                    )
                )

            stack_layers = [ft.Row(controls=bg_cells, spacing=0)]

            for rental in car.rentals:
                r_start = rental.start_date.date()
                r_end = rental.end_date.date() if rental.end_date else anchor_date

                if r_end < window_start or r_start > window_end:
                    continue

                visible_start = max(r_start, window_start)
                visible_end = min(r_end, window_end)

                offset_days = (visible_start - window_start).days
                duration_days = (visible_end - visible_start).days + 1

                tenant_name = (
                    rental.tenant.name if rental.tenant else localization.no_driver
                )
                bar_color, status_label = self._rental_status_style(rental, anchor_date)

                rental_bar = ft.Container(
                    content=ft.Text(
                        tenant_name,
                        color=ft.Colors.WHITE,
                        size=12,
                        weight=ft.FontWeight.W_600,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    left=offset_days * DAY_WIDTH + 2,
                    top=BAR_PADDING_V,
                    width=duration_days * DAY_WIDTH - 4,
                    height=ROW_HEIGHT - BAR_PADDING_V * 2,
                    bgcolor=bar_color,
                    border_radius=8,
                    padding=ft.Padding.symmetric(horizontal=8),
                    alignment=ft.Alignment.CENTER_LEFT,
                    tooltip=f"{tenant_name} • {status_label} ({r_start.strftime('%d.%m')} — {r_end.strftime('%d.%m')})",
                    on_click=lambda e, r=rental: on_rental_click(r),
                )
                stack_layers.append(rental_bar)

            right_rows.append(
                ft.Stack(
                    controls=stack_layers,
                    width=total_grid_width,
                    height=ROW_HEIGHT,
                )
            )

        # Вертикальный скролл авто + строк таблицы (с коалесценцией синхронизации)
        left_cars_scroll = ft.Column(
            controls=left_column_controls,
            spacing=0,
            scroll=ft.ScrollMode.HIDDEN,
            expand=True,
        )

        v_sync: dict[str, float | bool | None] = {"target": None, "in_flight": False}

        async def sync_left_cars(e: ft.OnScrollEvent) -> None:
            v_sync["target"] = e.pixels
            if v_sync["in_flight"]:
                return
            v_sync["in_flight"] = True
            try:
                while v_sync["target"] is not None:
                    offset = v_sync["target"]
                    v_sync["target"] = None
                    await left_cars_scroll.scroll_to(offset=offset, duration=0)
            finally:
                v_sync["in_flight"] = False

        right_rows_vertical_scroll = ft.Column(
            controls=right_rows,
            spacing=0,
            scroll=ft.ScrollMode.AUTO,
            scroll_interval=32,
            on_scroll=sync_left_cars,
            expand=True,
        )

        # Шапка дат и строки таблицы находятся в ОДНОМ горизонтальном скролле,
        # поэтому столбцы дат никогда не разъезжаются со строками
        right_horizontal_scroll = ft.Row(
            controls=[
                ft.Column(
                    width=total_grid_width,
                    spacing=0,
                    controls=[date_header_stack, right_rows_vertical_scroll],
                )
            ],
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )

        left_panel = ft.Column(
            width=LEFT_COL_WIDTH,
            spacing=0,
            controls=[corner_cell, left_cars_scroll],
        )

        right_panel = ft.Container(
            expand=True,
            content=self.wrap_horizontal_scroll(
                right_horizontal_scroll, handle_vertical_wheel=False
            ),
        )

        async def scroll_to_today(e: ft.ControlEvent | None = None) -> None:
            target = max(0.0, (today_idx - 2) * DAY_WIDTH)
            await right_horizontal_scroll.scroll_to(offset=target, duration=300)

        calendar_widget = ft.Row(
            controls=[left_panel, right_panel],
            spacing=0,
            expand=True,
        )
        return calendar_widget, scroll_to_today

    def get_calendar_dimensions(self) -> dict[str, int]:
        """Возвращает размеры сетки календаря в зависимости от ширины экрана."""
        is_mobile = (self.page.width or 1024) < 768

        if is_mobile:
            return {
                "left_col_width": 100,
                "day_width": 44,
                "row_height": 44,
                "header_height": 34,
                "title_size": 11,
                "subtitle_size": 10,
                "bar_padding_v": 4,  # Отступ плашки сверху/снизу (высота плашки 36px)
            }

        # Для компьютера оставляем просторные размеры, как сейчас
        return {
            "left_col_width": 120,
            "day_width": 58,
            "row_height": 54,
            "header_height": 42,
            "title_size": 13,
            "subtitle_size": 11,
            "bar_padding_v": 6,
        }

    def is_car_available(
        self,
        db,
        car_id: int,
        new_start: datetime,
        new_end: datetime,
        exclude_rental_id: int | None = None,
    ) -> tuple[bool, str | None]:
        """Проверяет статус автомобиля и отсутствие пересечений с другими арендами.

        Args:
            db: Активная сессия SQLAlchemy.
            car_id: Идентификатор автомобиля.
            new_start: Дата и время начала новой аренды.
            new_end: Дата и время окончания новой аренды.
            exclude_rental_id: ID редактируемой аренды для исключения из проверки.

        Returns:
            Кортеж (True, None), если машина доступна, или (False, код_ошибки).
        """
        car_status = db.scalar(select(Car.status).where(Car.id == car_id))

        if car_status is None:
            return False, "car_not_found"

        if car_status != CarStatus.available:
            # Вернет конкретный код, например "status_maintenance" или "status_other"
            return False, f"car_status_{car_status.value}"

        conditions = [
            Rental.car_id == car_id,
            Rental.start_date <= new_end,
            or_(Rental.end_date >= new_start, Rental.end_date.is_(None)),
        ]
        if exclude_rental_id is not None:
            conditions.append(Rental.id != exclude_rental_id)

        conflict_id = db.scalar(select(Rental.id).where(and_(*conditions)).limit(1))

        if conflict_id is not None:
            return False, "car_already_rented"

        return True, None

    def build_add_rental_view(
        self, car_id: int | None = None, start_day: datetime | None = None
    ) -> ft.View:
        """Build the rental adding view."""

        with session_factory() as db:
            cars = [
                (car.id, f"{car.name} ({car.plate_number})")
                for car in db.scalars(select(Car)).all()
            ]
            tenants = [
                (t.id, f"{t.name} ({t.phone_number})")
                for t in db.scalars(
                    select(Tenant).where(Tenant.is_archived.is_(False))
                ).all()
            ]

        if not cars or not tenants:
            logger.warning(
                f"Cannot open add_rental view: cars={len(cars)}, tenants={len(tenants)}."
            )
            snack = ft.SnackBar(
                ft.Text(localization.no_cars_or_tenants),
                bgcolor=ft.Colors.RED_500,
                open=True,
            )
            self.page.overlay.append(snack)
            return self.build_rentals_view()

        if car_id is not None and not any(cid == car_id for cid, _ in cars):
            logger.warning(
                f"Preselected car_id={car_id} not found in cars list, falling back to car_id={cars[0][0]}."
            )
            selected_car_id = cars[0][0]
        else:
            selected_car_id = car_id if car_id is not None else cars[0][0]
        car_dropdown = ft.Dropdown(
            options=[ft.DropdownOption(key=str(cid), text=text) for cid, text in cars],
            value=str(selected_car_id),
            width=300,
        )
        tenant_dropdown = ft.Dropdown(
            options=[
                ft.DropdownOption(key=str(tid), text=text) for tid, text in tenants
            ],
            value=str(tenants[0][0]),
            width=300,
        )

        dates_info_text = ft.Text(
            f"{localization.term}: 0 {localization.days}",
            size=16,
            weight=ft.FontWeight.BOLD,
        )
        total_price_text = ft.Text(
            f"{localization.total_to_be_paid}: 0 {localization.currency}",
            size=20,
            weight=ft.FontWeight.BOLD,
            color=ft.Colors.GREEN_700,
        )

        # Одна общая строка ошибки формы (вне period_column, чтобы не пряталась)
        form_error = ft.Text(color=ft.Colors.RED, size=14, visible=False)

        period_field = ft.TextField(
            label=localization.payment_period,
            value="7",
            keyboard_type=ft.KeyboardType.NUMBER,
            on_change=lambda _: recalculate_total(),
        )
        period_column = ft.Column([period_field], spacing=5, visible=False)

        price_field = ft.TextField(
            label=localization.cost_per_week,
            value="0",
            keyboard_type=ft.KeyboardType.NUMBER,
            width=400,
            on_change=lambda _: recalculate_total(),
        )

        notes_field = ft.TextField(
            label=localization.notes,  # добавь ключ в локали
            multiline=True,
            min_lines=2,
            max_lines=4,
            width=400,
        )

        def to_date(value: datetime | date) -> date:
            return value.date() if isinstance(value, datetime) else value

        now = datetime.now()
        start_picker = ft.DatePicker(
            value=start_day or now, on_change=lambda _: on_date_change()
        )
        end_picker = ft.DatePicker(
            value=(start_day or now) + timedelta(days=7),
            on_change=lambda _: on_date_change(),
        )

        start_button = ft.Button(
            f"{localization.start}: {to_date(start_picker.value):%d.%m.%Y}",
            icon=ft.Icons.CALENDAR_MONTH,
            on_click=lambda _: self.page.show_dialog(start_picker),
        )
        end_button = ft.Button(
            f"{localization.end}: {to_date(end_picker.value):%d.%m.%Y}",
            icon=ft.Icons.CALENDAR_MONTH,
            on_click=lambda _: self.page.show_dialog(end_picker),
        )
        manual_date_row = ft.Row(
            [start_button, end_button], alignment=ft.Alignment.CENTER
        )

        def calculate() -> dict | None:
            """Единый расчёт для экрана и для сохранения. None — если ввод некорректен."""
            tariff = tariff_radio.value
            if tariff == "weekly":
                period = 7
            elif tariff == "monthly":
                period = 30  # расчётный месяц = 30 дней
            else:
                raw = period_field.value or ""
                if not raw.isdigit() or int(raw) <= 0:
                    return None
                period = int(raw)

            raw_price = (price_field.value or "").strip()
            if not raw_price.isdigit():
                return None
            price = int(raw_price)

            start = to_date(start_picker.value)
            end = to_date(end_picker.value)
            count = (end - start).days // period  # неполный период отбрасываем
            return {
                "period": period,
                "price": price,
                "count": count,
                "start": start,
                # реальный конец = только полные периоды
                "end": start + timedelta(days=max(count, 0) * period),
                "total": price * max(count, 0),
            }

        def show_error(text: str) -> None:
            form_error.value = text
            form_error.visible = True
            form_error.update()

        def recalculate_total() -> None:
            """Пересчитывает стоимость аренды и проверяет доступность авто на выбранный период."""
            form_error.visible = False
            data = calculate()

            if data is None:
                dates_info_text.value = localization.enter_period
                total_price_text.value = (
                    f"{localization.total_to_be_paid}: 0 {localization.currency}"
                )
            else:
                unit = {
                    "weekly": localization.weeks_short,
                    "monthly": localization.months_short,
                }.get(tariff_radio.value)
                if unit:
                    label = f"{data['count']} {unit}"
                else:
                    label = f"{data['count']} {localization.times_by} {data['period']} {localization.days_short}"
                dates_info_text.value = (
                    f"{localization.term}: {label} "
                    f"({data['start']:%d.%m} - {data['end']:%d.%m})"
                )
                total_price_text.value = f"{localization.total_to_be_paid}: {data['total']:.2f} {localization.currency}"

                if car_dropdown.value and data["count"] >= 1:
                    with session_factory() as db:
                        available, error_code = self.is_car_available(
                            db=db,
                            car_id=int(car_dropdown.value),
                            new_start=data["start"],
                            new_end=data["end"],
                        )
                    if not available:
                        form_error.value = getattr(
                            localization,
                            error_code,
                            localization.car_unavailable,
                        )
                        form_error.visible = True

            form_error.update()
            dates_info_text.update()
            total_price_text.update()

        car_dropdown.on_select = lambda _: recalculate_total()

        def on_date_change() -> None:
            start_button.text = (
                f"{localization.start}: {to_date(start_picker.value):%d.%m.%Y}"
            )
            end_button.text = (
                f"{localization.end}: {to_date(end_picker.value):%d.%m.%Y}"
            )
            start_button.update()
            end_button.update()
            recalculate_total()

        def on_tariff_change(e: ft.ControlEvent) -> None:
            tariff = e.control.value
            if tariff == "weekly":
                price_field.label = localization.cost_per_week
            elif tariff == "monthly":
                price_field.label = localization.cost_per_month
            else:
                price_field.label = localization.cost_per_period
            period_column.visible = tariff == "manually"

            price_field.update()
            period_column.update()
            recalculate_total()

        tariff_radio = ft.RadioGroup(
            content=ft.Column(
                [
                    ft.Radio(value="weekly", label=localization.weekly),
                    ft.Radio(value="monthly", label=localization.monthly),
                    ft.Radio(value="manually", label=localization.manually),
                ],
                alignment=ft.MainAxisAlignment.CENTER,
            ),
            value="weekly",
            on_change=on_tariff_change,
        )

        async def on_click_save(e: ft.ControlEvent) -> None:
            data = calculate()
            if data is None:
                show_error(localization.invalid_input_greater_than_zero)
                return
            if data["count"] < 1:
                show_error(localization.rental_shorter_than_period)  # новый ключ
                return

            car_id = int(car_dropdown.value)
            tenant_id = int(tenant_dropdown.value)
            # Проверка пересечения с существующими арендами этой машины
            try:
                with session_factory() as db:
                    available, error_code = self.is_car_available(
                        db, car_id, data["start"], data["end"]
                    )

                    if not available:
                        logger.warning(
                            f"Rental creation blocked for car_id={car_id}, tenant_id={tenant_id}: {error_code}."
                        )
                        show_error(
                            getattr(
                                localization,
                                error_code,
                                localization.car_unavailable,
                            )
                        )
                        return

                    initial_status = (
                        RentalStatus.completed
                        if data["end"] is not None and data["end"] < date.today()
                        else RentalStatus.active
                    )
                    new_rental = Rental(
                        car_id=car_id,
                        tenant_id=tenant_id,
                        start_date=data["start"],
                        end_date=data["end"],
                        period=data["period"],
                        price_per_period=data["price"],
                        total_cost=data["total"],
                        status=initial_status,
                        notes=notes_field.value or None,
                    )

                    db.add(new_rental)
                    db.commit()
                    db.refresh(new_rental)

                logger.info(
                    f"New RENTAL created. ID: {new_rental.id} (car_id={car_id}, tenant_id={tenant_id})."
                )

                self.get_complete_snack_bar()
                await self.page.push_route("/rentals")
            except Exception:
                logger.exception(
                    f"Failed to create rental for car_id={car_id}, tenant_id={tenant_id}."
                )

        save_button = ft.Button(
            localization.save, icon=ft.Icons.SAVE, on_click=on_click_save
        )

        content = ft.Column(
            [
                ft.Text(
                    f"📋 {localization.add_rental}", size=24, weight=ft.FontWeight.BOLD
                ),
                car_dropdown,
                tenant_dropdown,
                tariff_radio,
                period_column,
                price_field,
                manual_date_row,
                dates_info_text,
                total_price_text,
                notes_field,
                form_error,
                save_button,
                self.get_back_button(),
            ],
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=10,
        )
        return ft.View(
            route="/add_rental",
            navigation_bar=self.get_nav_bar(0),
            controls=[
                ft.Container(content=content, padding=20, alignment=ft.Alignment.CENTER)
            ],
        )

    def build_rental_details_view(self, rental_id: int) -> ft.View:
        """
        Формирует экран детальной информации об аренде.

        Загружает аренду, автомобиль с фотографиями, водителя с аватаром,
        рассчитывает статус, баланс, дату следующего платежа и позволяет удалить аренду.
        """
        with session_factory() as db:
            # Загружаем аренду; если не найдена — показываем уведомление и возвращаем список аренд
            rental = db.get(Rental, rental_id)
            if rental is None:
                logger.warning(
                    f"Rental ID={rental_id} not found when building details view."
                )
                snack = ft.SnackBar(
                    ft.Text(localization.rental_not_found),
                    bgcolor=ft.Colors.RED_500,
                    open=True,
                )
                self.page.overlay.append(snack)
                self.page.update()
                return self.build_rentals_view()

            # Явно подгружаем автомобиль вместе с изображениями, пока сессия открыта
            car_stmt = (
                select(Car)
                .where(Car.id == rental.car_id)
                .options(selectinload(Car.images))
            )
            car = db.scalar(car_stmt)

            # Явно подгружаем водителя вместе с аватаром
            tenant_stmt = (
                select(Tenant)
                .where(Tenant.id == rental.tenant_id)
                .options(selectinload(Tenant.avatar))
            )
            tenant = db.scalar(tenant_stmt)

            # Сумма оплат по текущей аренде
            paid = db.scalar(
                select(func.coalesce(func.sum(Payment.amount), 0)).where(
                    Payment.rental_id == rental.id
                )
            )

            # Считаем начисленную сумму, пока rental привязан к активной сессии
            amount_due = self._amount_due(rental)

            # Копируем нужные значения в словарь до закрытия сессии БД

            # Формируем карточки внутри сессии, чтобы избежать DetachedInstanceError
            # при обращении к car.images и tenant.avatar
        car_card = ft.Card(
            content=ft.Container(
                padding=15,
                border_radius=12,
                on_click=(lambda _, c_id=car.id: self.page.navigate(f"/cars/{c_id}")),
                content=ft.Row(
                    [
                        ft.Icon(
                            ft.Icons.DIRECTIONS_CAR,
                            size=32,
                            color=ft.Colors.PRIMARY,
                        ),
                        ft.Column(
                            [
                                ft.Text(
                                    car.name,
                                    size=16,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                ft.Text(
                                    car.plate_number,
                                    size=14,
                                    color=ft.Colors.ON_SURFACE_VARIANT,
                                ),
                            ],
                            spacing=2,
                            expand=True,
                        ),
                        ft.Icon(
                            ft.Icons.CHEVRON_RIGHT,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                    ],
                    spacing=15,
                ),
            ),
            margin=ft.Margin.only(top=0),
        )

        # ---- Кликабельная карточка водителя ----
        tenant_card = ft.Card(
            content=ft.Container(
                padding=15,
                border_radius=12,
                on_click=(
                    lambda _, t_id=tenant.id: self.page.navigate(f"/tenants/{t_id}")
                ),
                content=ft.Row(
                    [
                        ft.Icon(
                            ft.Icons.PERSON,
                            size=32,
                            color=ft.Colors.PRIMARY,
                        ),
                        ft.Column(
                            [
                                ft.Text(
                                    tenant.name,
                                    size=16,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                ft.Text(
                                    tenant.phone_number,
                                    size=14,
                                    color=ft.Colors.ON_SURFACE_VARIANT,
                                ),
                            ],
                            spacing=2,
                            expand=True,
                        ),
                        ft.Icon(
                            ft.Icons.CHEVRON_RIGHT,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                    ],
                    spacing=15,
                ),
            )
        )

        today = date.today()
        start = rental.start_date.date()
        end = rental.end_date.date() if rental.end_date else None

        # Определяем статус аренды по текущей дате
        if today < start:
            status_text = localization.status_upcoming
            status_color = ft.Colors.BLUE_700
        elif today <= end:
            status_text = localization.status_active
            status_color = ft.Colors.GREEN_700
        else:
            status_text = localization.status_finished
            status_color = ft.Colors.GREY_700

        # Баланс: оплачено минус начислено на сегодня (отрицательное значение = долг)
        balance = paid - amount_due

        # Дата следующего платежа: следующий период после полностью оплаченных
        price = rental.price_per_period
        next_payment = None
        if price > 0 and rental.period > 0 and today <= end:
            paid_periods = paid // price
            candidate = start + timedelta(days=int(paid_periods) * rental.period)
            if candidate < end:
                next_payment = candidate

        def info_row(label: str, value: str, color: str | None = None) -> ft.Row:
            """Создаёт строку формата «Название — Значение» для финансовой карточки."""
            return ft.Row(
                [
                    ft.Text(label, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text(value, weight=ft.FontWeight.BOLD, color=color),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            )

        # Карточка с финансовой информацией
        currency = localization.currency
        balance_color = ft.Colors.GREEN_700 if balance >= 0 else ft.Colors.RED_700
        finance_card = ft.Card(
            content=ft.Container(
                padding=15,
                content=ft.Column(
                    [
                        info_row(localization.status, status_text, status_color),
                        info_row(localization.start, f"{start:%d.%m.%Y}"),
                        info_row(localization.end, f"{end:%d.%m.%Y}"),
                        info_row(
                            localization.balance,
                            f"{balance:+.2f} {currency}",
                            balance_color,
                        ),
                        info_row(
                            localization.total_cost,
                            f"{rental.total_cost:.2f} {currency}",
                        ),
                        info_row(
                            localization.next_payment,
                            f"{next_payment:%d.%m.%Y}" if next_payment else "—",
                        ),
                    ],
                    spacing=8,
                ),
            )
        )

        def save_rental_notes(new_notes: str | None) -> bool:
            try:
                with session_factory() as db:
                    db_rental = db.get(Rental, rental_id)
                    if db_rental is None:
                        logger.warning(
                            f"Rental ID={rental_id} not found while saving notes."
                        )
                        return False
                    db_rental.notes = new_notes
                    db.commit()
                rental.notes = new_notes
                logger.info(f"Updated notes for rental ID={rental_id}.")
                return True
            except Exception:
                logger.exception(f"Failed to save notes for rental ID={rental_id}.")
                return False

        notes_block, persist_notes = self.build_editable_notes_card(
            rental.notes, save_rental_notes
        )

        confirm_word = localization.confirm_word

        def on_confirm_input_change(e: ft.ControlEvent) -> None:
            is_ready = (confirm_input.value or "").strip() == confirm_word
            if confirm_btn.disabled == is_ready:
                confirm_btn.disabled = not is_ready
                confirm_btn.update()

        confirm_input = ft.TextField(
            hint_text=confirm_word,
            on_change=on_confirm_input_change,
        )

        async def confirm_delete(e: ft.ControlEvent) -> None:
            """Удаляет аренду из базы данных после подтверждения и возвращает к списку."""
            if (confirm_input.value or "").strip() != confirm_word:
                logger.warning(
                    f"Rental ID={rental_id} deletion rejected: confirmation word mismatch."
                )
                return
            try:
                with session_factory() as db:
                    rental_to_delete = db.get(Rental, rental_id)
                    if rental_to_delete:
                        db.delete(rental_to_delete)
                        db.commit()
                        logger.info(f"Rental ID={rental_id} deleted.")
                    else:
                        logger.warning(
                            f"Rental ID={rental_id} not found during deletion."
                        )
                self.page.pop_dialog()
                self.page.overlay.append(
                    self.build_snack_bar(localization.rental_deleted)
                )
                await self.page.push_route("/rentals")
            except Exception:
                logger.exception(f"Failed to delete rental ID={rental_id}.")

        def close_dialog(e: ft.ControlEvent) -> None:
            """Закрывает диалоговое окно подтверждения удаления."""
            self.page.pop_dialog()

        confirm_btn = ft.TextButton(
            localization.yes,
            on_click=confirm_delete,
            disabled=True,
            style=ft.ButtonStyle(color=ft.Colors.RED_500),
        )

        delete_dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(localization.delete_rental_title),
            content=ft.Column(
                [
                    ft.Text(
                        f"{localization.delete_rental_message.format(rental_id=rental_id)} "
                        f"{localization.confirm_action_hint.format(confirm_word=confirm_word)}"
                    ),
                    confirm_input,
                ],
                tight=True,
                spacing=12,
            ),
            actions=[
                ft.TextButton(localization.cancel, on_click=close_dialog),
                confirm_btn,
            ],
        )

        def open_delete_dialog(e: ft.ControlEvent) -> None:
            confirm_input.value = ""
            confirm_btn.disabled = True
            self.page.show_dialog(delete_dialog)

        delete_button = ft.Button(
            localization.delete,
            icon=ft.Icons.DELETE,
            bgcolor=ft.Colors.RED_500,
            color=ft.Colors.WHITE,
            on_click=open_delete_dialog,
        )

        add_payment_button = ft.Button(
            localization.accept_payment,
            icon=ft.Icons.PAYMENTS_OUTLINED,
            on_click=lambda _: self.page.navigate(f"/add_payment/{rental_id}"),
        )

        content = ft.Column(
            [
                car_card,
                tenant_card,
                finance_card,
                notes_block,
            ],
            spacing=15,
            margin=ft.Margin.only(top=0),
        )

        async def handle_back(e: ft.ControlEvent) -> None:
            persist_notes()
            await self.go_back(e)

        return ft.View(
            route=f"/rentals/{rental_id}",
            navigation_bar=self.get_nav_bar(0),
            scroll=ft.ScrollMode.AUTO,
            controls=[
                ft.AppBar(
                    title=ft.Text(f"{localization.rental} #{rental_id}"),
                    leading=ft.IconButton(ft.Icons.ARROW_BACK, on_click=handle_back),
                ),
                ft.Container(content=content, padding=20),
                ft.Row(
                    [add_payment_button, delete_button],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    margin=ft.Margin.only(left=5, right=5, bottom=10, top=5),
                ),
            ],
        )

    @staticmethod
    def _amount_due(rental: Rental) -> int:
        """Amount that should have been paid by today under the rental tariff.

        Counts every period that has already started, capped by the rental term.
        """
        today = date.today()
        start = (
            rental.start_date.date()
            if isinstance(rental.start_date, datetime)
            else rental.start_date
        )
        end = (
            rental.end_date.date()
            if isinstance(rental.end_date, datetime)
            else rental.end_date
        )
        if today < start or rental.period <= 0:
            return 0
        total_periods = max((end - start).days // rental.period, 0)
        started = (today - start).days // rental.period + 1
        return rental.price_per_period * min(started, total_periods)
