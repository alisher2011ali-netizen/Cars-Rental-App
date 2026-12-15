import logging
from datetime import date, datetime, timedelta

import flet as ft
from core.models import Car, Payment, Rental, Tenant, session_factory
from services.localization import localization
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload
from ui.builders.base import Builder

logger = logging.getLogger(__name__)

RENTAL_COLORS = [
    "blue400",
    ft.Colors.GREEN_400,
    ft.Colors.AMBER_400,
    ft.Colors.PURPLE_400,
    ft.Colors.CYAN_400,
]


class RentalBuilder(Builder):
    """Build UI views for RENTALS."""

    def build_rentals_view(self) -> ft.View:
        """Build the rentals list view."""
        with session_factory() as db:
            stmt = select(Car).options(
                selectinload(Car.rentals).joinedload(Rental.tenant),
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

        rentals_table = self.build_gantt_calendar(cars_list)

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
        on_rental_click=None,
        on_empty_cell_click=None,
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
        DAY_WIDTH = 54
        ROW_HEIGHT = 52
        HEADER_HEIGHT = 40
        LEFT_COL_WIDTH = 120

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
                                car.name,
                                weight=ft.FontWeight.BOLD,
                                size=13,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                            ft.Text(
                                f"{car.plate_number} {car.region_code}",
                                size=11,
                                color=ft.Colors.GREY_600,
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

        left_panel = ft.Column(controls=left_column_controls, spacing=0)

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
                    bgcolor=ft.Colors.RED_400 if is_today else None,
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
                is_today = day == anchor_date
                bg_cells.append(
                    ft.Container(
                        width=DAY_WIDTH,
                        height=ROW_HEIGHT,
                        bgcolor=ft.Colors.RED_200 if is_today else None,
                        border=ft.Border.only(
                            bottom=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                            right=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT),
                        ),
                        on_click=(
                            lambda e, c=car, d=day: (
                                on_empty_cell_click(c, d)
                                if on_empty_cell_click
                                else None
                            )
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
                    on_click=(
                        lambda e, r=rental: (
                            on_rental_click(r) if on_rental_click else None
                        )
                    ),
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

    def build_add_rental_view(self) -> ft.View:
        """Build the rental adding view."""

        with session_factory() as db:
            cars = [
                (car.id, f"{car.name} ({car.plate_number})")
                for car in db.scalars(select(Car)).all()
            ]
            tenants = [
                (t.id, f"{t.name} ({t.phone_number})")
                for t in db.scalars(select(Tenant)).all()
            ]

        if not cars or not tenants:
            snack = ft.SnackBar(
                ft.Text(localization.no_cars_or_tenants),
                bgcolor=ft.Colors.RED_500,
                open=True,
            )
            self.page.overlay.append(snack)
            return self.build_rentals_view()

        car_dropdown = ft.Dropdown(
            options=[ft.DropdownOption(key=str(cid), text=text) for cid, text in cars],
            value=str(cars[0][0]),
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
        start_picker = ft.DatePicker(value=now, on_change=lambda _: on_date_change())
        end_picker = ft.DatePicker(
            value=now + timedelta(days=7), on_change=lambda _: on_date_change()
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
            [start_button, end_button], alignment=ft.MainAxisAlignment.CENTER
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
            period_column.visible = tariff == "custom"

            price_field.update()
            period_column.update()
            recalculate_total()

        tariff_radio = ft.RadioGroup(
            content=ft.Column(
                [
                    ft.Radio(value="weekly", label=localization.weekly),
                    ft.Radio(value="monthly", label=localization.monthly),
                    ft.Radio(value="custom", label=localization.another_term),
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
            with session_factory() as db:
                clash = db.scalars(
                    select(Rental).where(
                        Rental.car_id == car_id,
                        Rental.start_date < data["end"],
                        Rental.end_date > data["start"],
                    )
                ).first()

                if clash:
                    show_error(localization.car_already_rented)  # новый ключ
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

            logger.info(f"New RENTAL created. ID: {new_rental.id}")

            self.get_complete_snack_bar()
            await self.page.push_route("/rentals")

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
        """Construct the rental details view."""
        with session_factory() as db:
            rental = db.get(Rental, rental_id)
            if rental is None:
                snack = ft.SnackBar(
                    ft.Text(localization.rental_not_found),  # новый ключ
                    bgcolor=ft.Colors.RED_500,
                    open=True,
                )
                self.page.overlay.append(snack)
                return self.build_rentals_view()

            car = db.get(Car, rental.car_id)
            stmt = (
                select(Tenant)
                .where(Tenant.id == rental.tenant_id)
                .options(joinedload(Tenant.avatar))
            )
            tenant = db.scalar(stmt)

            # ASSUMPTION: модель платежей Payment с полями rental_id, tenant_id, amount
            paid = db.scalar(
                select(func.coalesce(func.sum(Payment.amount), 0)).where(
                    Payment.rental_id == rental.id
                )
            )

            # Долг водителя = сумма долгов по всем его арендам
            tenant_rentals = db.scalars(
                select(Rental).where(Rental.tenant_id == tenant.id)
            ).all()
            tenant_debt = 0
            for r in tenant_rentals:
                r_paid = db.scalar(
                    select(func.coalesce(func.sum(Payment.amount), 0)).where(
                        Payment.rental_id == r.id
                    )
                )
                tenant_debt += max(self._amount_due(r) - r_paid, 0)

            # Забираем всё нужное в простые значения, пока сессия открыта
            data = {
                "car_name": f"{car.name}",
                "plate": car.plate_number,
                "images": car.images,  # ASSUMPTION: имя поля с фото
                "tenant_name": tenant.name,
                "tenant_phone": tenant.phone_number,
                "start": rental.start_date,
                "end": rental.end_date,
                "period": rental.period,
                "price": rental.price_per_period,
                "total": rental.total_cost,
                "notes": rental.notes,
                "car_id": car.id,
                "tenant_id": tenant.id,
            }

        today = date.today()
        start = (
            data["start"].date()
            if isinstance(data["start"], datetime)
            else data["start"]
        )
        end = data["end"].date() if isinstance(data["end"], datetime) else data["end"]

        # Статус по датам
        if today < start:
            status_text, status_color = localization.status_upcoming, ft.Colors.BLUE_700
        elif today <= end:
            status_text, status_color = localization.status_active, ft.Colors.GREEN_700
        else:
            status_text, status_color = localization.status_finished, ft.Colors.GREY_700

        # Баланс: оплачено минус начислено на сегодня (минус = долг)
        balance = paid - self._amount_due(rental)

        # Дата следующего платежа: следующий период после полностью оплаченных
        next_payment = None
        if data["price"] > 0 and today <= end:
            paid_periods = paid // data["price"]
            candidate = start + timedelta(days=(int(paid_periods)) * data["period"])
            if candidate < end:
                next_payment = candidate

        def info_row(label: str, value: str, color: str | None = None) -> ft.Row:
            return ft.Row(
                [
                    ft.Text(label, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text(value, weight=ft.FontWeight.BOLD, color=color),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            )

        # ---- Карточка автомобиля ----
        car_card = self.create_car_card(car, car.images)

        # car_card = ft.Card(
        #     content=ft.Container(
        #         padding=15,
        #         on_click=lambda _: self.page.run_task(
        #             self.page.push_route, f"/cars/{data['car_id']}"
        #         ),
        #         content=ft.Row(
        #             [
        #                 ft.Image(
        #                     src=data["photo"],
        #                     width=90,
        #                     height=90,
        #                     fit=ft.BoxFit.COVER,
        #                     border_radius=10,
        #                     error_content=ft.Icon(ft.Icons.DIRECTIONS_CAR, size=48),
        #                 )
        #                 if data["photo"]
        #                 else ft.Icon(ft.Icons.DIRECTIONS_CAR, size=48),
        #                 ft.Column(
        #                     [
        #                         ft.Text(
        #                             data["car_name"],
        #                             size=18,
        #                             weight=ft.FontWeight.BOLD,
        #                         ),
        #                         ft.Text(data["plate"], size=16),
        #                     ],
        #                     spacing=4,
        #                 ),
        #             ],
        #             spacing=15,
        #         ),
        #     )
        # )

        # ---- Карточка водителя ----
        tenant_card = self.create_tenant_card(tenant)

        # debt_color = ft.Colors.RED_700 if tenant_debt > 0 else ft.Colors.GREEN_700
        # tenant_card = ft.Card(
        #     content=ft.Container(
        #         padding=15,
        #         content=ft.Column(
        #             [
        #                 ft.Row(
        #                     [
        #                         ft.Icon(ft.Icons.PERSON, size=32),
        #                         ft.Text(
        #                             data["tenant_name"],
        #                             size=18,
        #                             weight=ft.FontWeight.BOLD,
        #                         ),
        #                     ]
        #                 ),
        #                 ft.TextButton(
        #                     data["tenant_phone"],
        #                     icon=ft.Icons.PHONE,
        #                     url=f"tel:{data['tenant_phone']}",
        #                 ),
        #                 info_row(
        #                     localization.current_debt,  # новый ключ
        #                     f"{tenant_debt:.2f} {localization.currency}",
        #                     debt_color,
        #                 ),
        #             ],
        #             spacing=6,
        #         ),
        #     )
        # )

        # ---- Финансы ----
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
                            localization.balance,  # новый ключ
                            f"{balance:+.2f} {localization.currency}",
                            balance_color,
                        ),
                        info_row(
                            localization.total_cost,  # новый ключ
                            f"{data['total']:.2f} {localization.currency}",
                        ),
                        info_row(
                            localization.next_payment,  # новый ключ
                            f"{next_payment:%d.%m.%Y}" if next_payment else "—",
                        ),
                    ],
                    spacing=8,
                ),
            )
        )

        notes_block = (
            ft.Text(data["notes"], italic=True) if data["notes"] else ft.Container()
        )

        # ---- Удаление с подтверждением ----
        async def confirm_delete(e: ft.ControlEvent) -> None:
            with session_factory() as db:
                rental_to_delete = db.get(Rental, rental_id)
                if rental_to_delete:
                    db.delete(rental_to_delete)
                    db.commit()

            self.page.pop_dialog()
            self.get_complete_snack_bar()
            await self.page.push_route("/rentals")

        def close_dialog(e: ft.ControlEvent) -> None:
            self.page.pop_dialog()

        delete_dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(localization.delete_rental_title),  # новый ключ
            content=ft.Text(localization.delete_rental_confirm),  # новый ключ
            actions=[
                ft.TextButton(localization.cancel, on_click=close_dialog),
                ft.TextButton(
                    localization.delete,
                    on_click=confirm_delete,
                    style=ft.ButtonStyle(color=ft.Colors.RED_500),
                ),
            ],
        )

        delete_button = ft.Button(
            localization.delete,
            icon=ft.Icons.DELETE,
            bgcolor=ft.Colors.RED_500,
            color=ft.Colors.WHITE,
            on_click=lambda _: self.page.show_dialog(delete_dialog),
        )

        content = ft.Column(
            [
                ft.Text(
                    f"📋 {localization.rental}", size=24, weight=ft.FontWeight.BOLD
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
