import inspect
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from decimal import Decimal, InvalidOperation

import flet as ft
from core.models import (
    Car,
    CarStatus,
    Payment,
    PaymentType,
    Rental,
    RentalStatus,
    Tenant,
    session_factory,
)
from services.localization import localization
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from ui.builders.base import Builder

logger = logging.getLogger(__name__)

CAR_EXPENSE_CATEGORIES = [
    "Ремонт",
    "Диагностика",
    "Бензин",
    "Мойка",
    "ТО / Расходники",
    "Страховка",
    "Другое",
]

TENANT_EXPENSE_CATEGORIES = [
    "Штраф",
    "Аванс",
    "Компенсация",
    "Возврат залога",
    "Другое",
]

GENERAL_EXPENSE_CATEGORIES = [
    "Аренда офиса",
    "Налоги",
    "Реклама",
    "Связь",
    "Другое",
]


class FinanceBuilder(Builder):
    """Build UI views for PAYMENTS."""

    @staticmethod
    def _format_money(value: Decimal) -> str:
        """Format Decimal amount without trailing redundant decimal zeros."""
        text = f"{value:.2f}".rstrip("0").rstrip(".")
        return text or "0"

    @staticmethod
    def _load_payments() -> list[Payment]:
        """Load payments ordered newest first with linked entities."""
        with session_factory() as db:
            stmt = (
                select(Payment)
                .options(
                    selectinload(Payment.rental).selectinload(Rental.car),
                    selectinload(Payment.rental).selectinload(Rental.tenant),
                    selectinload(Payment.car),
                    selectinload(Payment.tenant),
                )
                .order_by(Payment.date.desc(), Payment.id.desc())
            )
            return list(db.scalars(stmt).all())

    def build_finances_view(self) -> ft.View:
        """Build the payments list view (with a fixed quick-add panel on desktop)."""
        payments_list = self._load_payments()
        is_mobile = (self.page.width or 1024) < 768

        title = ft.AppBar(
            leading=ft.Icon(
                icon=ft.Icons.ATTACH_MONEY,
                size=34,
                color=ft.Colors.ON_SURFACE_VARIANT,
            ),
            title=ft.Text(
                localization.finances,
                size=26 if is_mobile else 30,
                weight=ft.FontWeight.BOLD,
            ),
        )
        fab = (
            self.build_fab("/add_payment", localization.add_operation)
            if is_mobile
            else None
        )

        file_picker = ft.FilePicker()

        async def pick_pdf_click(e: ft.ControlEvent) -> None:
            try:
                files = await file_picker.pick_files(
                    allow_multiple=False,
                    file_type=ft.FilePickerFileType.CUSTOM,
                    allowed_extensions=["pdf"],
                )
                if not files:
                    return
                file = files[0]
                # Refresh current view only on successful parse to reflect newly created transactions
                if self.connector.save_statement(file.path):
                    logger.info(f"Statement imported successfully from '{file.path}'.")
                    if is_mobile:
                        await self.page.push_route("/finances")
                    else:
                        refresh_payments_list()
                else:
                    logger.warning(f"Failed to import statement from '{file.path}'.")
            except Exception:
                logger.exception(
                    "An error occurred while picking or importing PDF statement."
                )

        upload_button = ft.Button(
            localization.upload_statement,
            icon=ft.Icons.UPLOAD_FILE,
            on_click=pick_pdf_click,
            align=ft.Alignment.TOP_RIGHT,
        )

        if is_mobile:
            if not payments_list:
                return self.build_not_data_view(
                    title=ft.Column([title, upload_button]),
                    icon=ft.Icon(
                        ft.Icons.ATTACH_MONEY,
                        size=60,
                        color=ft.Colors.GREY_400,
                        align=ft.Alignment.CENTER,
                    ),
                    text=localization.no_operations_history,
                    button_text=localization.add_operation,
                    button_route="/add_payment",
                    route="/finances",
                    nav_bar_idx=3,
                    fab=fab,
                )

            payments_content = ft.Container(
                content=ft.Column(
                    [
                        upload_button,
                        *[self.create_payment_card(p) for p in payments_list],
                    ],
                    spacing=12,
                ),
                padding=12,
                expand=True,
            )

            return ft.View(
                route="/finances",
                navigation_bar=self.get_nav_bar(3),
                controls=[title, payments_content],
                floating_action_button=fab,
                floating_action_button_location=ft.FloatingActionButtonLocation.END_FLOAT,
            )

        # --- Десктопный режим: слева список операций, справа постоянная форма ---
        payments_cards_col = ft.Column(
            spacing=10,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )

        def render_payments_cards(items: list[Payment]) -> None:
            payments_cards_col.controls.clear()
            if items:
                for p in items:
                    payments_cards_col.controls.append(self.create_payment_card(p))
            else:
                payments_cards_col.controls.append(
                    ft.Container(
                        padding=32,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Column(
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=10,
                            controls=[
                                ft.Icon(
                                    ft.Icons.ATTACH_MONEY,
                                    size=52,
                                    color=ft.Colors.GREY_400,
                                ),
                                ft.Text(
                                    localization.no_operations_history,
                                    size=16,
                                    color=ft.Colors.ON_SURFACE_VARIANT,
                                    text_align=ft.TextAlign.CENTER,
                                ),
                            ],
                        ),
                    )
                )

        def refresh_payments_list() -> None:
            render_payments_cards(self._load_payments())
            self.page.update()

        render_payments_cards(payments_list)

        left_panel = ft.Container(
            expand=True,
            padding=ft.Padding.only(left=16, top=12, bottom=12),
            content=ft.Column(
                spacing=12,
                expand=True,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Text(
                                "История операций",
                                size=18,
                                weight=ft.FontWeight.BOLD,
                            ),
                            upload_button,
                        ],
                    ),
                    payments_cards_col,
                ],
            ),
        )

        def on_desktop_saved() -> None:
            self.page.overlay.append(self.get_complete_snack_bar())
            refresh_payments_list()

        right_panel = ft.Container(
            width=420,
            padding=ft.Padding.only(right=16, top=12, bottom=12),
            content=ft.Column(
                scroll=ft.ScrollMode.AUTO,
                controls=[self.build_payment_form(on_saved=on_desktop_saved)],
            ),
        )

        return ft.View(
            route="/finances",
            appbar=title,
            navigation_bar=self.get_nav_bar(3),
            data="custom_scroll",
            controls=[
                ft.Row(
                    expand=True,
                    spacing=16,
                    vertical_alignment=ft.CrossAxisAlignment.START,
                    controls=[left_panel, right_panel],
                )
            ],
        )

    def build_add_payment_view(self, rental_id: int | None = None) -> ft.View:
        """Build the standalone payment adding view (mobile / direct link)."""

        async def on_standalone_saved() -> None:
            self.page.overlay.append(self.get_complete_snack_bar())
            await self.page.push_route("/finances")

        form = self.build_payment_form(
            initial_rental_id=rental_id,
            on_saved=on_standalone_saved,
        )

        return ft.View(
            route=f"/add_payment/{rental_id}" if rental_id else "/add_payment",
            appbar=ft.AppBar(
                leading=ft.IconButton(ft.Icons.ARROW_BACK, on_click=self.go_back),
                title=ft.Text(
                    localization.new_operation,
                    size=22,
                    weight=ft.FontWeight.BOLD,
                ),
            ),
            navigation_bar=self.get_nav_bar(3),
            scroll=ft.ScrollMode.AUTO,
            controls=[
                ft.Container(
                    content=form,
                    padding=16,
                    alignment=ft.Alignment.TOP_CENTER,
                )
            ],
        )

    def build_payment_form(
        self,
        *,
        initial_rental_id: int | None = None,
        on_saved: Callable[[], Awaitable[None] | None] | None = None,
    ) -> ft.Container:
        """Build a reusable income/expense form with BottomSheet pickers and smart hints."""
        with session_factory() as db:
            rentals_raw = db.scalars(
                select(Rental)
                .options(
                    selectinload(Rental.car),
                    selectinload(Rental.tenant),
                    selectinload(Rental.payments),
                )
                .order_by(Rental.start_date.desc())
            ).all()
            cars_list = list(
                db.scalars(
                    select(Car)
                    .where(Car.status != CarStatus.archived)
                    .order_by(Car.name.asc())
                ).all()
            )
            tenants_list = list(
                db.scalars(
                    select(Tenant)
                    .where(Tenant.is_archived.is_(False))
                    .order_by(Tenant.name.asc())
                ).all()
            )

        status_priority = {
            RentalStatus.active: 0,
            RentalStatus.completed: 1,
            RentalStatus.cancelled: 2,
        }
        rentals_raw.sort(
            key=lambda r: (
                status_priority.get(r.status, 9),
                -(r.start_date.timestamp() if r.start_date else 0),
            )
        )

        rental_meta: dict[int, dict] = {}
        rental_items: list[dict] = []
        for r in rentals_raw:
            paid = sum(
                (p.amount for p in r.payments if p.type == PaymentType.income),
                Decimal(0),
            )
            total = r.total_cost or Decimal(0)
            remaining = max(Decimal(0), total - paid)
            car_name = r.car.name if r.car else "—"
            car_plate = r.car.plate_number or "" if r.car else ""
            tenant_name = r.tenant.name if r.tenant else "—"
            tenant_phone = r.tenant.phone_number if r.tenant else ""
            dates_str = (
                f"{r.start_date:%d.%m}–{r.end_date:%d.%m}"
                if r.end_date
                else f"{r.start_date:%d.%m}"
            )
            item = {
                "id": r.id,
                "status": r.status,
                "car_name": car_name,
                "car_plate": car_plate,
                "tenant_name": tenant_name,
                "tenant_phone": tenant_phone,
                "dates": dates_str,
                "price": r.price_per_period or Decimal(0),
                "paid": paid,
                "remaining": remaining,
                "search_blob": (
                    f"{r.id} {car_name} {car_plate} {tenant_name} {tenant_phone}"
                ).lower(),
            }
            rental_meta[r.id] = item
            rental_items.append(item)

        cars_by_id = {c.id: c for c in cars_list}
        tenants_by_id = {t.id: t for t in tenants_list}

        state: dict[str, object] = {
            "type": "income",
            "rental_id": initial_rental_id
            if initial_rental_id in rental_meta
            else None,
            "expense_target": "general",  # general | car | tenant
            "car_id": None,
            "tenant_id": None,
            "processing_date": datetime.now(),
        }

        # --- Переключатель Доход / Расход ---
        def on_type_change(e: ft.ControlEvent) -> None:
            mode = next(iter(e.control.selected), "income")
            state["type"] = mode
            is_income = mode == "income"
            income_section.visible = is_income
            expense_section.visible = not is_income
            self.page.update()

        type_toggle = ft.SegmentedButton(
            selected=["income"],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            on_change=on_type_change,
            segments=[
                ft.Segment(
                    value="income",
                    icon=ft.Icon(ft.Icons.ARROW_UPWARD, color=ft.Colors.GREEN_600),
                    label=ft.Text(localization.income),
                ),
                ft.Segment(
                    value="expense",
                    icon=ft.Icon(ft.Icons.ARROW_DOWNWARD, color=ft.Colors.RED_500),
                    label=ft.Text(localization.expense),
                ),
            ],
        )

        # --- Поле суммы и выбор даты (processing_date) ---
        amount_input = ft.TextField(
            label=localization.amount,
            hint_text="0.00",
            expand=True,
        )

        def on_date_picked(e: ft.ControlEvent) -> None:
            if e.control.value:
                picked = e.control.value
                dt = (
                    picked
                    if isinstance(picked, datetime)
                    else datetime.combine(picked, datetime.now().time())
                )
                state["processing_date"] = dt
                date_btn.content = f"{dt:%d.%m.%Y}"
                date_btn.update()

        date_picker = ft.DatePicker(
            value=state["processing_date"],
            on_change=on_date_picked,
        )
        date_btn = ft.OutlinedButton(
            f"{state['processing_date']:%d.%m.%Y}",
            icon=ft.Icons.CALENDAR_TODAY,
            on_click=lambda _: self.page.show_dialog(date_picker),
        )

        # --- Секция ДОХОД: выбор аренды в BottomSheet + подсказка + чипы ---
        rental_title_text = ft.Text(
            "Без привязки к аренде",
            size=14,
            weight=ft.FontWeight.W_600,
            color=ft.Colors.ON_SURFACE,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
        rental_sub_text = ft.Text(
            "Нажмите, чтобы выбрать аренду",
            size=12,
            color=ft.Colors.ON_SURFACE_VARIANT,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
        rental_hint_text = ft.Text(
            "",
            size=12,
            color=ft.Colors.ON_SURFACE_VARIANT,
        )
        rental_chips_row = ft.Row(wrap=True, spacing=8)
        rental_hint_box = ft.Container(
            visible=False,
            padding=ft.Padding.symmetric(horizontal=10, vertical=8),
            border_radius=8,
            bgcolor=ft.Colors.SECONDARY_CONTAINER,
            content=ft.Column(
                spacing=6,
                controls=[rental_hint_text, rental_chips_row],
            ),
        )

        def apply_quick_amount(val: Decimal) -> None:
            amount_input.value = self._format_money(val)
            error_container.visible = False
            self.page.update()

        def refresh_rental_display() -> None:
            rid = state["rental_id"]
            if rid is not None and rid in rental_meta:
                m = rental_meta[rid]
                plate = f" ({m['car_plate']})" if m["car_plate"] else ""
                rental_title_text.value = f"#{m['id']} • {m['car_name']}{plate}"
                rental_sub_text.value = f"{m['tenant_name']} • {m['dates']}"

                cur = localization.currency
                price_str = self._format_money(m["price"])
                paid_str = self._format_money(m["paid"])
                rem_str = self._format_money(m["remaining"])
                rental_hint_text.value = (
                    f"Тариф: {price_str} {cur} • Оплачено: {paid_str} {cur} • "
                    f"Остаток: {rem_str} {cur}"
                )
                rental_chips_row.controls.clear()
                if m["price"] > 0:
                    rental_chips_row.controls.append(
                        ft.Chip(
                            label=ft.Text(f"Тариф {price_str} {cur}"),
                            on_click=lambda _, v=m["price"]: apply_quick_amount(v),
                        )
                    )
                if m["remaining"] > 0:
                    rental_chips_row.controls.append(
                        ft.Chip(
                            label=ft.Text(f"Остаток {rem_str} {cur}"),
                            on_click=lambda _, v=m["remaining"]: apply_quick_amount(v),
                        )
                    )
                rental_hint_box.visible = True
            else:
                rental_title_text.value = "Без привязки к аренде"
                rental_sub_text.value = "Нажмите, чтобы выбрать аренду"
                rental_hint_box.visible = False

        def open_rental_picker(e: ft.ControlEvent) -> None:
            list_col = ft.Column(spacing=8, scroll=ft.ScrollMode.AUTO, expand=True)

            def select_rental(rid: int | None) -> None:
                state["rental_id"] = rid
                refresh_rental_display()
                self.page.pop_dialog()
                self.page.update()

            def render_rentals(query: str = "") -> None:
                q = query.strip().lower()
                list_col.controls.clear()
                list_col.controls.append(
                    ft.Container(
                        padding=10,
                        border_radius=10,
                        bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                        border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                        on_click=lambda _: select_rental(None),
                        content=ft.Row(
                            spacing=10,
                            controls=[
                                ft.Icon(ft.Icons.LINK_OFF, size=18),
                                ft.Text(
                                    "Без привязки к аренде", weight=ft.FontWeight.W_500
                                ),
                            ],
                        ),
                    )
                )
                cur = localization.currency
                for m in rental_items:
                    if q and q not in m["search_blob"]:
                        continue
                    status_color = (
                        ft.Colors.GREEN_600
                        if m["status"] == RentalStatus.active
                        else ft.Colors.GREY_500
                    )
                    status_text = getattr(localization, m["status"].value)
                    plate = f" ({m['car_plate']})" if m["car_plate"] else ""
                    rem_str = self._format_money(m["remaining"])
                    price_str = self._format_money(m["price"])
                    list_col.controls.append(
                        ft.Container(
                            padding=12,
                            border_radius=10,
                            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                            border=ft.Border.all(
                                1.5 if state["rental_id"] == m["id"] else 1,
                                ft.Colors.PRIMARY
                                if state["rental_id"] == m["id"]
                                else ft.Colors.OUTLINE_VARIANT,
                            ),
                            on_click=lambda _, rid=m["id"]: select_rental(rid),
                            content=ft.Column(
                                spacing=4,
                                controls=[
                                    ft.Row(
                                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                        controls=[
                                            ft.Text(
                                                f"#{m['id']} • {m['car_name']}{plate}",
                                                weight=ft.FontWeight.BOLD,
                                                expand=True,
                                                max_lines=1,
                                                overflow=ft.TextOverflow.ELLIPSIS,
                                            ),
                                            ft.Text(
                                                status_text,
                                                size=12,
                                                weight=ft.FontWeight.BOLD,
                                                color=status_color,
                                            ),
                                        ],
                                    ),
                                    ft.Text(
                                        f"{m['tenant_name']} ({m['tenant_phone']}) • {m['dates']}",
                                        size=12,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                    ft.Text(
                                        f"Тариф: {price_str} {cur} • Остаток: {rem_str} {cur}",
                                        size=12,
                                        color=ft.Colors.PRIMARY,
                                    ),
                                ],
                            ),
                        )
                    )
                if len(list_col.controls) == 1:
                    list_col.controls.append(
                        ft.Text(
                            "Подходящих аренд не найдено",
                            size=13,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        )
                    )

            search_field = ft.TextField(
                hint_text="Поиск по машине, номеру или водителю...",
                prefix_icon=ft.Icons.SEARCH,
                on_change=lambda ev: (
                    render_rentals(ev.control.value or ""),
                    list_col.update(),
                ),
            )
            render_rentals()

            sheet = ft.BottomSheet(
                content=ft.Container(
                    height=440,
                    padding=16,
                    content=ft.Column(
                        spacing=12,
                        controls=[
                            ft.Row(
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                controls=[
                                    ft.Text(
                                        "Выбор аренды",
                                        size=18,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.IconButton(
                                        ft.Icons.CLOSE,
                                        on_click=lambda _: self.page.pop_dialog(),
                                    ),
                                ],
                            ),
                            search_field,
                            list_col,
                        ],
                    ),
                )
            )
            self.page.show_dialog(sheet)

        rental_selector = ft.Container(
            padding=12,
            border_radius=10,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            on_click=open_rental_picker,
            content=ft.Row(
                spacing=10,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.KEY, color=ft.Colors.PRIMARY, size=20),
                    ft.Column(
                        spacing=2,
                        expand=True,
                        controls=[rental_title_text, rental_sub_text],
                    ),
                    ft.Icon(
                        ft.Icons.CHEVRON_RIGHT,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                    ),
                ],
            ),
        )
        refresh_rental_display()

        income_section = ft.Column(
            spacing=8,
            visible=True,
            controls=[rental_selector, rental_hint_box],
        )

        # --- Секция РАСХОД: выбор объекта (Общий / Машина / Водитель) + категории ---
        entity_title_text = ft.Text(
            "Не выбрано",
            size=14,
            weight=ft.FontWeight.W_600,
        )
        category_input = ft.TextField(
            label="Категория",
            hint_text="Выберите ниже или введите свою",
        )
        category_chips_row = ft.Row(wrap=True, spacing=6)

        def get_categories_for_target() -> list[str]:
            target = state["expense_target"]
            if target == "car":
                return CAR_EXPENSE_CATEGORIES
            if target == "tenant":
                return TENANT_EXPENSE_CATEGORIES
            return GENERAL_EXPENSE_CATEGORIES

        def refresh_category_chips() -> None:
            current_cat = (category_input.value or "").strip()
            category_chips_row.controls.clear()
            for cat in get_categories_for_target():
                is_active = current_cat == cat
                category_chips_row.controls.append(
                    ft.Chip(
                        label=ft.Text(cat),
                        bgcolor=ft.Colors.PRIMARY_CONTAINER if is_active else None,
                        on_click=lambda _, c=cat: (
                            setattr(category_input, "value", c),
                            refresh_category_chips(),
                            self.page.update(),
                        ),
                    )
                )

        def refresh_entity_selector() -> None:
            target = state["expense_target"]
            if target == "car":
                entity_selector.visible = True
                cid = state["car_id"]
                if cid is not None and cid in cars_by_id:
                    car = cars_by_id[cid]
                    plate = f" ({car.plate_number})" if car.plate_number else ""
                    entity_title_text.value = f"{localization.car}: {car.name}{plate}"
                else:
                    entity_title_text.value = "Выберите автомобиль"
            elif target == "tenant":
                entity_selector.visible = True
                tid = state["tenant_id"]
                if tid is not None and tid in tenants_by_id:
                    t = tenants_by_id[tid]
                    entity_title_text.value = f"Водитель: {t.name}"
                else:
                    entity_title_text.value = "Выберите водителя"
            else:
                entity_selector.visible = False

        def open_entity_picker(e: ft.ControlEvent) -> None:
            target = state["expense_target"]
            is_car = target == "car"
            list_col = ft.Column(spacing=8, scroll=ft.ScrollMode.AUTO, expand=True)

            def select_item(item_id: int | None) -> None:
                if is_car:
                    state["car_id"] = item_id
                    state["tenant_id"] = None
                else:
                    state["tenant_id"] = item_id
                    state["car_id"] = None
                refresh_entity_selector()
                self.page.pop_dialog()
                self.page.update()

            def render_items(query: str = "") -> None:
                q = query.strip().lower()
                list_col.controls.clear()
                if is_car:
                    for car in cars_list:
                        blob = f"{car.name} {car.plate_number or ''}".lower()
                        if q and q not in blob:
                            continue
                        plate = f" ({car.plate_number})" if car.plate_number else ""
                        list_col.controls.append(
                            ft.Container(
                                padding=12,
                                border_radius=10,
                                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                                on_click=lambda _, cid=car.id: select_item(cid),
                                content=ft.Text(
                                    f"{car.name}{plate}",
                                    weight=ft.FontWeight.W_600,
                                ),
                            )
                        )
                else:
                    for tenant in tenants_list:
                        blob = f"{tenant.name} {tenant.phone_number}".lower()
                        if q and q not in blob:
                            continue
                        list_col.controls.append(
                            ft.Container(
                                padding=12,
                                border_radius=10,
                                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                                on_click=lambda _, tid=tenant.id: select_item(tid),
                                content=ft.Text(
                                    f"{tenant.name} ({tenant.phone_number})",
                                    weight=ft.FontWeight.W_600,
                                ),
                            )
                        )

            search_field = ft.TextField(
                hint_text="Поиск...",
                prefix_icon=ft.Icons.SEARCH,
                on_change=lambda ev: (
                    render_items(ev.control.value or ""),
                    list_col.update(),
                ),
            )
            render_items()

            sheet = ft.BottomSheet(
                content=ft.Container(
                    height=380,
                    padding=16,
                    content=ft.Column(
                        spacing=12,
                        controls=[
                            ft.Row(
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                controls=[
                                    ft.Text(
                                        "Выбор автомобиля"
                                        if is_car
                                        else "Выбор водителя",
                                        size=18,
                                        weight=ft.FontWeight.BOLD,
                                    ),
                                    ft.IconButton(
                                        ft.Icons.CLOSE,
                                        on_click=lambda _: self.page.pop_dialog(),
                                    ),
                                ],
                            ),
                            search_field,
                            list_col,
                        ],
                    ),
                )
            )
            self.page.show_dialog(sheet)

        entity_selector = ft.Container(
            visible=False,
            padding=12,
            border_radius=10,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            on_click=open_entity_picker,
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    entity_title_text,
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, color=ft.Colors.ON_SURFACE_VARIANT),
                ],
            ),
        )

        def on_expense_target_change(e: ft.ControlEvent) -> None:
            target = next(iter(e.control.selected), "general")
            state["expense_target"] = target
            if target == "general":
                state["car_id"] = None
                state["tenant_id"] = None
            elif target == "car":
                state["tenant_id"] = None
            else:
                state["car_id"] = None
            refresh_entity_selector()
            refresh_category_chips()
            self.page.update()

        expense_target_toggle = ft.SegmentedButton(
            selected=["general"],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            on_change=on_expense_target_change,
            segments=[
                ft.Segment(value="general", label=ft.Text("Общий")),
                ft.Segment(value="car", label=ft.Text("Машина")),
                ft.Segment(value="tenant", label=ft.Text("Водитель")),
            ],
        )

        refresh_category_chips()

        expense_section = ft.Column(
            spacing=8,
            visible=False,
            controls=[
                expense_target_toggle,
                entity_selector,
                category_chips_row,
                category_input,
            ],
        )

        notes_input = ft.TextField(
            label=localization.notes,
            multiline=True,
            min_lines=1,
            max_lines=3,
        )

        error_text = ft.Text(
            value="",
            color=ft.Colors.WHITE,
            size=13,
            expand=True,
        )
        error_container = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.ERROR_OUTLINE, color=ft.Colors.WHITE, size=20),
                    error_text,
                ],
                alignment=ft.MainAxisAlignment.START,
            ),
            bgcolor=ft.Colors.RED_400,
            border_radius=8,
            padding=8,
            visible=False,
        )

        async def save_payment(e: ft.ControlEvent) -> None:
            raw_amount = (amount_input.value or "").strip().replace(",", ".")
            try:
                amount_value = Decimal(raw_amount)
            except InvalidOperation:
                amount_value = Decimal(0)

            if not raw_amount or amount_value <= 0:
                logger.warning(
                    f"Payment creation rejected: invalid amount '{amount_input.value}'."
                )
                error_text.value = f"{localization.invalid_input_greater_than_zero}"
                error_container.visible = True
                self.page.update()
                return

            error_container.visible = False
            is_income = state["type"] == "income"
            payment_type = PaymentType.income if is_income else PaymentType.expense
            proc_dt: datetime = state["processing_date"]  # type: ignore[assignment]

            rental_id = state["rental_id"] if is_income else None
            car_id = state["car_id"] if not is_income else None
            tenant_id = state["tenant_id"] if not is_income else None
            category_val = (
                (category_input.value or "").strip() or None if not is_income else None
            )
            notes_val = (notes_input.value or "").strip() or None

            try:
                with session_factory() as db:
                    new_payment = Payment(
                        rental_id=rental_id,
                        car_id=car_id,
                        tenant_id=tenant_id,
                        amount=amount_value,
                        type=payment_type,
                        date=proc_dt,
                        processing_date=proc_dt,
                        category=category_val,
                        notes=notes_val,
                        is_parsed=False,
                    )
                    db.add(new_payment)
                    db.commit()
                    db.refresh(new_payment)

                logger.info(
                    f"New PAYMENT created. ID: {new_payment.id} type={payment_type.value} "
                    f"amount={amount_value} rental_id={rental_id} car_id={car_id} "
                    f"tenant_id={tenant_id} category={category_val!r}"
                )
            except Exception:
                logger.exception("Failed to create new payment.")
                error_text.value = "Не удалось сохранить операцию."
                error_container.visible = True
                self.page.update()
                return

            if is_income and rental_id is not None and rental_id in rental_meta:
                m = rental_meta[rental_id]
                m["paid"] = m["paid"] + amount_value
                m["remaining"] = max(Decimal(0), m["remaining"] - amount_value)
                refresh_rental_display()

            amount_input.value = ""
            notes_input.value = ""
            category_input.value = ""
            refresh_category_chips()

            if on_saved is not None:
                res = on_saved()
                if inspect.isawaitable(res):
                    await res

        save_button = ft.Button(
            localization.save,
            icon=ft.Icons.SAVE,
            on_click=save_payment,
        )

        return ft.Container(
            padding=16,
            border_radius=14,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            content=ft.Column(
                spacing=12,
                controls=[
                    ft.Text(
                        f"💰 {localization.new_operation}",
                        size=20,
                        weight=ft.FontWeight.BOLD,
                    ),
                    type_toggle,
                    ft.Row(
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[amount_input, date_btn],
                    ),
                    income_section,
                    expense_section,
                    notes_input,
                    error_container,
                    ft.Row(
                        alignment=ft.MainAxisAlignment.END,
                        controls=[save_button],
                    ),
                ],
            ),
        )
