import inspect
import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, time, timedelta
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
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload
from ui.builders.base import Builder

logger = logging.getLogger(__name__)

CAR_EXPENSE_CATEGORY_KEYS = (
    "cat_repair",
    "cat_diagnostics",
    "cat_fuel",
    "cat_wash",
    "cat_maintenance",
    "cat_insurance",
    "other",
)

TENANT_EXPENSE_CATEGORY_KEYS = (
    "cat_fine",
    "cat_advance",
    "cat_compensation",
    "cat_deposit_refund",
    "other",
)

GENERAL_EXPENSE_CATEGORY_KEYS = (
    "cat_office_rent",
    "cat_taxes",
    "cat_advertising",
    "cat_telecom",
    "other",
)

FINANCES_PAGE_SIZE = 50


class FinanceBuilder(Builder):
    """Build UI views for PAYMENTS."""

    @staticmethod
    def resolve_period_bounds(
        period_key: str,
        custom_start: date | None = None,
        custom_end: date | None = None,
        *,
        now: datetime | None = None,
    ) -> tuple[datetime | None, datetime | None]:
        """Return inclusive (start_dt, end_dt) bounds for a calculator period filter."""
        ref = now or datetime.now()
        if period_key == "this_month":
            start_dt = ref.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            end_dt = ref.replace(hour=23, minute=59, second=59, microsecond=999999)
            return start_dt, end_dt
        if period_key == "prev_month":
            first_this_month = ref.replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            )
            last_prev_day = (first_this_month - timedelta(days=1)).date()
            first_prev_day = last_prev_day.replace(day=1)
            return (
                datetime.combine(first_prev_day, time.min),
                datetime.combine(last_prev_day, time.max),
            )
        if period_key == "custom" and (
            custom_start is not None or custom_end is not None
        ):
            s_date = custom_start or custom_end
            e_date = custom_end or custom_start
            assert s_date is not None and e_date is not None
            if s_date > e_date:
                s_date, e_date = e_date, s_date
            return (
                datetime.combine(s_date, time.min),
                datetime.combine(e_date, time.max),
            )
        return None, None

    @staticmethod
    def calculate_finances_summary(
        payments: list[Payment],
        *,
        mode: str = "all",
        entity_id: int | None = None,
        start_dt: datetime | None = None,
        end_dt: datetime | None = None,
    ) -> dict[str, object]:
        """Aggregate incomes, expenses, net profit, and expense categories for a slice."""
        matched: list[Payment] = []
        total_income = Decimal(0)
        total_expense = Decimal(0)
        income_count = 0
        expense_count = 0
        cat_totals: dict[str, tuple[Decimal, int]] = {}

        if mode in ("car", "tenant") and entity_id is None:
            return {
                "matched_payments": matched,
                "total_income": total_income,
                "total_expense": total_expense,
                "net_profit": Decimal(0),
                "income_count": 0,
                "expense_count": 0,
                "expense_by_category": [],
            }

        for p in payments:
            if mode == "car":
                belongs = p.car_id == entity_id or (
                    p.rental is not None and p.rental.car_id == entity_id
                )
                if not belongs:
                    continue
            elif mode == "tenant":
                belongs = p.tenant_id == entity_id or (
                    p.rental is not None and p.rental.tenant_id == entity_id
                )
                if not belongs:
                    continue

            eff_dt = p.processing_date or p.date
            if start_dt is not None and eff_dt < start_dt:
                continue
            if end_dt is not None and eff_dt > end_dt:
                continue

            matched.append(p)
            amt = abs(p.amount or Decimal(0))
            if p.type == PaymentType.income:
                total_income += amt
                income_count += 1
            else:
                total_expense += amt
                expense_count += 1
                cat_name = (p.category or "").strip() or localization.no_category
                prev_sum, prev_cnt = cat_totals.get(cat_name, (Decimal(0), 0))
                cat_totals[cat_name] = (prev_sum + amt, prev_cnt + 1)

        expense_by_category = sorted(
            [(name, tot, cnt) for name, (tot, cnt) in cat_totals.items()],
            key=lambda item: (-item[1], item[0]),
        )

        return {
            "matched_payments": matched,
            "total_income": total_income,
            "total_expense": total_expense,
            "net_profit": total_income - total_expense,
            "income_count": income_count,
            "expense_count": expense_count,
            "expense_by_category": expense_by_category,
        }

    def _open_entity_picker_sheet(
        self,
        target: str,
        cars_list: list[Car],
        tenants_list: list[Tenant],
        on_selected: Callable[[int], None],
    ) -> None:
        """Open a searchable BottomSheet to choose either a Car or a Tenant."""
        is_car = target == "car"
        list_col = ft.Column(spacing=8, scroll=ft.ScrollMode.AUTO, expand=True)

        def select_item(item_id: int) -> None:
            on_selected(item_id)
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
            if not list_col.controls:
                list_col.controls.append(
                    ft.Text(
                        localization.nothing_found,
                        size=13,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                    )
                )

        search_field = ft.TextField(
            hint_text=localization.search_placeholder,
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
                                    localization.choose_car_title
                                    if is_car
                                    else localization.choose_driver_title,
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

    @staticmethod
    def _load_calculator_payments(
        *,
        mode: str = "all",
        entity_id: int | None = None,
        start_dt: datetime | None = None,
        end_dt: datetime | None = None,
    ) -> list[Payment]:
        """Load filtered payments for the calculator using SQL predicates."""
        if mode in ("car", "tenant") and entity_id is None:
            return []

        eff_dt_expr = func.coalesce(Payment.processing_date, Payment.date)
        with session_factory() as db:
            stmt = select(Payment).options(
                selectinload(Payment.rental).selectinload(Rental.car),
                selectinload(Payment.rental).selectinload(Rental.tenant),
                selectinload(Payment.car),
                selectinload(Payment.tenant),
            )
            if mode == "car":
                stmt = stmt.where(
                    or_(
                        Payment.car_id == entity_id,
                        Payment.rental.has(Rental.car_id == entity_id),
                    )
                )
            elif mode == "tenant":
                stmt = stmt.where(
                    or_(
                        Payment.tenant_id == entity_id,
                        Payment.rental.has(Rental.tenant_id == entity_id),
                    )
                )
            if start_dt is not None:
                stmt = stmt.where(eff_dt_expr >= start_dt)
            if end_dt is not None:
                stmt = stmt.where(eff_dt_expr <= end_dt)

            stmt = stmt.order_by(eff_dt_expr.desc(), Payment.id.desc())
            return list(db.scalars(stmt).all())

    def build_calculator_tab(
        self, initial_payments: list[Payment] | None = None
    ) -> tuple[ft.Container, Callable[[], None]]:
        """Build the lazy financial calculator tab with explicit calculation trigger."""
        with session_factory() as db:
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
                    .where(Tenant.is_archived == False)
                    .order_by(Tenant.name.asc())
                ).all()
            )

        cars_by_id = {c.id: c for c in cars_list}
        tenants_by_id = {t.id: t for t in tenants_list}
        matched_cache: list[Payment] = []

        now = datetime.now()
        is_mobile = (self.page.width or 1024) < 768
        calc_state: dict[str, object] = {
            "mode": "all",  # all | car | tenant
            "car_id": None,
            "tenant_id": None,
            "period": "this_month",  # this_month | custom | all
            "start_date": now.replace(day=1).date(),
            "end_date": now.date(),
            "has_calculated": False,
            "ops_page": 1,
        }

        entity_title_text = ft.Text(
            localization.select_object,
            size=14,
            weight=ft.FontWeight.W_600,
        )

        def show_prompt_card(
            message: str,
            icon: str = ft.Icons.CALCULATE,
        ) -> None:
            results_col.controls.clear()
            results_col.controls.append(
                ft.Container(
                    padding=28,
                    alignment=ft.Alignment.CENTER,
                    border_radius=12,
                    bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                    border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                    content=ft.Column(
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=8,
                        controls=[
                            ft.Icon(icon, size=44, color=ft.Colors.PRIMARY),
                            ft.Text(
                                message,
                                size=14,
                                color=ft.Colors.ON_SURFACE_VARIANT,
                                text_align=ft.TextAlign.CENTER,
                            ),
                        ],
                    ),
                )
            )

        def mark_params_changed() -> None:
            if calc_state["has_calculated"]:
                calc_state["has_calculated"] = False
                matched_cache.clear()
                show_prompt_card(localization.calc_params_changed_prompt)

        def refresh_entity_label() -> None:
            mode = calc_state["mode"]
            if mode == "car":
                entity_selector.visible = True
                cid = calc_state["car_id"]
                if cid is not None and cid in cars_by_id:
                    car = cars_by_id[cid]
                    plate = f" ({car.plate_number})" if car.plate_number else ""
                    entity_title_text.value = f"{localization.car}: {car.name}{plate}"
                else:
                    entity_title_text.value = localization.select_car_prompt
            elif mode == "tenant":
                entity_selector.visible = True
                tid = calc_state["tenant_id"]
                if tid is not None and tid in tenants_by_id:
                    t = tenants_by_id[tid]
                    entity_title_text.value = localization.driver_label.format(
                        tenant_name=t.name
                    )
                else:
                    entity_title_text.value = localization.select_driver_prompt
            else:
                entity_selector.visible = False

        def on_entity_picked(item_id: int) -> None:
            mode = calc_state["mode"]
            if mode == "car":
                calc_state["car_id"] = item_id
                calc_state["tenant_id"] = None
            elif mode == "tenant":
                calc_state["tenant_id"] = item_id
                calc_state["car_id"] = None
            logger.info(f"Calculator entity changed: mode={mode} entity_id={item_id}")
            refresh_entity_label()
            mark_params_changed()

        entity_selector = ft.Container(
            visible=False,
            padding=12,
            border_radius=10,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            on_click=lambda _: self._open_entity_picker_sheet(
                str(calc_state["mode"]),
                cars_list,
                tenants_list,
                on_entity_picked,
            ),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    entity_title_text,
                    ft.Icon(
                        ft.Icons.CHEVRON_RIGHT,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                    ),
                ],
            ),
        )

        # --- Переключатель Все / Машина / Водитель ---
        def on_mode_change(e: ft.ControlEvent) -> None:
            mode = next(iter(e.control.selected), "all")
            calc_state["mode"] = mode
            logger.info(f"Calculator mode switched to '{mode}'.")
            refresh_entity_label()
            mark_params_changed()
            self.page.update()

        mode_toggle = ft.SegmentedButton(
            selected=["all"],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            style=self.compact_segment_style(is_mobile),
            on_change=on_mode_change,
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
                    value="car",
                    label=ft.Text(
                        localization.target_car,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
                ft.Segment(
                    value="tenant",
                    label=ft.Text(
                        localization.target_driver,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
            ],
        )

        # --- Выбор периода ---
        start_btn = ft.OutlinedButton(
            localization.date_from.format(date=f"{calc_state['start_date']:%d.%m.%Y}"),
            icon=ft.Icons.DATE_RANGE,
        )
        end_btn = ft.OutlinedButton(
            localization.date_to.format(date=f"{calc_state['end_date']:%d.%m.%Y}"),
            icon=ft.Icons.DATE_RANGE,
        )

        def on_start_picked(e: ft.ControlEvent) -> None:
            if e.control.value:
                picked = e.control.value
                d = picked.date() if isinstance(picked, datetime) else picked
                calc_state["start_date"] = d
                start_btn.content = localization.date_from.format(
                    date=f"{d:%d.%m.%Y}"
                )
                logger.info(f"Calculator custom start_date set to {d}.")
                mark_params_changed()
                self.page.update()

        def on_end_picked(e: ft.ControlEvent) -> None:
            if e.control.value:
                picked = e.control.value
                d = picked.date() if isinstance(picked, datetime) else picked
                calc_state["end_date"] = d
                end_btn.content = localization.date_to.format(date=f"{d:%d.%m.%Y}")
                logger.info(f"Calculator custom end_date set to {d}.")
                mark_params_changed()
                self.page.update()

        start_picker = ft.DatePicker(
            value=datetime.combine(calc_state["start_date"], time.min),  # type: ignore[arg-type]
            on_change=on_start_picked,
        )
        end_picker = ft.DatePicker(
            value=datetime.combine(calc_state["end_date"], time.min),  # type: ignore[arg-type]
            on_change=on_end_picked,
        )
        start_btn.on_click = lambda _: self.page.show_dialog(start_picker)
        end_btn.on_click = lambda _: self.page.show_dialog(end_picker)

        custom_dates_row = ft.Row(
            visible=False,
            wrap=True,
            spacing=8,
            controls=[start_btn, end_btn],
        )

        def on_period_change(e: ft.ControlEvent) -> None:
            period_key = next(iter(e.control.selected), "this_month")
            calc_state["period"] = period_key
            custom_dates_row.visible = period_key == "custom"
            logger.info(f"Calculator period changed to '{period_key}'.")
            mark_params_changed()
            self.page.update()

        period_toggle = ft.SegmentedButton(
            selected=["this_month"],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            style=self.compact_segment_style(is_mobile),
            on_change=on_period_change,
            segments=[
                ft.Segment(
                    value="this_month",
                    label=ft.Text(
                        localization.period_this_month,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
                ft.Segment(
                    value="custom",
                    label=ft.Text(
                        localization.period_custom,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
                ft.Segment(
                    value="all",
                    label=ft.Text(
                        localization.period_all_time,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
            ],
        )

        results_col = ft.Column(
            spacing=10 if is_mobile else 14,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )
        calc_ops_cards_col = ft.Column(spacing=8 if is_mobile else 10)

        def on_calc_ops_page_change(new_page: int) -> None:
            calc_state["ops_page"] = new_page
            render_calc_ops_page()
            self.page.update()

        calc_pagination_bar, update_calc_pagination = self.build_pagination_bar(
            on_calc_ops_page_change
        )

        def render_calc_ops_page() -> None:
            total_count = len(matched_cache)
            total_pages = max(
                1, (total_count + FINANCES_PAGE_SIZE - 1) // FINANCES_PAGE_SIZE
            )
            safe_page = max(1, min(int(calc_state["ops_page"]), total_pages))
            calc_state["ops_page"] = safe_page
            offset = (safe_page - 1) * FINANCES_PAGE_SIZE
            page_items = matched_cache[offset : offset + FINANCES_PAGE_SIZE]

            calc_ops_cards_col.controls.clear()
            if page_items:
                for p in page_items:
                    calc_ops_cards_col.controls.append(self.create_payment_card(p))
            else:
                calc_ops_cards_col.controls.append(
                    ft.Text(
                        localization.no_operations_in_period,
                        size=13,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                    )
                )
            update_calc_pagination(safe_page, total_pages, total_count)

        def build_kpi_card(
            title: str,
            amount_text: str,
            subtitle: str,
            accent_color: str,
            icon: str,
        ) -> ft.Container:
            return ft.Container(
                expand=True,
                padding=14,
                border_radius=12,
                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                content=ft.Column(
                    spacing=4,
                    controls=[
                        ft.Row(
                            spacing=6,
                            controls=[
                                ft.Icon(icon, size=18, color=accent_color),
                                ft.Text(
                                    title,
                                    size=13,
                                    color=ft.Colors.ON_SURFACE_VARIANT,
                                ),
                            ],
                        ),
                        ft.Text(
                            amount_text,
                            size=20,
                            weight=ft.FontWeight.BOLD,
                            color=accent_color,
                        ),
                        ft.Text(
                            subtitle,
                            size=12,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                    ],
                ),
            )

        def run_calculation() -> None:
            results_col.controls.clear()
            mode = str(calc_state["mode"])
            entity_id: int | None = None
            if mode == "car":
                entity_id = calc_state["car_id"]  # type: ignore[assignment]
            elif mode == "tenant":
                entity_id = calc_state["tenant_id"]  # type: ignore[assignment]

            if mode in ("car", "tenant") and entity_id is None:
                calc_state["has_calculated"] = False
                show_prompt_card(
                    localization.calc_select_car_prompt
                    if mode == "car"
                    else localization.calc_select_driver_prompt,
                    icon=ft.Icons.DIRECTIONS_CAR
                    if mode == "car"
                    else ft.Icons.PERSON_SEARCH,
                )
                return

            try:
                start_dt, end_dt = self.resolve_period_bounds(
                    str(calc_state["period"]),
                    calc_state["start_date"],
                    calc_state["end_date"],
                )
                if initial_payments is not None:
                    source_payments = list(initial_payments)
                else:
                    source_payments = self._load_calculator_payments(
                        mode=mode,
                        entity_id=entity_id,
                        start_dt=start_dt,
                        end_dt=end_dt,
                    )

                summary = self.calculate_finances_summary(
                    source_payments,
                    mode=mode,
                    entity_id=entity_id,
                    start_dt=start_dt,
                    end_dt=end_dt,
                )
            except Exception:
                logger.exception("Failed to calculate financial summary.")
                return

            calc_state["has_calculated"] = True
            calc_state["ops_page"] = 1

            total_income: Decimal = summary["total_income"]
            total_expense: Decimal = summary["total_expense"]
            net_profit: Decimal = summary["net_profit"]
            income_count: int = summary["income_count"]
            expense_count: int = summary["expense_count"]
            categories: list[tuple[str, Decimal, int]] = summary["expense_by_category"]
            matched_payments: list[Payment] = summary["matched_payments"]

            matched_cache.clear()
            matched_cache.extend(matched_payments)

            logger.info(
                f"Calculator summary computed: mode={mode} entity_id={entity_id} "
                f"period={calc_state['period']} count={len(matched_payments)} "
                f"income={total_income} expense={total_expense}"
            )

            expense_prefix = "-" if total_expense > 0 else ""
            profit_prefix = "+" if net_profit > 0 else ""
            profit_color = ft.Colors.GREEN_600 if net_profit >= 0 else ft.Colors.RED_500
            results_col.controls.append(
                ft.ResponsiveRow(
                    spacing=10,
                    run_spacing=10,
                    controls=[
                        ft.Container(
                            col={"xs": 12, "sm": 4},
                            content=build_kpi_card(
                                localization.income,
                                f"+{self._format_money(total_income)} {localization.currency}",
                                localization.operations_count_label.format(
                                    count=income_count
                                ),
                                ft.Colors.GREEN_600,
                                ft.Icons.ARROW_UPWARD,
                            ),
                        ),
                        ft.Container(
                            col={"xs": 12, "sm": 4},
                            content=build_kpi_card(
                                localization.expense,
                                f"{expense_prefix}{self._format_money(abs(total_expense))} {localization.currency}",
                                localization.operations_count_label.format(
                                    count=expense_count
                                ),
                                ft.Colors.RED_500,
                                ft.Icons.ARROW_DOWNWARD,
                            ),
                        ),
                        ft.Container(
                            col={"xs": 12, "sm": 4},
                            content=build_kpi_card(
                                localization.net_profit_title,
                                f"{profit_prefix}{self._format_money(net_profit)} {localization.currency}",
                                localization.total_operations_count_label.format(
                                    count=income_count + expense_count
                                ),
                                profit_color,
                                ft.Icons.ACCOUNT_BALANCE_WALLET,
                            ),
                        ),
                    ],
                )
            )

            # Разбивка расходов по категориям
            cat_rows: list[ft.Control] = []
            if categories:
                for cat_name, cat_sum, cat_cnt in categories:
                    ratio = float(cat_sum / total_expense) if total_expense > 0 else 0.0
                    pct = round(ratio * 100)
                    cat_rows.append(
                        ft.Column(
                            spacing=4,
                            controls=[
                                ft.Row(
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                    controls=[
                                        ft.Text(
                                            f"{cat_name} ({cat_cnt})",
                                            size=14,
                                            weight=ft.FontWeight.W_500,
                                        ),
                                        ft.Text(
                                            f"-{self._format_money(abs(cat_sum))} {localization.currency} ({pct}%)",
                                            size=14,
                                            weight=ft.FontWeight.BOLD,
                                            color=ft.Colors.RED_500,
                                        ),
                                    ],
                                ),
                                ft.ProgressBar(
                                    value=ratio,
                                    color=ft.Colors.RED_400,
                                    bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                                ),
                            ],
                        )
                    )
            else:
                cat_rows.append(
                    ft.Text(
                        localization.no_expenses_in_period,
                        size=13,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                    )
                )

            results_col.controls.append(
                ft.Container(
                    padding=14,
                    border_radius=12,
                    bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                    border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                    content=ft.Column(
                        spacing=10,
                        controls=[
                            ft.Text(
                                localization.expenses_by_category_title,
                                size=16,
                                weight=ft.FontWeight.BOLD,
                            ),
                            *cat_rows,
                        ],
                    ),
                )
            )

            # Подходящие операции (постранично, по 50 на страницу)
            render_calc_ops_page()
            results_col.controls.extend(
                [
                    ft.Text(
                        localization.operations_in_period_title.format(
                            count=len(matched_payments)
                        ),
                        size=16,
                        weight=ft.FontWeight.BOLD,
                    ),
                    calc_ops_cards_col,
                    calc_pagination_bar,
                ]
            )

        def on_calculate_click(e: ft.ControlEvent) -> None:
            run_calculation()
            self.page.update()

        calculate_button = ft.Button(
            localization.calculate_btn,
            icon=ft.Icons.CALCULATE,
            on_click=on_calculate_click,
        )

        def refresh_calculator() -> None:
            if calc_state["has_calculated"]:
                run_calculation()

        show_prompt_card(localization.calc_initial_prompt)

        calc_controls_list: list[ft.Control] = [
            mode_toggle,
            entity_selector,
            period_toggle,
            custom_dates_row,
            ft.Row(
                alignment=ft.MainAxisAlignment.END,
                controls=[calculate_button],
            ),
        ]

        filters_block: ft.Control = (
            ft.Column(
                spacing=8,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                controls=calc_controls_list,
            )
            if is_mobile
            else ft.Container(
                padding=14,
                border_radius=12,
                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                content=ft.Column(
                    spacing=10,
                    controls=[
                        ft.Text(
                            localization.calculator_title,
                            size=18,
                            weight=ft.FontWeight.BOLD,
                        ),
                        *calc_controls_list,
                    ],
                ),
            )
        )

        calculator_container = ft.Container(
            expand=True,
            padding=(
                ft.Padding.symmetric(horizontal=4, vertical=6) if is_mobile else 16
            ),
            content=ft.Column(
                spacing=10 if is_mobile else 14,
                scroll=ft.ScrollMode.AUTO,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                expand=True,
                controls=[
                    filters_block,
                    results_col,
                ],
            ),
        )
        return calculator_container, refresh_calculator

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

    @staticmethod
    def _payment_search_blob(payment: Payment) -> str:
        """Build a lowercase search string across payment fields and linked entities."""
        parts: list[str] = []
        if payment.amount is not None:
            parts.append(str(abs(payment.amount)))
        for val in (payment.category, payment.notes, payment.description):
            if val:
                parts.append(val)
        dt = payment.processing_date or payment.date
        if dt:
            parts.append(f"{dt:%d.%m.%Y}")
        if payment.car:
            parts.append(payment.car.name)
            if payment.car.plate_number:
                parts.append(payment.car.plate_number)
        if payment.tenant:
            parts.append(payment.tenant.name)
        if payment.rental:
            if payment.rental.car:
                parts.append(payment.rental.car.name)
                if payment.rental.car.plate_number:
                    parts.append(payment.rental.car.plate_number)
            if payment.rental.tenant:
                parts.append(payment.rental.tenant.name)
        return " ".join(parts).lower()

    @classmethod
    def _load_payments_page(
        cls,
        page: int = 1,
        page_size: int = FINANCES_PAGE_SIZE,
        *,
        search_query: str = "",
        type_filter: str = "all",
    ) -> tuple[list[Payment], int, int]:
        """Load one page of payments matching filters alongside filtered and total DB counts."""
        q = search_query.strip().lower()
        with session_factory() as db:
            db_total_count = db.scalar(select(func.count(Payment.id))) or 0

            base_stmt = select(Payment).options(
                selectinload(Payment.rental).selectinload(Rental.car),
                selectinload(Payment.rental).selectinload(Rental.tenant),
                selectinload(Payment.car),
                selectinload(Payment.tenant),
            )
            count_stmt = select(func.count(Payment.id))

            if type_filter == "income":
                base_stmt = base_stmt.where(Payment.type == PaymentType.income)
                count_stmt = count_stmt.where(Payment.type == PaymentType.income)
            elif type_filter == "expense":
                base_stmt = base_stmt.where(Payment.type == PaymentType.expense)
                count_stmt = count_stmt.where(Payment.type == PaymentType.expense)

            base_stmt = base_stmt.order_by(Payment.date.desc(), Payment.id.desc())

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
            filtered = [p for p in candidates if q in cls._payment_search_blob(p)]
            total_count = len(filtered)
            total_pages = max(1, (total_count + page_size - 1) // page_size)
            safe_page = max(1, min(page, total_pages))
            offset = (safe_page - 1) * page_size
            return filtered[offset : offset + page_size], total_count, db_total_count

    def build_finances_view(self) -> ft.View:
        """Build the finances view with paginated Operations and Calculator tabs."""
        is_mobile = (self.page.width or 1024) < 768

        fab = (
            self.build_fab("/add_payment", localization.add_operation)
            if is_mobile
            else None
        )

        calculator_tab_content, refresh_calculator = self.build_calculator_tab()
        file_picker = ft.FilePicker()

        ops_state: dict[str, object] = {
            "page": 1,
            "search": "",
            "type": "all",  # all | income | expense
        }

        def build_empty_operations_box(
            *, show_add_button: bool, message: str
        ) -> ft.Container:
            controls_list: list[ft.Control] = [
                ft.Icon(
                    ft.Icons.ATTACH_MONEY,
                    size=56,
                    color=ft.Colors.GREY_400,
                ),
                ft.Text(
                    message,
                    size=16,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                    text_align=ft.TextAlign.CENTER,
                ),
            ]
            if show_add_button:
                controls_list.append(
                    ft.Button(
                        localization.add_operation,
                        icon=ft.Icons.ADD,
                        on_click=lambda _: self.page.navigate("/add_payment"),
                    )
                )
            return ft.Container(
                padding=32,
                alignment=ft.Alignment.CENTER,
                expand=True,
                content=ft.Column(
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=12,
                    controls=controls_list,
                ),
            )

        payments_cards_col = ft.Column(
            spacing=10,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )

        def on_ops_page_change(new_page: int) -> None:
            ops_state["page"] = new_page
            logger.info(f"Finances operations page changed to {new_page}.")
            render_operations_page()
            self.page.update()

        pagination_bar, update_pagination_bar = self.build_pagination_bar(
            on_ops_page_change
        )

        on_card_click: Callable[[Payment], None] | None = None

        def render_operations_page() -> None:
            items, total_count, db_total_count = self._load_payments_page(
                page=int(ops_state["page"]),
                page_size=FINANCES_PAGE_SIZE,
                search_query=str(ops_state["search"]),
                type_filter=str(ops_state["type"]),
            )
            total_pages = max(
                1, (total_count + FINANCES_PAGE_SIZE - 1) // FINANCES_PAGE_SIZE
            )
            safe_page = max(1, min(int(ops_state["page"]), total_pages))
            ops_state["page"] = safe_page

            payments_cards_col.controls.clear()
            if items:
                for p in items:
                    payments_cards_col.controls.append(
                        self.create_payment_card(p, on_click=on_card_click)
                    )
            elif db_total_count == 0:
                payments_cards_col.controls.append(
                    build_empty_operations_box(
                        show_add_button=is_mobile,
                        message=localization.no_operations_history,
                    )
                )
            else:
                payments_cards_col.controls.append(
                    build_empty_operations_box(
                        show_add_button=False,
                        message=localization.no_operations_filtered,
                    )
                )

            update_pagination_bar(safe_page, total_pages, total_count)

        def refresh_all_panels() -> None:
            render_operations_page()
            refresh_calculator()
            self.page.update()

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
                    ops_state["page"] = 1
                    refresh_all_panels()
                else:
                    logger.warning(f"Failed to import statement from '{file.path}'.")
            except Exception:
                logger.exception(
                    "An error occurred while picking or importing PDF statement."
                )

        upload_button = ft.IconButton(
            icon=ft.Icons.UPLOAD_FILE,
            tooltip=localization.upload_statement,
            on_click=pick_pdf_click,
        )

        def on_ops_search_change(e: ft.ControlEvent) -> None:
            ops_state["search"] = e.control.value or ""
            ops_state["page"] = 1
            render_operations_page()
            self.page.update()

        def on_ops_type_change(e: ft.ControlEvent) -> None:
            ops_state["type"] = next(iter(e.control.selected), "all")
            ops_state["page"] = 1
            render_operations_page()
            self.page.update()

        ops_search_field = ft.TextField(
            hint_text=localization.search_operations_hint,
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            on_change=on_ops_search_change,
        )

        ops_type_filter = ft.SegmentedButton(
            selected=["all"],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            style=self.compact_segment_style(is_mobile),
            on_change=on_ops_type_change,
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
                    value="income",
                    label=ft.Text(
                        localization.incomes_plural,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
                ft.Segment(
                    value="expense",
                    label=ft.Text(
                        localization.expenses_plural,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
            ],
        )

        operations_list_panel = ft.Container(
            expand=True,
            padding=(
                ft.Padding.symmetric(horizontal=4, vertical=6)
                if is_mobile
                else ft.Padding.only(left=16, top=12, bottom=12)
            ),
            content=ft.Column(
                spacing=8 if is_mobile else 10,
                expand=True,
                controls=[
                    ft.Column(
                        spacing=6 if is_mobile else 8,
                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                        controls=[
                            ft.Row(
                                spacing=6,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                controls=[
                                    ft.Container(content=ops_search_field, expand=True),
                                    upload_button,
                                ],
                            ),
                            ops_type_filter,
                        ],
                    ),
                    payments_cards_col,
                    pagination_bar,
                ],
            ),
        )

        if is_mobile:
            render_operations_page()
            operations_tab_content: ft.Control = operations_list_panel
        else:
            right_panel_col = ft.Column(scroll=ft.ScrollMode.AUTO)

            def show_create_in_right_panel() -> None:
                right_panel_col.controls = [
                    self.build_payment_form(on_saved=on_desktop_saved)
                ]

            def on_desktop_saved() -> None:
                self.page.overlay.append(self.get_complete_snack_bar())
                ops_state["page"] = 1
                refresh_all_panels()

            def on_desktop_edit_done() -> None:
                self.page.overlay.append(self.get_complete_snack_bar())
                show_create_in_right_panel()
                refresh_all_panels()

            def on_desktop_edit_cancel() -> None:
                show_create_in_right_panel()
                self.page.update()

            def open_edit_in_right_panel(payment: Payment) -> None:
                right_panel_col.controls = [
                    self.build_payment_form(
                        payment_id=payment.id,
                        on_saved=on_desktop_edit_done,
                        on_deleted=on_desktop_edit_done,
                        on_cancel=on_desktop_edit_cancel,
                    )
                ]
                self.page.update()

            on_card_click = open_edit_in_right_panel
            show_create_in_right_panel()
            render_operations_page()

            right_panel = ft.Container(
                width=420,
                padding=ft.Padding.only(right=16, top=12, bottom=12),
                content=right_panel_col,
            )

            operations_tab_content = ft.Row(
                expand=True,
                spacing=16,
                vertical_alignment=ft.CrossAxisAlignment.START,
                controls=[operations_list_panel, right_panel],
            )

        def on_tab_change(e: ft.ControlEvent) -> None:
            if fab is not None:
                idx = int(getattr(e.control, "selected_index", 0) or 0)
                fab.visible = idx == 0
                self.page.update()

        tabs = ft.Tabs(
            length=2,
            selected_index=0,
            expand=True,
            on_change=on_tab_change,
            content=ft.Column(
                expand=True,
                controls=[
                    ft.TabBar(
                        tabs=[
                            ft.Tab(
                                label=localization.tab_operations,
                                icon=ft.Icons.LIST_ALT,
                            ),
                            ft.Tab(
                                label=localization.tab_calculator,
                                icon=ft.Icons.CALCULATE,
                            ),
                        ]
                    ),
                    ft.TabBarView(
                        expand=True,
                        controls=[operations_tab_content, calculator_tab_content],
                    ),
                ],
            ),
        )

        return ft.View(
            route="/finances",
            padding=0 if is_mobile else 10,
            navigation_bar=self.get_nav_bar(3),
            data="custom_scroll",
            controls=[tabs],
            floating_action_button=fab,
            floating_action_button_location=ft.FloatingActionButtonLocation.END_FLOAT,
        )

    def build_add_payment_view(
        self,
        rental_id: int | None = None,
        *,
        initial_type: str = "income",
        car_id: int | None = None,
        tenant_id: int | None = None,
    ) -> ft.View:
        """Build the standalone payment adding view (mobile / direct link)."""
        from_entity = car_id is not None or tenant_id is not None

        async def on_standalone_saved() -> None:
            self.page.overlay.append(self.get_complete_snack_bar())
            if from_entity:
                await self.go_back(None)
            else:
                await self.page.push_route("/finances")

        is_mobile = (self.page.width or 1024) < 768
        form = self.build_payment_form(
            initial_rental_id=rental_id,
            initial_type=initial_type,
            initial_car_id=car_id,
            initial_tenant_id=tenant_id,
            on_saved=on_standalone_saved,
            show_header=not is_mobile,
        )

        if car_id is not None:
            route = f"/add_payment/car/{car_id}"
        elif tenant_id is not None:
            route = f"/add_payment/tenant/{tenant_id}"
        elif rental_id is not None:
            route = f"/add_payment/{rental_id}"
        else:
            route = "/add_payment"

        return ft.View(
            route=route,
            padding=0 if is_mobile else 10,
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
                    padding=(
                        ft.Padding.symmetric(horizontal=4, vertical=6)
                        if is_mobile
                        else 16
                    ),
                    alignment=ft.Alignment.TOP_CENTER,
                )
            ],
        )

    def build_edit_payment_view(self, payment_id: int) -> ft.View:
        """Build the standalone payment editing/deleting view."""
        is_mobile = (self.page.width or 1024) < 768

        async def on_done() -> None:
            self.page.overlay.append(self.get_complete_snack_bar())
            await self.go_back(None)

        form = self.build_payment_form(
            payment_id=payment_id,
            on_saved=on_done,
            on_deleted=on_done,
            show_header=not is_mobile,
        )

        return ft.View(
            route=f"/payments/{payment_id}",
            padding=0 if is_mobile else 10,
            appbar=ft.AppBar(
                leading=ft.IconButton(ft.Icons.ARROW_BACK, on_click=self.go_back),
                title=ft.Text(
                    localization.operation_title.format(payment_id=payment_id),
                    size=22,
                    weight=ft.FontWeight.BOLD,
                ),
            ),
            navigation_bar=self.get_nav_bar(3),
            scroll=ft.ScrollMode.AUTO,
            controls=[
                ft.Container(
                    content=form,
                    padding=(
                        ft.Padding.symmetric(horizontal=4, vertical=6)
                        if is_mobile
                        else 16
                    ),
                    alignment=ft.Alignment.TOP_CENTER,
                )
            ],
        )

    def build_payment_form(
        self,
        *,
        payment_id: int | None = None,
        initial_rental_id: int | None = None,
        initial_type: str = "income",
        initial_car_id: int | None = None,
        initial_tenant_id: int | None = None,
        on_saved: Callable[[], Awaitable[None] | None] | None = None,
        on_deleted: Callable[[], Awaitable[None] | None] | None = None,
        on_cancel: Callable[[], Awaitable[None] | None] | None = None,
        show_header: bool = True,
    ) -> ft.Container:
        """Build a reusable income/expense form supporting creation, editing, and deletion."""
        with session_factory() as db:
            editing_payment = (
                db.get(Payment, payment_id) if payment_id is not None else None
            )
            if payment_id is not None and editing_payment is None:
                return ft.Container(
                    padding=16,
                    border_radius=14,
                    bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                    border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                    content=ft.Column(
                        spacing=10,
                        controls=[
                            ft.Text(
                                localization.operation_not_found,
                                size=16,
                                weight=ft.FontWeight.BOLD,
                            ),
                            *(
                                [
                                    ft.OutlinedButton(
                                        localization.close,
                                        on_click=lambda _: on_cancel(),
                                    )
                                ]
                                if on_cancel is not None
                                else []
                            ),
                        ],
                    ),
                )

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
            if editing_payment is not None:
                if editing_payment.car_id is not None and all(
                    c.id != editing_payment.car_id for c in cars_list
                ):
                    linked_car = db.get(Car, editing_payment.car_id)
                    if linked_car is not None:
                        cars_list.append(linked_car)
                if editing_payment.tenant_id is not None and all(
                    t.id != editing_payment.tenant_id for t in tenants_list
                ):
                    linked_tenant = db.get(Tenant, editing_payment.tenant_id)
                    if linked_tenant is not None:
                        tenants_list.append(linked_tenant)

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

        is_edit = editing_payment is not None
        is_parsed_edit = bool(editing_payment and editing_payment.is_parsed)

        if editing_payment is not None:
            init_type = (
                "income"
                if editing_payment.type == PaymentType.income
                else "expense"
            )
            init_rental_id = (
                editing_payment.rental_id
                if editing_payment.rental_id in rental_meta
                else None
            )
            if (
                editing_payment.car_id is not None
                and editing_payment.car_id in cars_by_id
            ):
                init_target = "car"
                init_car_id = editing_payment.car_id
                init_tenant_id = None
            elif (
                editing_payment.tenant_id is not None
                and editing_payment.tenant_id in tenants_by_id
            ):
                init_target = "tenant"
                init_car_id = None
                init_tenant_id = editing_payment.tenant_id
            else:
                init_target = "general"
                init_car_id = None
                init_tenant_id = None
            init_proc_dt = (
                editing_payment.processing_date
                or editing_payment.date
                or datetime.now()
            )
            init_amount_str = self._format_money(abs(editing_payment.amount))
            init_category_str = editing_payment.category or ""
            init_notes_str = editing_payment.notes or ""
        else:
            init_type = (
                "expense"
                if initial_type == "expense"
                or initial_car_id is not None
                or initial_tenant_id is not None
                else "income"
            )
            init_rental_id = (
                initial_rental_id if initial_rental_id in rental_meta else None
            )
            init_target = "general"
            init_car_id = None
            init_tenant_id = None
            if initial_car_id is not None and initial_car_id in cars_by_id:
                init_target = "car"
                init_car_id = initial_car_id
            elif initial_tenant_id is not None and initial_tenant_id in tenants_by_id:
                init_target = "tenant"
                init_tenant_id = initial_tenant_id
            init_proc_dt = datetime.now()
            init_amount_str = ""
            init_category_str = ""
            init_notes_str = ""

        state: dict[str, object] = {
            "type": init_type,
            "rental_id": init_rental_id,
            "expense_target": init_target,  # general | car | tenant
            "car_id": init_car_id,
            "tenant_id": init_tenant_id,
            "processing_date": init_proc_dt,
        }

        # --- Переключатель Доход / Расход ---
        def on_type_change(e: ft.ControlEvent) -> None:
            mode = next(iter(e.control.selected), "income")
            state["type"] = mode
            is_income = mode == "income"
            income_section.visible = is_income
            expense_section.visible = not is_income
            self.page.update()

        is_mobile = (self.page.width or 1024) < 768
        type_toggle = ft.SegmentedButton(
            selected=[init_type],
            disabled=is_parsed_edit,
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            style=self.compact_segment_style(is_mobile),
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
            value=init_amount_str,
            disabled=is_parsed_edit,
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
            disabled=is_parsed_edit,
            on_click=lambda _: self.page.show_dialog(date_picker),
        )

        # --- Секция ДОХОД: выбор аренды в BottomSheet + подсказка + чипы ---
        rental_title_text = ft.Text(
            localization.no_rental_link,
            size=14,
            weight=ft.FontWeight.W_600,
            color=ft.Colors.ON_SURFACE,
            max_lines=1,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
        rental_sub_text = ft.Text(
            localization.tap_to_select_rental,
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
                    localization.rental_tariff_paid_remaining.format(
                        price=price_str,
                        paid=paid_str,
                        remaining=rem_str,
                        cur=cur,
                    )
                )
                rental_chips_row.controls.clear()
                rental_chips_row.visible = not is_parsed_edit
                if not is_parsed_edit:
                    if m["price"] > 0:
                        rental_chips_row.controls.append(
                            ft.Chip(
                                label=ft.Text(
                                    localization.chip_tariff.format(
                                        price=price_str, cur=cur
                                    )
                                ),
                                on_click=lambda _, v=m["price"]: apply_quick_amount(v),
                            )
                        )
                    if m["remaining"] > 0:
                        rental_chips_row.controls.append(
                            ft.Chip(
                                label=ft.Text(
                                    localization.chip_remaining.format(
                                        remaining=rem_str, cur=cur
                                    )
                                ),
                                on_click=lambda _, v=m["remaining"]: apply_quick_amount(v),
                            )
                        )
                rental_hint_box.visible = True
            else:
                rental_title_text.value = localization.no_rental_link
                rental_sub_text.value = localization.tap_to_select_rental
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
                                    localization.no_rental_link,
                                    weight=ft.FontWeight.W_500,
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
                                        localization.rental_tariff_remaining.format(
                                            price=price_str,
                                            remaining=rem_str,
                                            cur=cur,
                                        ),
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
                            localization.no_matching_rentals,
                            size=13,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        )
                    )

            search_field = ft.TextField(
                hint_text=localization.search_rentals_hint,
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
                                        localization.choose_rental_title,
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
            visible=(init_type == "income"),
            controls=[rental_selector, rental_hint_box],
        )

        # --- Секция РАСХОД: выбор объекта (Общий / Машина / Водитель) + категории ---
        entity_title_text = ft.Text(
            localization.not_selected,
            size=14,
            weight=ft.FontWeight.W_600,
        )
        category_input = ft.TextField(
            label=localization.category_label,
            hint_text=localization.category_hint,
            value=init_category_str,
        )
        category_chips_row = ft.Row(wrap=True, spacing=6)

        def get_categories_for_target() -> list[str]:
            target = state["expense_target"]
            if target == "car":
                keys = CAR_EXPENSE_CATEGORY_KEYS
            elif target == "tenant":
                keys = TENANT_EXPENSE_CATEGORY_KEYS
            else:
                keys = GENERAL_EXPENSE_CATEGORY_KEYS
            return [getattr(localization, k) for k in keys]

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
                    entity_title_text.value = localization.select_car_prompt
            elif target == "tenant":
                entity_selector.visible = True
                tid = state["tenant_id"]
                if tid is not None and tid in tenants_by_id:
                    t = tenants_by_id[tid]
                    entity_title_text.value = localization.driver_label.format(
                        tenant_name=t.name
                    )
                else:
                    entity_title_text.value = localization.select_driver_prompt
            else:
                entity_selector.visible = False

        def on_form_entity_selected(item_id: int) -> None:
            if state["expense_target"] == "car":
                state["car_id"] = item_id
                state["tenant_id"] = None
            else:
                state["tenant_id"] = item_id
                state["car_id"] = None
            refresh_entity_selector()

        entity_selector = ft.Container(
            visible=False,
            padding=12,
            border_radius=10,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            on_click=lambda _: self._open_entity_picker_sheet(
                str(state["expense_target"]),
                cars_list,
                tenants_list,
                on_form_entity_selected,
            ),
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
            selected=[init_target],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            on_change=on_expense_target_change,
            segments=[
                ft.Segment(value="general", label=ft.Text(localization.target_general)),
                ft.Segment(value="car", label=ft.Text(localization.target_car)),
                ft.Segment(value="tenant", label=ft.Text(localization.target_driver)),
            ],
        )

        refresh_entity_selector()
        refresh_category_chips()

        expense_section = ft.Column(
            spacing=8,
            visible=(init_type == "expense"),
            controls=[
                expense_target_toggle,
                entity_selector,
                category_chips_row,
                category_input,
            ],
        )

        notes_input = ft.TextField(
            label=localization.notes,
            value=init_notes_str,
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
            if not is_parsed_edit:
                raw_amount = (amount_input.value or "").strip().replace(",", ".")
                try:
                    amount_value = Decimal(raw_amount)
                except InvalidOperation:
                    amount_value = Decimal(0)

                if not raw_amount or amount_value <= 0:
                    logger.warning(
                        f"Payment save rejected: invalid amount '{amount_input.value}'."
                    )
                    error_text.value = f"{localization.invalid_input_greater_than_zero}"
                    error_container.visible = True
                    self.page.update()
                    return
            else:
                amount_value = abs(editing_payment.amount)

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
                    if is_edit:
                        db_payment = db.get(Payment, payment_id)
                        if db_payment is None:
                            logger.warning(f"Payment ID={payment_id} not found during update.")
                            error_text.value = f"{localization.operation_not_found}."
                            error_container.visible = True
                            self.page.update()
                            return
                        if not db_payment.is_parsed:
                            db_payment.amount = amount_value
                            db_payment.type = payment_type
                            db_payment.date = proc_dt
                            db_payment.processing_date = proc_dt
                        if not (db_payment.is_parsed and is_income):
                            db_payment.category = category_val
                        db_payment.rental_id = rental_id
                        db_payment.car_id = car_id
                        db_payment.tenant_id = tenant_id
                        db_payment.notes = notes_val
                        db.commit()
                        logger.info(
                            f"PAYMENT updated. ID: {db_payment.id} is_parsed={db_payment.is_parsed} "
                            f"rental_id={rental_id} car_id={car_id} tenant_id={tenant_id} "
                            f"category={db_payment.category!r}"
                        )
                    else:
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
                logger.exception(
                    f"Failed to {'update' if is_edit else 'create'} payment."
                )
                error_text.value = localization.operation_save_failed
                error_container.visible = True
                self.page.update()
                return

            if not is_edit:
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

        delete_button: ft.Control = ft.Container()
        if is_edit:

            def open_delete_dialog(e: ft.ControlEvent) -> None:
                def close_dialog(ev: ft.ControlEvent) -> None:
                    del_dialog.open = False
                    self.page.update()

                async def confirm_delete(ev: ft.ControlEvent) -> None:
                    del_dialog.open = False
                    try:
                        with session_factory() as db:
                            db_payment = db.get(Payment, payment_id)
                            if db_payment is not None:
                                db.delete(db_payment)
                                db.commit()
                                logger.info(
                                    f"PAYMENT deleted permanently. ID: {payment_id} "
                                    f"is_parsed={is_parsed_edit}"
                                )
                            else:
                                logger.warning(
                                    f"Payment ID={payment_id} not found during deletion."
                                )
                    except Exception:
                        logger.exception(f"Failed to delete payment ID={payment_id}.")
                        error_text.value = localization.operation_delete_failed
                        error_container.visible = True
                        self.page.update()
                        return

                    cb = on_deleted or on_saved
                    if cb is not None:
                        res = cb()
                        if inspect.isawaitable(res):
                            await res

                del_msg = (
                    localization.delete_parsed_operation_confirm
                    if is_parsed_edit
                    else localization.delete_operation_confirm
                )
                del_dialog = ft.AlertDialog(
                    title=ft.Text(localization.delete_operation_title),
                    content=ft.Text(del_msg),
                    actions=[
                        ft.TextButton(localization.back, on_click=close_dialog),
                        ft.TextButton(
                            localization.delete,
                            on_click=confirm_delete,
                            style=ft.ButtonStyle(color=ft.Colors.ERROR),
                        ),
                    ],
                )
                if del_dialog not in self.page.overlay:
                    self.page.overlay.append(del_dialog)
                del_dialog.open = True
                self.page.update()

            delete_button = ft.OutlinedButton(
                localization.delete,
                icon=ft.Icons.DELETE_OUTLINE,
                on_click=open_delete_dialog,
            )

        form_title_row = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text(
                    localization.edit_operation_header.format(payment_id=payment_id)
                    if is_edit
                    else f"💰 {localization.new_operation}",
                    size=20,
                    weight=ft.FontWeight.BOLD,
                    expand=True,
                ),
                *(
                    [
                        ft.IconButton(
                            ft.Icons.CLOSE,
                            tooltip=localization.cancel,
                            on_click=lambda _: on_cancel(),
                        )
                    ]
                    if on_cancel is not None
                    else []
                ),
            ],
        )

        parsed_banner_controls: list[ft.Control] = []
        if is_parsed_edit and editing_payment is not None:
            desc_line = (
                f"\n{editing_payment.description}"
                if editing_payment.description
                else ""
            )
            parsed_banner_controls.append(
                ft.Container(
                    padding=10,
                    border_radius=10,
                    bgcolor=ft.Colors.SECONDARY_CONTAINER,
                    content=ft.Row(
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                        controls=[
                            ft.Icon(
                                ft.Icons.ACCOUNT_BALANCE,
                                size=18,
                                color=ft.Colors.ON_SECONDARY_CONTAINER,
                            ),
                            ft.Text(
                                localization.sberbank_statement_readonly_hint.format(
                                    desc_line=desc_line
                                ),
                                size=12,
                                color=ft.Colors.ON_SECONDARY_CONTAINER,
                                expand=True,
                            ),
                        ],
                    ),
                )
            )

        form_controls: list[ft.Control] = []
        if show_header:
            form_controls.append(form_title_row)
        form_controls.extend(
            [
                *parsed_banner_controls,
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
                    alignment=(
                        ft.MainAxisAlignment.SPACE_BETWEEN
                        if is_edit
                        else ft.MainAxisAlignment.END
                    ),
                    controls=(
                        [delete_button, save_button]
                        if is_edit
                        else [save_button]
                    ),
                ),
            ]
        )

        return ft.Container(
            padding=10 if is_mobile else 16,
            border_radius=10 if is_mobile else 14,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            content=ft.Column(
                spacing=10 if is_mobile else 12,
                controls=form_controls,
            ),
        )
