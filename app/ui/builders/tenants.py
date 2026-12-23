import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

import flet as ft
from core.config import resolve_image_path
from core.models import (
    Image,
    ImageType,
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


class TenantBuilder(Builder):
    """Build UI views and controls for tenant directory browsing and creation."""

    @staticmethod
    def filter_tenants(
        tenants: list[Tenant],
        *,
        search_query: str = "",
        status_filter: str = "active",
    ) -> list[Tenant]:
        """Filter tenants by archive/debt filter and search query (name/phone)."""
        q = search_query.strip().lower()
        result: list[Tenant] = []
        for t in tenants:
            if status_filter == "active":
                if t.is_archived:
                    continue
            elif status_filter == "debt":
                if t.is_archived or (t.debt_sum or 0) <= 0:
                    continue
            elif status_filter == "archived" and not t.is_archived:
                continue

            if q:
                blob = f"{t.name} {t.phone_number}".lower()
                if q not in blob:
                    continue
            result.append(t)
        return result

    def build_tenants_view(self) -> ft.View:
        """Build the tenants list view with lightweight search and status filter."""
        with session_factory() as db:
            stmt = (
                select(Tenant)
                .options(selectinload(Tenant.avatar))
                .order_by(Tenant.name.asc())
            )
            tenants_list = list(db.scalars(stmt).all())

        fab = self.build_fab("/add_tenant", localization.add_tenant)
        is_mobile = (self.page.width or 1024) < 768

        if not tenants_list:
            return self.build_not_data_view(
                title=None,
                icon=ft.Icon(
                    ft.Icons.PERSON,
                    size=60,
                    color=ft.Colors.GREY_400,
                    align=ft.Alignment.CENTER,
                ),
                text=localization.no_added_tenants,
                button_text=localization.add_tenant,
                button_route="/add_tenant",
                route="/tenants",
                nav_bar_idx=2,
                fab=fab,
            )

        tenant_state: dict[str, str] = {"search": "", "status": "active"}

        tenants_content = ft.Column(
            controls=[],
            spacing=8,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )

        def render_tenants() -> None:
            filtered = self.filter_tenants(
                tenants_list,
                search_query=tenant_state["search"],
                status_filter=tenant_state["status"],
            )
            tenants_content.controls.clear()
            if filtered:
                for tenant in filtered:
                    tenants_content.controls.append(self.create_tenant_card(tenant))
            else:
                tenants_content.controls.append(
                    ft.Container(
                        expand=True,
                        alignment=ft.Alignment.CENTER,
                        padding=32,
                        content=ft.Column(
                            alignment=ft.MainAxisAlignment.CENTER,
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=10,
                            controls=[
                                ft.Icon(
                                    ft.Icons.PERSON_SEARCH,
                                    size=52,
                                    color=ft.Colors.GREY_400,
                                ),
                                ft.Text(
                                    localization.no_tenants_filtered,
                                    size=16,
                                    color=ft.Colors.ON_SURFACE_VARIANT,
                                    text_align=ft.TextAlign.CENTER,
                                ),
                            ],
                        ),
                    )
                )

        def on_search_change(e: ft.ControlEvent) -> None:
            tenant_state["search"] = e.control.value or ""
            render_tenants()
            self.page.update()

        def on_status_change(e: ft.ControlEvent) -> None:
            tenant_state["status"] = next(iter(e.control.selected), "active")
            render_tenants()
            self.page.update()

        search_field = ft.TextField(
            hint_text=localization.search_tenants_hint,
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            on_change=on_search_change,
        )
        status_filter = ft.SegmentedButton(
            selected=["active"],
            allow_empty_selection=False,
            allow_multiple_selection=False,
            show_selected_icon=False,
            style=self.compact_segment_style(is_mobile),
            on_change=on_status_change,
            segments=[
                ft.Segment(
                    value="active",
                    label=ft.Text(
                        localization.active_plural,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
                ft.Segment(
                    value="debt",
                    label=ft.Text(
                        localization.with_debt,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
                ft.Segment(
                    value="archived",
                    label=ft.Text(
                        localization.archive,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
            ],
        )

        render_tenants()

        return ft.View(
            route="/tenants",
            padding=0 if is_mobile else 10,
            navigation_bar=self.get_nav_bar(2),
            data="custom_scroll",
            controls=[
                ft.Container(
                    expand=True,
                    padding=ft.Padding.symmetric(
                        horizontal=4 if is_mobile else 12,
                        vertical=6 if is_mobile else 8,
                    ),
                    content=ft.Column(
                        spacing=6 if is_mobile else 10,
                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                        expand=True,
                        controls=[
                            search_field,
                            status_filter,
                            tenants_content,
                        ],
                    ),
                )
            ],
            floating_action_button=fab,
            floating_action_button_location=ft.FloatingActionButtonLocation.END_FLOAT,
        )

    def build_add_tenant_view(self) -> ft.View:
        """Build the tenant adding view."""
        avatar_path = None
        doc_paths = []

        avatar_picker = ft.FilePicker()
        docs_picker = ft.FilePicker()

        # 1. Выносим CircleAvatar в переменную (можно добавить иконку-заглушку по умолчанию)
        avatar_preview = ft.CircleAvatar(
            radius=40,
            content=ft.Icon(ft.Icons.ADD_A_PHOTO),
        )

        async def pick_avatar_click(e: ft.ControlEvent) -> None:
            files = await avatar_picker.pick_files(
                allow_multiple=False, file_type=ft.FilePickerFileType.IMAGE
            )
            if files:
                nonlocal avatar_path
                avatar_path = files[0].path
                avatar_preview.foreground_image_src = avatar_path
                avatar_preview.content = None  # Убираем иконку-заглушку
                avatar_preview.update()

        async def save_tenant(e) -> None:
            name = name_input.value.strip()
            phone_number = phone_input.value.strip()

            if not name or not phone_number:
                logger.warning(
                    "Tenant creation validation failed: empty name or phone_number."
                )
                if not name:
                    name_input.border = self.red_border
                else:
                    name_input.border = self.black_border

                if not phone_number:
                    phone_input.border = self.red_border
                else:
                    phone_input.border = self.black_border

                self.page.update(name_input, phone_input)
                return

            try:
                with session_factory() as db:
                    new_tenant = Tenant(
                        name=name_input.value.strip(),
                        phone_number=phone_input.value,
                        debt_sum=float(debt_sum_input.value)
                        if debt_sum_input.value
                        else 0.0,
                    )
                    db.add(new_tenant)
                    db.commit()
                    db.refresh(new_tenant)

                logger.info(f"New TENANT created. ID: {new_tenant.id}")

                if avatar_path:
                    await self.connector.save_image(
                        image_path=avatar_path,
                        object_id=new_tenant.id,
                        img_type="tenant_avatar",
                    )
                if doc_paths:
                    for path in doc_paths:
                        await self.connector.save_image(
                            image_path=path,
                            object_id=new_tenant.id,
                            img_type="tenant_doc",
                        )

                self.get_complete_snack_bar()
                await self.page.push_route("/tenants")
            except Exception:
                logger.exception(f"Failed to save new tenant '{name}'.")

        open_gallery = self.build_image_gallery(doc_paths)

        async def pick_docs_click(e: ft.ControlEvent) -> None:
            files = await docs_picker.pick_files(
                allow_multiple=True, file_type=ft.FilePickerFileType.IMAGE
            )
            if files:
                for file in files:
                    idx = len(doc_paths)
                    doc_paths.append(file.path)
                    docs_row.controls.append(
                        ft.GestureDetector(
                            content=ft.Image(
                                src=file.path,
                                width=200,
                                height=150,
                                fit=ft.BoxFit.COVER,
                                border_radius=8,
                                tooltip=localization.remove_document,
                            ),
                            on_tap=lambda _, idx=idx: open_gallery(idx),
                        ),
                    )
                    docs_row.update()

        # 3. Передаем avatar_preview в кнопку
        upload_avatar = ft.Column(
            [
                ft.IconButton(avatar_preview, on_click=pick_avatar_click),
                ft.Text(
                    localization.upload_avatar,
                    size=14,
                ),
            ],
            spacing=5,
        )
        name_input = ft.TextField(label=localization.fullname, width=300)
        phone_input = ft.TextField(
            label=localization.phone,
            width=300,
            max_length=12,
            counter=ft.Text("", size=0),
        )
        debt_sum_input = ft.TextField(label=localization.debt_in_total, width=300)

        docs_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=5)
        add_docs_button = ft.Button(
            localization.upload_documents, on_click=pick_docs_click
        )

        input = ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        localization.new_tenant, size=24, weight=ft.FontWeight.BOLD
                    ),
                    upload_avatar,
                    name_input,
                    phone_input,
                    debt_sum_input,
                    self.wrap_horizontal_scroll(docs_row),
                    add_docs_button,
                    ft.Button(
                        localization.save,
                        icon=ft.Icons.SAVE,
                        on_click=save_tenant,
                    ),
                    self.get_back_button(),
                ],
                spacing=15,
            ),
            padding=40,
        )

        return ft.View(
            route="/add_tenant",
            navigation_bar=self.get_nav_bar(2),
            controls=[input],
        )

    def build_tenant_details_view(
        self,
        tenant_id: int,
    ) -> ft.View:
        """Build a tenant details view."""
        with session_factory() as db:
            stmt = (
                select(Tenant)
                .where(Tenant.id == tenant_id)
                .options(
                    selectinload(Tenant.avatar),
                    selectinload(Tenant.docs),
                    selectinload(Tenant.rentals),
                )
            )
            tenant = db.scalars(stmt).unique().first()

        if not tenant:
            logger.warning(
                f"Tenant ID={tenant_id} not found when building details view."
            )
            return ft.View(
                route=f"/tenants/{tenant_id}",
                controls=[
                    ft.AppBar(
                        title=ft.Text(localization.error),
                        leading=ft.IconButton(
                            ft.Icons.ARROW_BACK,
                            on_click=lambda _: self.page.navigate("/tenants"),
                        ),
                    ),
                    ft.Container(
                        content=ft.Text(
                            localization.tenant_not_found,
                            color=ft.Colors.ERROR,
                            size=18,
                            weight=ft.FontWeight.BOLD,
                        ),
                        alignment=ft.Alignment.CENTER,
                        padding=20,
                    ),
                ],
            )

        # --- 1. Карточка водителя и режим редактирования ---
        tenant_info = self.build_tenant_info_card(tenant)
        info_container = ft.Container(content=tenant_info)
        is_editing = False

        # --- 2. Документы и полноэкранная галерея ---
        documents_block = ft.Container(
            content=self.build_documents_block(
                tenant.id, ImageType.tenant_doc, tenant.docs
            ),
            margin=ft.Margin.symmetric(horizontal=5),
        )

        # --- 4. Ссылка на активную аренду ---
        now = datetime.now()
        active_rental = None
        if hasattr(tenant, "rentals") and tenant.rentals:
            active_rental = next(
                (
                    r
                    for r in reversed(tenant.rentals)
                    if r.status == RentalStatus.active
                    and r.start_date <= now
                    and (r.end_date is None or r.end_date >= now)
                ),
                None,
            )

        active_rental_btn = ft.Container()
        if active_rental:
            active_rental_btn = ft.Button(
                f"{localization.current_rental} #{active_rental.id}",
                icon=ft.Icons.KEY,
                on_click=lambda _, r_id=active_rental.id: self.page.navigate(
                    f"/rentals/{r_id}"
                ),
                icon_color=ft.Colors.PRIMARY,
            )

        add_expense_btn = ft.Button(
            localization.add_expense,
            icon=ft.Icons.MONEY_OFF,
            on_click=lambda _, t_id=tenant.id: self.page.navigate(
                f"/add_payment/tenant/{t_id}"
            ),
            icon_color=ft.Colors.RED_500,
        )

        is_tenant_archived = bool(tenant.is_archived)

        # --- 5. Диалог и кнопка удаления / архивации / разархивации водителя ---
        def open_tenant_remove_dialog(e: ft.ControlEvent) -> None:
            """Проверяет историю аренд водителя и открывает удаление, архивацию либо разархивацию."""
            if is_tenant_archived:

                def close_unarchive_dialog(ev: ft.ControlEvent) -> None:
                    unarchive_dialog.open = False
                    self.page.update()

                async def confirm_unarchive(ev: ft.ControlEvent) -> None:
                    unarchive_dialog.open = False
                    try:
                        with session_factory() as db:
                            db_tenant = db.get(Tenant, tenant.id)
                            if db_tenant:
                                db_tenant.is_archived = False
                                db.commit()
                                logger.info(f"Tenant ID={tenant.id} unarchived.")
                            else:
                                logger.warning(
                                    f"Tenant ID={tenant.id} not found during unarchiving."
                                )
                        self.page.update()
                        await self.page.push_route("/tenants")
                    except Exception:
                        logger.exception(f"Failed to unarchive tenant ID={tenant.id}.")

                unarchive_dialog = ft.AlertDialog(
                    title=ft.Text(localization.unarchive_tenant_title),
                    content=ft.Text(
                        localization.unarchive_tenant_message.format(
                            tenant_name=tenant.name
                        )
                    ),
                    actions=[
                        ft.TextButton(
                            localization.back, on_click=close_unarchive_dialog
                        ),
                        ft.TextButton(
                            localization.unarchive,
                            on_click=confirm_unarchive,
                            style=ft.ButtonStyle(color=ft.Colors.GREEN_600),
                        ),
                    ],
                )
                if unarchive_dialog not in self.page.overlay:
                    self.page.overlay.append(unarchive_dialog)
                unarchive_dialog.open = True
                self.page.update()
                return

            with session_factory() as db:
                rentals_count = (
                    db.scalar(
                        select(func.count(Rental.id)).where(
                            Rental.tenant_id == tenant.id
                        )
                    )
                    or 0
                )

                has_active_rentals = False
                if rentals_count > 0:
                    now_dt = datetime.now()
                    active_id = db.scalar(
                        select(Rental.id)
                        .where(
                            and_(
                                Rental.tenant_id == tenant.id,
                                Rental.status == RentalStatus.active,
                                or_(
                                    Rental.end_date >= now_dt,
                                    Rental.end_date.is_(None),
                                ),
                            )
                        )
                        .limit(1)
                    )
                    has_active_rentals = active_id is not None

            if has_active_rentals:
                logger.warning(
                    f"Blocked deletion/archiving of tenant ID={tenant.id}: active rental exists."
                )
                snack = ft.SnackBar(
                    content=ft.Text(localization.tenant_has_active_rental_error),
                    bgcolor=ft.Colors.ERROR,
                    open=True,
                )
                self.page.overlay.append(snack)
                self.page.update()
                return

            is_permanent_delete = rentals_count == 0

            def close_dialog(ev: ft.ControlEvent) -> None:
                dialog.open = False
                self.page.update()

            async def confirm_action(ev: ft.ControlEvent) -> None:
                dialog.open = False
                image_paths: list[str] = []
                try:
                    with session_factory() as db:
                        db_tenant = db.get(Tenant, tenant.id)
                        if db_tenant:
                            if is_permanent_delete:
                                tenant_imgs = db.scalars(
                                    select(Image).where(
                                        and_(
                                            Image.object_id == tenant.id,
                                            Image.type.in_(
                                                [
                                                    ImageType.tenant_avatar,
                                                    ImageType.tenant_doc,
                                                ]
                                            ),
                                        )
                                    )
                                ).all()
                                for img in tenant_imgs:
                                    image_paths.append(img.path)
                                    db.delete(img)
                                db.delete(db_tenant)
                            else:
                                db_tenant.is_archived = True
                            db.commit()
                            logger.info(
                                f"Tenant ID={tenant.id} {'permanently deleted' if is_permanent_delete else 'archived'}."
                            )
                        else:
                            logger.warning(
                                f"Tenant ID={tenant.id} not found during {'deletion' if is_permanent_delete else 'archiving'}."
                            )

                    for path in image_paths:
                        if path:
                            Path(resolve_image_path(path)).unlink(missing_ok=True)

                    self.page.update()
                    await self.page.push_route("/tenants")
                except Exception:
                    logger.exception(f"Failed to remove/archive tenant ID={tenant.id}.")

            if is_permanent_delete:
                dialog_title = localization.delete_tenant_title
                dialog_text = localization.delete_tenant_confirm.format(
                    tenant_name=tenant.name
                )
                confirm_label = localization.delete_forever
                confirm_color = ft.Colors.ERROR
            else:
                dialog_title = localization.move_to_archive_title
                dialog_text = localization.archive_tenant_confirm.format(
                    tenant_name=tenant.name, rentals_count=rentals_count
                )
                confirm_label = localization.to_archive_btn
                confirm_color = ft.Colors.ORANGE_600

            dialog = ft.AlertDialog(
                title=ft.Text(dialog_title),
                content=ft.Text(dialog_text),
                actions=[
                    ft.TextButton(localization.back, on_click=close_dialog),
                    ft.TextButton(
                        confirm_label,
                        on_click=confirm_action,
                        style=ft.ButtonStyle(color=confirm_color),
                    ),
                ],
            )

            if dialog not in self.page.overlay:
                self.page.overlay.append(dialog)
            dialog.open = True
            self.page.update()

        has_rentals = bool(tenant.rentals)
        if is_tenant_archived:
            tenant_action_icon = ft.Icons.UNARCHIVE_OUTLINED
            tenant_action_color = ft.Colors.GREEN_600
            tenant_action_tooltip = localization.unarchive
        elif has_rentals:
            tenant_action_icon = ft.Icons.ARCHIVE_OUTLINED
            tenant_action_color = ft.Colors.ORANGE_600
            tenant_action_tooltip = localization.move_to_archive
        else:
            tenant_action_icon = ft.Icons.DELETE_OUTLINE
            tenant_action_color = ft.Colors.ERROR
            tenant_action_tooltip = localization.delete_tenant_tooltip

        remove_tenant_button = ft.IconButton(
            icon=tenant_action_icon,
            icon_color=tenant_action_color,
            tooltip=tenant_action_tooltip,
            on_click=open_tenant_remove_dialog,
            alignment=ft.Alignment.CENTER_RIGHT,
        )

        # --- 6. Переключение режима редактирования ---
        def switch_to_view_mode(updated_tenant: Tenant | None = None) -> None:
            """Возвращает карточку водителя в режим просмотра."""
            nonlocal is_editing, tenant_info, tenant
            is_editing = False
            if updated_tenant is not None:
                tenant = updated_tenant
                tenant_info = self.build_tenant_info_card(updated_tenant)
            info_container.content = tenant_info
            edit_button.icon = ft.Icons.EDIT
            edit_button.tooltip = localization.edit
            self.page.update()

        def toggle_edit_mode(e: ft.ControlEvent) -> None:
            """Переключает карточку водителя между просмотром и редактированием."""
            nonlocal is_editing
            if not is_editing:
                is_editing = True
                info_container.content = self.build_tenant_edit_card(
                    tenant,
                    on_saved=switch_to_view_mode,
                    on_cancel=lambda: switch_to_view_mode(None),
                )
                edit_button.icon = ft.Icons.CLOSE
                edit_button.tooltip = localization.cancel
                self.page.update()
            else:
                switch_to_view_mode(None)

        edit_button = ft.Button(
            icon=ft.Icons.EDIT, on_click=toggle_edit_mode, tooltip=localization.edit
        )

        return ft.View(
            route=f"/tenants/{tenant_id}",
            controls=[
                ft.AppBar(
                    leading=ft.IconButton(ft.Icons.ARROW_BACK, on_click=self.go_back),
                    title=ft.Text(
                        localization.tenant_details,
                        size=20,
                        weight=ft.FontWeight.BOLD,
                    ),
                    actions=[edit_button],
                ),
                ft.Container(
                    content=ft.Column(
                        [
                            info_container,
                            documents_block,
                            ft.Container(
                                content=ft.Row(
                                    [
                                        ft.Row(
                                            [
                                                *(
                                                    [active_rental_btn]
                                                    if active_rental
                                                    else []
                                                ),
                                                add_expense_btn,
                                            ],
                                            wrap=True,
                                            spacing=8,
                                        ),
                                        remove_tenant_button,
                                    ],
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                    wrap=True,
                                    spacing=8,
                                ),
                                margin=ft.Margin.symmetric(horizontal=5),
                            ),
                        ],
                        spacing=12,
                        scroll=ft.ScrollMode.AUTO,
                    ),
                    padding=ft.Padding.symmetric(vertical=10),
                    expand=True,
                ),
            ],
        )

    def build_tenant_info_card(self, tenant: Tenant) -> ft.Container:
        """Строит визуальную карточку информации о водителе."""
        if tenant.avatar:
            avatar_control = ft.Container(
                ft.CircleAvatar(
                    foreground_image_src=resolve_image_path(tenant.avatar.path),
                    radius=55,
                ),
                alignment=ft.Alignment.CENTER,
                margin=ft.Margin.only(top=10, bottom=15),
            )
        else:
            avatar_control = ft.Container()

        async def copy_phone(e: ft.ControlEvent) -> None:
            clipboard = ft.Clipboard()
            await clipboard.set(tenant.phone_number)
            snack = ft.SnackBar(ft.Text(localization.copied), open=True)
            self.page.overlay.append(snack)
            self.page.update()

        phone_row = ft.Container(
            content=ft.Row(
                [
                    ft.Icon(ft.Icons.PHONE, size=18, color=ft.Colors.PRIMARY),
                    ft.Text(
                        tenant.phone_number,
                        size=16,
                        weight=ft.FontWeight.W_500,
                        color=ft.Colors.ON_SURFACE,
                    ),
                    ft.IconButton(
                        ft.Icons.COPY,
                        icon_color=ft.Colors.ON_SURFACE_VARIANT,
                        on_click=copy_phone,
                    ),
                ],
                spacing=8,
                alignment=ft.MainAxisAlignment.CENTER,
            ),
            tooltip=localization.click_to_copy,
            padding=ft.Padding.symmetric(vertical=4, horizontal=10),
            border_radius=8,
        )

        debt_value = tenant.debt_sum
        has_debt = debt_value > 0
        debt_badge = ft.Container(
            content=ft.Row(
                [
                    ft.Text(
                        f"{localization.debt}:",
                        size=14,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                    ),
                    ft.Text(
                        f"{abs(debt_value):.2f} {localization.currency}",
                        size=15,
                        weight=ft.FontWeight.BOLD,
                        color=ft.Colors.ERROR if has_debt else ft.Colors.GREEN_600,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
            padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            bgcolor=ft.Colors.SECONDARY_CONTAINER,
            border_radius=8,
        )

        active_rental = None
        if hasattr(tenant, "rentals") and tenant.rentals:
            active_rental = next(
                (r for r in tenant.rentals if r.status.value == "active"),
                None,
            )

        def get_next_payment_date(
            start_date: datetime, end_date: datetime, period_days: int
        ) -> datetime | None:
            today = datetime.now()

            if today >= end_date:
                return None

            if today < start_date:
                return start_date

            days_passed = (today - start_date).days
            next_period_number = (days_passed // period_days) + 1
            next_date = start_date + timedelta(days=next_period_number * period_days)

            if next_date >= end_date:
                return None

            return next_date

        next_payment_control = ft.Container()
        if active_rental:
            next_date = get_next_payment_date(
                active_rental.start_date, active_rental.end_date, active_rental.period
            )
            next_date_str = next_date.strftime("%d.%m.%Y") if next_date else "—"
            next_payment_control = ft.Container(
                content=ft.Row(
                    [
                        ft.Text(
                            f"{localization.next_payment}:",
                            size=14,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                        ft.Text(
                            next_date_str,
                            size=15,
                            weight=ft.FontWeight.BOLD,
                            color=ft.Colors.PRIMARY,
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                bgcolor=ft.Colors.SECONDARY_CONTAINER,
                border_radius=8,
            )

        return ft.Container(
            content=ft.Column(
                [
                    avatar_control,
                    ft.Text(
                        tenant.name,
                        size=22,
                        weight=ft.FontWeight.BOLD,
                        color=ft.Colors.ON_SURFACE,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    phone_row,
                    ft.Divider(height=10, color=ft.Colors.TRANSPARENT),
                    debt_badge,
                    next_payment_control,
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=6,
            ),
            padding=16,
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            margin=ft.Margin.symmetric(horizontal=5),
        )

    def build_tenant_edit_card(
        self,
        tenant: Tenant,
        on_saved: Callable[[Tenant], None],
        on_cancel: Callable[[], None],
    ) -> ft.Control:
        """Формирует карточку редактирования основных данных водителя."""
        avatar_path: str | None = None
        avatar_picker = ft.FilePicker()

        avatar_preview = ft.CircleAvatar(
            radius=45,
            foreground_image_src=resolve_image_path(tenant.avatar.path)
            if tenant.avatar
            else None,
            content=None if tenant.avatar else ft.Icon(ft.Icons.ADD_A_PHOTO),
        )

        async def pick_avatar_click(e: ft.ControlEvent) -> None:
            files = await avatar_picker.pick_files(
                allow_multiple=False, file_type=ft.FilePickerFileType.IMAGE
            )
            if files:
                nonlocal avatar_path
                avatar_path = files[0].path
                avatar_preview.foreground_image_src = avatar_path
                avatar_preview.content = None
                avatar_preview.update()

        upload_avatar = ft.Column(
            [
                ft.IconButton(avatar_preview, on_click=pick_avatar_click),
                ft.Text(
                    localization.upload_avatar,
                    size=14,
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=5,
        )

        name_field = ft.TextField(
            label=localization.fullname,
            value=tenant.name,
        )
        phone_field = ft.TextField(
            label=localization.phone,
            value=tenant.phone_number,
            max_length=12,
            counter=ft.Text("", size=0),
        )
        debt_field = ft.TextField(
            label=localization.debt_in_total,
            value=str(tenant.debt_sum),
        )
        error_text = ft.Text(color=ft.Colors.RED_500, visible=False)

        async def handle_save(e: ft.ControlEvent) -> None:
            """Валидирует поля, сохраняет изменения в БД и вызывает on_saved."""
            name = (name_field.value or "").strip()
            phone = (phone_field.value or "").strip()
            debt_str = (debt_field.value or "").strip()

            name_field.border = self.black_border if name else self.red_border
            phone_field.border = self.black_border if phone else self.red_border
            if not name or not phone:
                logger.warning(
                    f"Tenant ID={tenant.id} edit validation failed: empty name or phone."
                )
                self.page.update()
                return

            try:
                debt_value = Decimal(debt_str) if debt_str else Decimal(0)
                debt_field.border = self.black_border
                error_text.visible = False
            except InvalidOperation:
                logger.warning(
                    f"Tenant ID={tenant.id} edit rejected: invalid debt '{debt_str}'."
                )
                debt_field.border = self.red_border
                error_text.value = localization.amount_only_can_be_digit
                error_text.visible = True
                self.page.update()
                return

            old_avatar_paths: list[str] = []
            try:
                with session_factory() as db:
                    tenant_to_update = db.get(Tenant, tenant.id)
                    if tenant_to_update is None:
                        logger.warning(
                            f"Tenant ID={tenant.id} not found during profile edit."
                        )
                        snack = ft.SnackBar(
                            ft.Text(localization.tenant_not_found),
                            bgcolor=ft.Colors.RED_500,
                            open=True,
                        )
                        self.page.overlay.append(snack)
                        self.page.update()
                        return

                    tenant_to_update.name = name
                    tenant_to_update.phone_number = phone
                    tenant_to_update.debt_sum = debt_value

                    if avatar_path:
                        old_avatars = db.scalars(
                            select(Image).where(
                                and_(
                                    Image.object_id == tenant.id,
                                    Image.type == ImageType.tenant_avatar,
                                )
                            )
                        ).all()
                        for old_img in old_avatars:
                            old_avatar_paths.append(old_img.path)
                            db.delete(old_img)

                    db.commit()

                if avatar_path:
                    for old_path in old_avatar_paths:
                        Path(resolve_image_path(old_path)).unlink(missing_ok=True)
                    await self.connector.save_image(
                        image_path=avatar_path,
                        object_id=tenant.id,
                        img_type="tenant_avatar",
                    )

                with session_factory() as db:
                    stmt = (
                        select(Tenant)
                        .where(Tenant.id == tenant.id)
                        .options(
                            selectinload(Tenant.avatar),
                            selectinload(Tenant.docs),
                            selectinload(Tenant.rentals),
                        )
                    )
                    updated_tenant = db.scalars(stmt).unique().first()

                logger.info(
                    f"Updated tenant ID={tenant.id} (avatar_changed={bool(avatar_path)})."
                )
                if updated_tenant is not None:
                    on_saved(updated_tenant)
            except Exception:
                logger.exception(f"Failed to update tenant ID={tenant.id}.")

        save_button = ft.Button(
            localization.save,
            icon=ft.Icons.SAVE,
            on_click=handle_save,
        )
        cancel_button = ft.TextButton(
            localization.cancel,
            on_click=lambda _: on_cancel(),
        )

        return ft.Card(
            content=ft.Container(
                padding=15,
                content=ft.Column(
                    [
                        ft.Container(
                            content=upload_avatar,
                            alignment=ft.Alignment.CENTER,
                        ),
                        name_field,
                        phone_field,
                        debt_field,
                        error_text,
                        ft.Row(
                            [cancel_button, save_button],
                            alignment=ft.MainAxisAlignment.END,
                            spacing=10,
                        ),
                    ],
                    spacing=12,
                ),
            )
        )
