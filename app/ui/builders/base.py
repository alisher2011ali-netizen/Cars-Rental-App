from datetime import datetime

import flet as ft
from core.models import Car, Payment, PaymentType, Rental, Tenant
from services.connector import Connector
from services.localization import localization


class Builder:
    """Provide reusable UI component builders and layout scaffolds for views."""

    def __init__(
        self,
        page: ft.Page,
    ) -> None:
        self.page = page
        self.prefs = ft.SharedPreferences()
        self.connector = Connector()
        self.current_image_indices = {}

    red_border = ft.OutlineInputBorder(side=ft.BorderSide(color=ft.Colors.RED))
    black_border = ft.OutlineInputBorder(side=ft.BorderSide(color=ft.Colors.BLACK))

    def get_nav_bar(self, current_index: int) -> ft.NavigationBar:
        """Build the global bottom navigation bar with localized destination tabs."""
        return ft.NavigationBar(
            destinations=[
                ft.NavigationBarDestination(
                    icon=ft.Icons.KEY, label=localization.rentals
                ),
                ft.NavigationBarDestination(
                    icon=ft.Icons.CAR_RENTAL, label=localization.cars
                ),
                ft.NavigationBarDestination(
                    icon=ft.Icons.PERSON, label=localization.tenants
                ),
                ft.NavigationBarDestination(
                    icon=ft.Icons.ATTACH_MONEY, label=localization.finances
                ),
                ft.NavigationBarDestination(
                    icon=ft.Icons.SETTINGS, label=localization.settings
                ),
            ],
            selected_index=current_index,
            on_change=self._handle_nav_change,
        )

    async def _handle_nav_change(self, e: ft.ControlEvent) -> None:
        match e.control.selected_index:
            case 0:
                await self.page.push_route("/rentals")
            case 1:
                await self.page.push_route("/cars")
            case 2:
                await self.page.push_route("/tenants")
            case 3:
                await self.page.push_route("/finances")
            case 4:
                await self.page.push_route("/settings")

    async def go_back(self, e=None) -> None:
        """Возвращает на предыдущий экран из истории или на главную, если история пуста."""
        if len(self.page.views) > 1:
            self.page.views.pop()
            top_view = self.page.views[-1]
            await self.page.push_route(top_view.route)
        else:
            await self.page.push_route("/rentals")

    def create_car_card(
        self, car: Car, car_images: list[str] | None = None
    ) -> ft.Container:
        """Create a vehicle card."""
        car_images = car_images or []
        self.current_image_indices[car.id] = 0

        async def go_to_details(e: ft.ControlEvent) -> None:
            await self.page.push_route(f"/cars/{car.id}")

        plate_badge = ft.Container(
            content=ft.Row(
                [
                    ft.Text(
                        car.plate_number.upper(),
                        size=14,
                        weight=ft.FontWeight.BOLD,
                        color=ft.Colors.BLACK,
                    ),
                    ft.Container(
                        width=1,
                        height=16,
                        bgcolor=ft.Colors.BLACK_54,
                    ),
                    ft.Column(
                        [
                            ft.Text(
                                car.region_code,
                                size=10,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.BLACK,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.CENTER,
                        spacing=0,
                    ),
                ],
                alignment=ft.MainAxisAlignment.CENTER,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=6,
            ),
            bgcolor=ft.Colors.WHITE,
            border=ft.Border.all(1.5, ft.Colors.BLACK_87),
            border_radius=4,
            padding=ft.Padding.symmetric(horizontal=8, vertical=2),
        )

        if car_images:
            indicator = ft.Text(
                f"1/{len(car_images)}",
                size=12,
                weight=ft.FontWeight.BOLD,
                color=ft.Colors.ON_SURFACE_VARIANT,
            )

            image_container = ft.Container(
                content=ft.Image(
                    src=car_images[0],
                    fit=ft.BoxFit.COVER,
                ),
                aspect_ratio=4 / 3,
                border_radius=8,
                clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            )

            # Track accumulated drag offset and lock further triggers until the gesture ends to avoid rapid multi-skips
            drag_state = {"accumulated_delta": 0.0, "swiped": False}
            threshold = 40.0

            def on_horizontal_drag_start(e: ft.DragStartEvent) -> None:
                drag_state["accumulated_delta"] = 0.0
                drag_state["swiped"] = False

            def on_horizontal_drag_update(e: ft.DragUpdateEvent) -> None:
                if drag_state["swiped"]:
                    return

                drag_state["accumulated_delta"] += e.primary_delta or 0.0

                if drag_state["accumulated_delta"] > threshold:
                    self._prev_image(car.id, car_images, image_container, indicator)
                    drag_state["swiped"] = True
                elif drag_state["accumulated_delta"] < -threshold:
                    self._next_image(car.id, car_images, image_container, indicator)
                    drag_state["swiped"] = True

            def on_horizontal_drag_end(e: ft.DragEndEvent) -> None:
                drag_state["accumulated_delta"] = 0.0
                drag_state["swiped"] = False

            image_with_swipe = ft.GestureDetector(
                content=image_container,
                on_horizontal_drag_start=on_horizontal_drag_start,
                on_horizontal_drag_update=on_horizontal_drag_update,
                on_horizontal_drag_end=on_horizontal_drag_end,
                on_tap=go_to_details,
            )

        else:
            image_container = ft.Container(
                content=ft.Column(
                    [
                        ft.Icon(
                            ft.Icons.DIRECTIONS_CAR,
                            size=48,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                        ft.Text(
                            localization.no_images,
                            size=14,
                            weight=ft.FontWeight.BOLD,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=6,
                ),
                aspect_ratio=4 / 3,
                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
                alignment=ft.Alignment.CENTER,
                border_radius=8,
            )
            image_with_swipe = ft.GestureDetector(
                content=image_container,
                on_tap=go_to_details,
            )
            indicator = ft.Text()

        return ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text(
                                car.name,
                                size=18,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.ON_SURFACE,
                                overflow=ft.TextOverflow.ELLIPSIS,
                                expand=True,
                            ),
                            plate_badge,
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    image_with_swipe,
                    ft.Row(
                        [indicator],
                        alignment=ft.MainAxisAlignment.CENTER,
                    ),
                ],
                spacing=8,
            ),
            margin=ft.Margin.symmetric(horizontal=5, vertical=6),
            padding=12,
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            on_click=go_to_details,
        )

    def _next_image(
        self,
        car_id: int,
        images: list[str],
        image_container: ft.Container,
        indicator: ft.Text,
    ):
        if not images:
            return

        current = self.current_image_indices.get(car_id, 0)

        if current < len(images) - 1:
            self.current_image_indices[car_id] = current + 1
            image_container.content.src = images[current + 1]
            image_container.update()

            indicator.value = f"{current + 2}/{len(images)}"
            indicator.update()

    def _prev_image(
        self,
        car_id: int,
        images: list[str],
        image_container: ft.Container,
        indicator: ft.Text,
    ):
        if not images:
            return

        current = self.current_image_indices.get(car_id, 0)
        if current > 0:
            self.current_image_indices[car_id] = current - 1
            image_container.content.src = images[current - 1]
            image_container.update()

            indicator.value = f"{current}/{len(images)}"
            indicator.update()

    def build_snack_bar(self, text: str) -> ft.SnackBar:
        return ft.SnackBar(
            content=ft.Text(text),
            action=ft.SnackBarAction(label="OK"),
            duration=ft.Duration(seconds=5),
            open=True,
        )

    def get_complete_snack_bar(self) -> ft.SnackBar:
        return self.build_snack_bar(localization.added_successfully)

    def build_not_data_view(
        self,
        title: ft.Control,
        icon: ft.Icon,
        text: str,
        button_text: str,
        button_route: str,
        route: str,
        nav_bar_idx: int,
        fab: ft.FloatingActionButton,
    ) -> ft.View:
        """Build an empty-state view."""

        return ft.View(
            route=route,
            navigation_bar=self.get_nav_bar(nav_bar_idx),
            controls=[
                ft.Container(
                    content=ft.Column(
                        [
                            title,
                            ft.Container(
                                content=ft.Column(
                                    [
                                        icon,
                                        ft.Text(
                                            text,
                                            size=18,
                                            weight=ft.FontWeight.BOLD,
                                            color=ft.Colors.ON_SURFACE_VARIANT,
                                            align=ft.Alignment.CENTER,
                                        ),
                                        ft.TextButton(
                                            button_text,
                                            icon=ft.Icons.ADD,
                                            on_click=lambda _: self.page.run_task(
                                                self.page.push_route, button_route
                                            ),
                                            align=ft.Alignment.CENTER,
                                        ),
                                    ],
                                ),
                                padding=40,
                                alignment=ft.Alignment.CENTER,
                            ),
                        ]
                    ),
                    alignment=ft.Alignment.CENTER,
                ),
            ],
            floating_action_button=fab,
            floating_action_button_location=ft.FloatingActionButtonLocation.END_FLOAT,
        )

    def build_fab(self, route: str, text: str) -> ft.FloatingActionButton:
        return ft.FloatingActionButton(
            icon=ft.Icons.ADD,
            on_click=lambda _: self.page.run_task(self.page.push_route, route),
            tooltip=ft.Tooltip(text),
        )

    def get_back_button(self) -> ft.Button:
        return ft.Button(
            localization.back,
            icon=ft.Icons.ARROW_BACK,
            on_click=self.go_back,
        )

    def create_tenant_card(self, tenant: Tenant) -> ft.Container:
        """Create a tenant card."""

        def on_phone_number_tap(tenant_phone: str) -> None:
            self.page.clipboard.set(tenant_phone)
            snack = ft.SnackBar(ft.Text(localization.copied), open=True)
            self.page.overlay.append(snack)

        if not tenant.avatar:
            first_letter = tenant.name[0].upper()
            avatar = ft.CircleAvatar(
                content=ft.Text(
                    first_letter,
                    size=22,
                    weight=ft.FontWeight.BOLD,
                    color=ft.Colors.ON_PRIMARY_CONTAINER,
                ),
                bgcolor=ft.Colors.PRIMARY_CONTAINER,
                radius=28,
            )
        else:
            avatar = ft.CircleAvatar(
                foreground_image_src=tenant.avatar.path,
                radius=28,
            )

        async def go_to_details(e):
            await self.page.push_route(f"/tenants/{tenant.id}")

        return ft.Container(
            content=ft.Row(
                controls=[
                    avatar,
                    ft.Column(
                        controls=[
                            ft.Text(
                                tenant.name,
                                size=16,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.ON_SURFACE,
                                overflow=ft.TextOverflow.ELLIPSIS,
                                max_lines=1,
                            ),
                            ft.Row(
                                controls=[
                                    ft.Icon(
                                        ft.Icons.PHONE,
                                        size=14,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                    ft.Text(
                                        tenant.phone_number,
                                        size=14,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                        on_tap=lambda _, p=tenant.phone_number: (
                                            on_phone_number_tap(p)
                                        ),
                                    ),
                                ],
                                spacing=4,
                            ),
                        ],
                        spacing=4,
                        expand=True,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.CHEVRON_RIGHT,
                        icon_color=ft.Colors.ON_SURFACE_VARIANT,
                        on_click=go_to_details,
                    ),
                ],
                alignment=ft.MainAxisAlignment.START,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=12,
            ),
            margin=ft.Margin.symmetric(horizontal=5, vertical=4),
            padding=12,
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            on_click=go_to_details,
        )

    def create_payment_card(self, payment: Payment) -> ft.Container:
        payment_type = "+" if payment.type == PaymentType.income else "-"

        text_color = (
            ft.Colors.PRIMARY if payment.type == PaymentType.income else ft.Colors.ERROR
        )

        # Strip redundant decimal zeros to show compact currency amounts (e.g. 1500 instead of 1500.00)
        formatted_amount = f"{abs(payment.amount):.2f}".rstrip("0").rstrip(".")

        if not payment.is_parsed:
            payment_card = self._create_not_parsed_payment_card(
                payment, payment_type, formatted_amount, text_color
            )

        elif payment.is_parsed:
            payment_card = self._create_parsed_payment_card(
                payment, payment_type, formatted_amount, text_color
            )

        return payment_card

    def _create_not_parsed_payment_card(
        self,
        payment: Payment,
        payment_type: str,
        formatted_amount: str,
        text_color: ft.ColorValue,
    ) -> ft.Container:
        """Create a financial card for manual payments."""
        return ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Row(
                                [
                                    ft.Text(
                                        f"{payment_type}{formatted_amount}",
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                        color=text_color,
                                    ),
                                    ft.Text(
                                        localization.currency,
                                        size=14,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                ],
                                spacing=5,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    ),
                    ft.Text(
                        f"{localization.notes}:\n{payment.notes}",
                        size=14,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                    ),
                ],
                spacing=5,
            ),
            bgcolor=ft.Colors.SECONDARY_CONTAINER,
            padding=10,
            border_radius=8,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
        )

    def _create_parsed_payment_card(
        self,
        payment: Payment,
        payment_type: str,
        formatted_amount: str,
        text_color: ft.ColorValue,
    ) -> ft.Container:
        """Create a financial card displaying bank statement metadata."""
        op_date_str = (
            payment.operation_date.strftime("%d.%m.%Y %H:%M")
            if payment.operation_date
            else ""
        )

        return ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Row(
                                [
                                    ft.Text(
                                        f"{payment_type}{formatted_amount}",
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                        color=text_color,
                                    ),
                                    ft.Text(
                                        localization.currency,
                                        size=14,
                                        color=ft.Colors.ON_SECONDARY_CONTAINER,
                                    ),
                                ],
                                spacing=5,
                            ),
                            ft.Row(
                                [
                                    ft.Icon(
                                        ft.Icons.ACCOUNT_BALANCE,
                                        size=14,
                                        color=ft.Colors.ON_SECONDARY_CONTAINER,
                                    ),
                                    ft.Text(
                                        localization.sberbank,
                                        size=12,
                                        color=ft.Colors.ON_SECONDARY_CONTAINER,
                                    ),
                                ],
                                spacing=2,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    ),
                    ft.Text(
                        payment.description or localization.no_description,
                        size=14,
                        max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS,
                        color=ft.Colors.ON_SECONDARY_CONTAINER,
                    ),
                    ft.Row(
                        [
                            ft.Text(
                                payment.category or "",
                                size=12,
                                color=ft.Colors.ON_SURFACE_VARIANT,
                            ),
                            ft.Text(
                                op_date_str,
                                size=12,
                                color=ft.Colors.ON_SURFACE_VARIANT,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    ),
                ],
                spacing=5,
            ),
            bgcolor=ft.Colors.SECONDARY_CONTAINER,
            padding=10,
            border_radius=8,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
        )

    def create_rental_card(self, rental: Rental) -> ft.Container:
        """Render a rental card."""
        status = rental.status.value
        match status:
            case "active":
                status_text = localization.active
                status_color = ft.Colors.GREEN_500
                badge_bg = ft.Colors.GREEN_50
            case "completed":
                status_text = localization.completed
                status_color = ft.Colors.BLACK_87
                badge_bg = ft.Colors.GREY_100
            case "cancelled":
                status_text = localization.cancelled
                status_color = ft.Colors.RED_500
                badge_bg = ft.Colors.RED_50
            case _:
                status_text = localization.other
                status_color = ft.Colors.GREY_500
                badge_bg = ft.Colors.GREY_100

        start_str = (
            rental.start_date.strftime("%d.%m.%Y")
            if isinstance(rental.start_date, datetime)
            else str(rental.start_date)
        )
        end_str = (
            rental.end_date.strftime("%d.%m.%Y")
            if isinstance(rental.end_date, datetime)
            else str(rental.end_date)
        )

        return ft.Container(
            content=ft.Column(
                [
                    # Status badge
                    ft.Container(
                        content=ft.Text(
                            f"{localization.status}: {status_text}",
                            size=12,
                            weight=ft.FontWeight.BOLD,
                            color=status_color,
                        ),
                        bgcolor=badge_bg,
                        padding=ft.Padding(4, 6),
                        border_radius=6,
                    ),
                    ft.Divider(color=ft.Colors.OUTLINE_VARIANT, height=1),
                    # Vehicle
                    ft.Row(
                        [
                            ft.Icon(
                                ft.Icons.DIRECTIONS_CAR,
                                size=22,
                                color=ft.Colors.ON_SURFACE_VARIANT,
                            ),
                            ft.Column(
                                [
                                    ft.Text(
                                        rental.car.name,
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.ON_SURFACE,
                                    ),
                                    ft.Text(
                                        f"{localization.plate_number} {rental.car.plate_number}",
                                        size=13,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.START,
                        spacing=8,
                    ),
                    # Tenant
                    ft.Row(
                        [
                            ft.Icon(
                                ft.Icons.PERSON,
                                size=22,
                                color=ft.Colors.ON_SURFACE_VARIANT,
                            ),
                            ft.Column(
                                [
                                    ft.Text(
                                        rental.tenant.name,
                                        size=16,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.ON_SURFACE,
                                    ),
                                    ft.Text(
                                        rental.tenant.phone_number,
                                        size=13,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                ],
                                spacing=2,
                                expand=True,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.START,
                        spacing=8,
                    ),
                    # Dates
                    ft.Row(
                        [
                            ft.Column(
                                [
                                    ft.Text(
                                        f"{localization.start}:",
                                        size=12,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                    ft.Text(
                                        start_str,
                                        size=14,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.ON_SURFACE,
                                    ),
                                ],
                                spacing=1,
                                expand=True,
                            ),
                            ft.Icon(
                                ft.Icons.ARROW_FORWARD,
                                size=18,
                                color=ft.Colors.ON_SURFACE_VARIANT,
                            ),
                            ft.Column(
                                [
                                    ft.Text(
                                        f"{localization.end}:",
                                        size=12,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                    ft.Text(
                                        end_str,
                                        size=14,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.ON_SURFACE,
                                    ),
                                ],
                                spacing=1,
                                expand=True,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        spacing=6,
                    ),
                    # Total income
                    ft.Row(
                        [
                            ft.Icon(
                                ft.Icons.ATTACH_MONEY,
                                size=20,
                                color=ft.Colors.GREEN_500,
                            ),
                            ft.Text(
                                f"{localization.income_in_total}: {format(rental.total_cost, '.2f')} {localization.currency}",
                                size=14,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.ON_SURFACE,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.START,
                        spacing=8,
                    ),
                ],
                spacing=0,
            ),
            padding=14,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            border_radius=14,
            shadow=ft.BoxShadow(
                spread_radius=0,
                blur_radius=12,
                color=ft.Colors.SHADOW,
                offset=ft.Offset(0, 6),
                blur_style=ft.BlurStyle.NORMAL,
            ),
        )
