import logging
from datetime import date, datetime, time, timedelta

import flet as ft
from core.models import Car, CarStatus, Payment, Rental, Tenant, session_factory
from services.localization import localization
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import selectinload
from ui.builders.base import Builder

logger = logging.getLogger(__name__)

RENTAL_COLORS = [
    "blue400",
    "green400",
    "amber400",
    "purple400",
    "cyan400",
]


class RentalBuilder(Builder):
    """Build UI views for RENTALS."""

    def build_rentals_view(self) -> ft.View:
        """Build the rentals list view."""
        with session_factory() as db:
            stmt = select(Car).options(
                selectinload(Car.rentals).selectinload(Rental.tenant),
                selectinload(Car.images),
            )
            cars_list = db.scalars(stmt).all()

        fab = self.build_fab("/add_rental", localization.add_rental)
        title = ft.AppBar(
            leading=ft.Icon(
                icon=ft.Icons.KEY,
                size=40,
                color=ft.Colors.ON_SURFACE_VARIANT,
            ),
            title=ft.Text(
                localization.rentals,
                size=30,
                weight=ft.FontWeight.BOLD,
            ),
        )

        if not cars_list:
            return self.build_not_data_view(
                title=title,
                icon=ft.Icon(
                    ft.Icons.KEY,
                    size=60,
                    color=ft.Colors.GREY_400,
                    align=ft.Alignment.CENTER,
                ),
                text=localization.no_rentals_history,
                button_text=localization.add_rental,
                button_route="/add_rental",
                route="/rental",
                nav_bar_idx=0,
                fab=fab,
            )

        def on_empty_cell_click(car_id: int, start_day: date):
            start_day = datetime.combine(start_day, time.min)
            self.page.navigate(f"/add_rental/{car_id}/{start_day.isoformat()}")

        def open_rental_sheet(rental: Rental, on_edit_callback=None) -> None:
            """Открывает всплывающую снизу панель с информацией об аренде.

            Args:
                page: Текущая страница Flet.
                rental: Объект модели Rental с загруженным водителем и машиной.
                on_edit_callback: Функция перехода к полному редактированию аренды.
            """
            tenant_name = rental.tenant.name if rental.tenant else "Не указан"
            tenant_phone = rental.tenant.phone_number if rental.tenant else "—"
            start_str = rental.start_date.strftime("%d.%m.%Y")
            end_str = (
                rental.end_date.strftime("%d.%m.%Y")
                if rental.end_date
                else "Открытая дата"
            )

            def close_sheet(e):
                """Закрывает всплывающую панель."""
                self.page.pop_dialog()

            def handle_edit(e):
                """Закрывает панель и открывает форму редактирования."""
                self.page.pop_dialog()
                # on_edit_callback(rental)

            bottom_sheet = ft.BottomSheet(
                content=ft.Container(
                    padding=20,
                    content=ft.Column(
                        tight=True,  # Шторка подстроится ровно под высоту контента
                        spacing=12,
                        controls=[
                            ft.Row(
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                controls=[
                                    ft.Text(
                                        "Детали аренды",
                                        size=18,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.IconButton(ft.Icons.CLOSE, on_click=close_sheet),
                                ],
                            ),
                            ft.Divider(height=1),
                            ft.Text(
                                f"Водитель: {tenant_name}",
                                size=15,
                                weight=ft.FontWeight.W_500,
                            ),
                            ft.Text(
                                f"Телефон: {tenant_phone}",
                                size=14,
                                color=ft.Colors.GREY_600,
                            ),
                            ft.Text(f"Период: {start_str} — {end_str}", size=14),
                            ft.Row(
                                spacing=10,
                                controls=[
                                    ft.Button(
                                        "Редактировать",
                                        icon=ft.Icons.EDIT,
                                        style=ft.ButtonStyle(elevation=0.5),
                                        expand=True,
                                        on_click=handle_edit,
                                    ),
                                ],
                            ),
                        ],
                    ),
                ),
            )
            self.page.show_dialog(bottom_sheet)

        rentals_table = self.build_gantt_calendar(
            cars_list,
            on_empty_cell_click=on_empty_cell_click,
            on_rental_click=open_rental_sheet,
        )
        return ft.View(
            route="/rentals",
            navigation_bar=self.get_nav_bar(0),
            controls=[title, rentals_table],
            floating_action_button=fab,
            floating_action_button_location=ft.FloatingActionButtonLocation.END_FLOAT,
        )

    def build_gantt_calendar(
        self,
        cars: list[Car],
        on_empty_cell_click=None,
        on_rental_click=None,
    ) -> ft.Row:
        """Строит календарь-шахматку со сплошными плашками аренд и фиксированной левой колонкой.

        Args:
            cars: Список объектов машин с загруженными арендами и водителями.
            on_rental_click: Колбэк при нажатии на плашку аренды (принимает объект rental).
            on_empty_cell_click: Колбэк при нажатии на пустой день (принимает car и date).

        Returns:
            Контейнер Row с фиксированной левой колонкой и скроллируемой сеткой.
        """
        # Жесткие константы размеров — залог ровного совпадения сетки и плашек
        calendar_dimensions = self.get_calendar_dimensions()

        DAY_WIDTH = calendar_dimensions["day_width"]
        ROW_HEIGHT = calendar_dimensions["row_height"]
        HEADER_HEIGHT = calendar_dimensions["header_height"]
        LEFT_COL_WIDTH = calendar_dimensions["left_col_width"]
        TITLE_SIZE = calendar_dimensions["title_size"]
        SUBTITLE_SIZE = calendar_dimensions["subtitle_size"]

        anchor_date = date.today()
        days = [anchor_date + timedelta(days=i) for i in range(-15, 45)]
        window_start = days[0]
        window_end = days[-1]
        total_grid_width = len(days) * DAY_WIDTH

        # --- 1. ЛЕВАЯ ФИКСИРОВАННАЯ КОЛОНКА (МАШИНЫ) ---
        left_column_controls = [
            # Заголовок левой колонки
            ft.Container(
                content=ft.Text("Автомобиль", weight=ft.FontWeight.BOLD, size=13),
                width=LEFT_COL_WIDTH,
                height=HEADER_HEIGHT,
                padding=ft.Padding.only(left=12),
                alignment=ft.Alignment.CENTER_LEFT,
                border=ft.Border.only(
                    bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                    right=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                ),
            )
        ]

        for car in cars:
            left_column_controls.append(
                ft.Container(
                    content=ft.Column(
                        [
                            ft.Text(
                                f"{car.plate_number} {car.region_code}",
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

        left_panel = ft.Column(
            controls=left_column_controls, spacing=0, margin=ft.Margin.only(left=0)
        )

        # --- 2. ПРАВАЯ СКРОЛЛИРУЕМАЯ СЕТКА (ДАТЫ И ПЛАШКИ) ---
        # Шапка с датами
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
                    bgcolor=ft.Colors.BLUE_400 if is_today else None,
                    border=ft.Border.only(
                        bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                        right=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                    ),
                )
            )

        right_rows = [ft.Row(controls=date_headers, spacing=0)]

        # Строки машин со сплошными плашками
        for car in cars:
            # Нижний слой: пустые ячейки сетки
            bg_cells = []
            for day in days:
                is_occupied = any(
                    rental.start_date.date()
                    <= day
                    <= (rental.end_date.date() if rental.end_date else anchor_date)
                    for rental in car.rentals
                )

                is_today = day == anchor_date
                bg_cells.append(
                    ft.Container(
                        width=DAY_WIDTH,
                        height=ROW_HEIGHT,
                        bgcolor=ft.Colors.with_opacity(0.3, ft.Colors.BLUE_400)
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

            # Верхний слой: сплошные плашки аренд
            for rental in car.rentals:
                r_start = rental.start_date.date()
                r_end = rental.end_date.date() if rental.end_date else anchor_date

                # Пропускаем аренды, которые полностью за пределами окна календаря
                if r_end < window_start or r_start > window_end:
                    continue

                # Обрезаем края плашки по границам видимого окна
                visible_start = max(r_start, window_start)
                visible_end = min(r_end, window_end)

                offset_days = (visible_start - window_start).days
                duration_days = (visible_end - visible_start).days + 1

                tenant_name = rental.tenant.name if rental.tenant else "Без водителя"
                if not rental.color:
                    with session_factory() as db:
                        rental.color = RENTAL_COLORS[rental.id % len(RENTAL_COLORS)]
                        db.commit()

                bar_color = rental.color

                rental_bar = ft.Container(
                    content=ft.Text(
                        tenant_name,
                        color=ft.Colors.WHITE,
                        size=12,
                        weight=ft.FontWeight.W_600,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    ),
                    # Отступ сверху/снизу по 6px (высота плашки 40px при строке 52px)
                    left=offset_days * DAY_WIDTH + 2,
                    top=6,
                    width=duration_days * DAY_WIDTH - 4,
                    height=ROW_HEIGHT - 12,
                    bgcolor=bar_color,
                    border_radius=8,
                    padding=ft.Padding.symmetric(horizontal=8),
                    alignment=ft.Alignment.CENTER_LEFT,
                    tooltip=f"{tenant_name} ({r_start.strftime('%d.%m')} — {r_end.strftime('%d.%m')})",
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

        # Оборачиваем правую сетку в горизонтальный скролл
        scrollable_grid = ft.Row(
            controls=[ft.Column(controls=right_rows, spacing=0)],
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )

        # Общий вертикальный скролл для синхронной прокрутки машин и сетки вниз
        return ft.Row(
            controls=[left_panel, scrollable_grid],
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.START,
        )

    def get_calendar_dimensions(self) -> dict[str, int]:
        """Возвращает размеры сетки календаря в зависимости от ширины экрана."""
        is_mobile = self.page.width < 768

        if is_mobile:
            return {
                "left_col_width": 90,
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

        car_dropdown = ft.Dropdown(
            options=[ft.DropdownOption(key=str(cid), text=text) for cid, text in cars],
            value=str(car_id or cars[0][0]),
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

                if car_dropdown.value:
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
                            localization.car_unavailable,  # запасной текст по умолчанию
                        )
                        form_error.visible = True
                        show_error("Машина уже в аренде.")

            form_error.update()
            dates_info_text.update()
            total_price_text.update()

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
                        form_error.value = getattr(
                            localization,
                            error_code,
                            localization.car_unavailable,  # запасной текст по умолчанию
                        )
                        form_error.visible = True
                        return

                    new_rental = Rental(
                        car_id=car_id,
                        tenant_id=tenant_id,
                        start_date=data["start"],
                        end_date=data["end"],
                        period=data["period"],
                        price_per_period=data["price"],
                        total_cost=data["total"],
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
                logger.warning(f"Rental ID={rental_id} not found when building details view.")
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
            )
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

        notes_block = (
            ft.Text(rental.notes, italic=True) if rental.notes else ft.Container()
        )

        confirm_word = "ПОДТВЕРДИТЬ"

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
                self.page.overlay.append(self.build_snack_bar("Аренда удалена"))
                await self.page.push_route("/rentals")
            except Exception:
                logger.exception(f"Failed to delete rental ID={rental_id}.")

        def close_dialog(e: ft.ControlEvent) -> None:
            """Закрывает диалоговое окно подтверждения удаления."""
            self.page.pop_dialog()

        confirm_btn = ft.TextButton(
            "Да",
            on_click=confirm_delete,
            disabled=True,
            style=ft.ButtonStyle(color=ft.Colors.RED_500),
        )

        delete_dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Удалить аренду?"),
            content=ft.Column(
                [
                    ft.Text(
                        f"Аренда #{rental_id} будет удалена без возможности восстановления. "
                        f'Для подтверждения введите "{confirm_word}" и нажмите «Да».'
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
            "Удалить аренду",
            icon=ft.Icons.DELETE,
            bgcolor=ft.Colors.RED_500,
            color=ft.Colors.WHITE,
            on_click=open_delete_dialog,
        )

        content = ft.Column(
            [
                ft.AppBar(
                    leading=ft.Icons.ARROW_BACK,
                    title=ft.Text(
                        localization.rental,
                        size=24,
                        weight=ft.FontWeight.BOLD,
                    ),
                ),
                car_card,
                tenant_card,
                finance_card,
                notes_block,
                delete_button,
            ],
            spacing=15,
        )

        return ft.View(
            route=f"/rentals/{rental_id}",
            navigation_bar=self.get_nav_bar(0),
            scroll=ft.ScrollMode.AUTO,
            controls=[ft.Container(content=content, padding=20)],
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
