import logging
from datetime import datetime, timedelta

import flet as ft
from core.models import Tenant, session_factory
from services.localization import localization
from sqlalchemy import select
from sqlalchemy.orm import joinedload
from ui.builders.base import Builder

logger = logging.getLogger(__name__)


class TenantBuilder(Builder):
    """Build UI views and controls for tenant directory browsing and creation."""

    def build_tenants_view(self) -> ft.View:
        """Build the tenants list view."""
        with session_factory() as db:
            stmt = select(Tenant).options(joinedload(Tenant.avatar))
            tenants_list = db.scalars(stmt).all()

        fab = self.build_fab("/add_tenant", localization.add_tenant)
        title = ft.AppBar(
            leading=ft.Icon(
                icon=ft.Icons.PERSON,
                size=40,
                color=ft.Colors.ON_SURFACE_VARIANT,
            ),
            title=ft.Text(
                localization.tenants,
                size=30,
                weight=ft.FontWeight.BOLD,
            ),
        )

        if not tenants_list:
            return self.build_not_data_view(
                title=title,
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

        tenants_content = ft.Column(
            controls=[],
            expand=True,
        )

        for tenant in tenants_list:
            tenant_card = self.create_tenant_card(tenant)
            tenants_content.controls.append(tenant_card)

        return ft.View(
            route="/tenants",
            navigation_bar=self.get_nav_bar(2),
            controls=[title, ft.Container(content=tenants_content)],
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

            red_border = ft.OutlineInputBorder(side=ft.BorderSide(color=ft.Colors.RED))
            black_border = ft.OutlineInputBorder(
                side=ft.BorderSide(color=ft.Colors.BLACK)
            )
            if not name or not phone_number:
                error_text.value = "ИМЯ И НОМЕР ТЕЛЕФОНА ОБЯЗАТЕЛЬНЫ."
                error_text.visible = True
                if not name:
                    name_input.border = red_border
                else:
                    name_input.border = black_border

                if not phone_number:
                    phone_input.border = red_border
                else:
                    phone_input.border = black_border

                self.page.update(error_text, name_input, phone_input)
                return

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
                        image_path=path, object_id=new_tenant.id, img_type="tenant_doc"
                    )

            self.get_complete_snack_bar()
            await self.page.push_route("/tenants")

        current_index = [0]

        gallery_img = ft.Image(
            src=doc_paths or None,
            fit=ft.BoxFit.CONTAIN,
            expand=True,
        )
        gallery_counter = ft.Text(
            size=16, color=ft.Colors.PRIMARY, weight=ft.FontWeight.BOLD
        )

        def update_gallery() -> None:
            if doc_paths:
                gallery_img.src = doc_paths[current_index[0]]
                gallery_counter.value = f"{current_index[0] + 1} / {len(doc_paths)}"
                gallery_img.update()
                gallery_counter.update()

        def close_gallery(e: ft.ControlEvent) -> None:
            gallery_overlay.visible = False
            self.page.update()

        def next_img(e: ft.ControlEvent) -> None:
            if current_index[0] < len(doc_paths) - 1:
                current_index[0] += 1
                update_gallery()

        def prev_img(e: ft.ControlEvent) -> None:
            if current_index[0] > 0:
                current_index[0] -= 1
                update_gallery()

        def delete_img(e: ft.ControlEvent) -> None:
            close_gallery(e)
            # TODO: delete image

        gallery_overlay = ft.Container(
            content=ft.Stack(
                [
                    ft.Container(
                        content=gallery_img,
                        alignment=ft.Alignment.CENTER,
                        on_click=close_gallery,
                        expand=True,
                    ),
                    ft.Container(
                        content=ft.IconButton(
                            ft.Icons.DELETE,
                            icon_color=ft.Colors.WHITE,
                            on_click=delete_img,
                        ),
                        bgcolor=ft.Colors.with_opacity(0.8, ft.Colors.RED),
                        border_radius=8,
                        top=20,
                        right=20,
                    ),
                    ft.Container(
                        content=ft.IconButton(
                            ft.Icons.CLOSE,
                            icon_color=ft.Colors.BLACK_45,
                            on_click=close_gallery,
                        ),
                        bgcolor=ft.Colors.SECONDARY_FIXED,
                        border_radius=8,
                        top=20,
                        left=20,
                    ),
                    ft.Row(
                        [
                            ft.IconButton(
                                ft.Icons.ARROW_BACK,
                                icon_color=ft.Colors.BLACK_45,
                                bgcolor=ft.Colors.SECONDARY_FIXED,
                                on_click=prev_img,
                            ),
                            gallery_counter,  # Убедитесь, что у текста здесь тоже color=ft.Colors.ON_SURFACE
                            ft.IconButton(
                                ft.Icons.ARROW_FORWARD,
                                icon_color=ft.Colors.BLACK_45,
                                bgcolor=ft.Colors.SECONDARY_FIXED,
                                on_click=next_img,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        bottom=40,
                        left=20,
                        right=20,
                    ),
                ],
                expand=True,
            ),
            bgcolor=ft.Colors.with_opacity(
                0.92, ft.Colors.SURFACE
            ),  # Темный фон галереи
            visible=False,
            expand=True,
            left=0,
            top=0,
            right=0,
            bottom=0,
        )

        # Attach overlay only once to prevent duplicate controls accumulation in the root page tree
        if gallery_overlay not in self.page.overlay:
            self.page.overlay.append(gallery_overlay)

        def open_gallery(e: ft.ControlEvent, index: int) -> None:
            """Display the modal gallery."""
            if not doc_paths:
                return
            current_index[0] = index
            update_gallery()
            gallery_overlay.visible = True
            self.page.update()

        async def pick_docs_click(e: ft.ControlEvent) -> None:
            files = await docs_picker.pick_files(
                allow_multiple=True, file_type=ft.FilePickerFileType.IMAGE
            )
            if files:
                for i, file in enumerate(files):
                    doc_paths.append(file.path)
                    docs_row.controls.append(
                        ft.GestureDetector(
                            content=ft.Image(
                                src=file.path,
                                width=200,
                                height=150,
                                fit=ft.BoxFit.COVER,
                                border_radius=8,
                                tooltip="Убрать документ",
                            ),
                            on_tap=lambda e, idx=i: open_gallery(e, idx),
                        ),
                    )
                    docs_row.update()

        # 3. Передаем avatar_preview в кнопку
        upload_avatar = ft.Column(
            [
                ft.IconButton(avatar_preview, on_click=pick_avatar_click),
                ft.Text(
                    "Загрузить аватар",
                    size=14,
                ),
            ],
            spacing=5,
        )
        name_input = ft.TextField(label=localization.fullname, width=300)
        phone_input = ft.TextField(label=localization.phone, width=300)
        error_text = ft.Text(size=14, color=ft.Colors.RED, visible=False)
        debt_sum_input = ft.TextField(label=localization.debt_in_total, width=300)

        docs_row = ft.Row(scroll=ft.ScrollMode.HIDDEN, spacing=5)
        add_docs_button = ft.Button("Загрузить документы", on_click=pick_docs_click)

        input = ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        localization.new_tenant, size=24, weight=ft.FontWeight.BOLD
                    ),
                    upload_avatar,
                    name_input,
                    phone_input,
                    error_text,
                    debt_sum_input,
                    docs_row,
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
                    joinedload(Tenant.avatar),
                    joinedload(Tenant.docs),
                    joinedload(Tenant.rentals),
                )
            )
            tenant = db.scalars(stmt).unique().first()

        if not tenant:
            return ft.View(
                route=f"/tenants/{tenant_id}",
                controls=[
                    ft.AppBar(
                        title=ft.Text(localization.error),
                        leading=ft.IconButton(
                            ft.Icons.ARROW_BACK,
                            on_click=lambda _: self.page.run_task(
                                self.page.push_route, "/tenants"
                            ),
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

        # --- 1. Аватар (если нет — блок пустой) ---

        if tenant.avatar:
            avatar_control = ft.Container(
                ft.CircleAvatar(foreground_image_src=tenant.avatar.path, radius=55),
                alignment=ft.Alignment.CENTER,
                margin=ft.Margin.only(top=10, bottom=15),
            )
        else:
            avatar_control = ft.Container()

        # --- 2. Документы и полноэкранная галерея ---
        doc_images = []

        current_index = [0]
        gallery_img = ft.Image(
            src=doc_images[0].path if doc_images else "",
            fit=ft.BoxFit.CONTAIN,
            expand=True,
        )
        gallery_counter = ft.Text(
            size=16, color=ft.Colors.ON_SURFACE, weight=ft.FontWeight.BOLD
        )

        def update_gallery() -> None:
            if doc_images:
                gallery_img.src = doc_images[current_index[0]].path
                gallery_counter.value = f"{current_index[0] + 1} / {len(doc_images)}"
                gallery_img.update()
                gallery_counter.update()

        def close_gallery(e) -> None:
            gallery_overlay.visible = False
            self.page.update()

        def next_img(e) -> None:
            if current_index[0] < len(doc_images) - 1:
                current_index[0] += 1
                update_gallery()

        def prev_img(e) -> None:
            if current_index[0] > 0:
                current_index[0] -= 1
                update_gallery()

        def delete_img(e) -> None:
            # TODO: логика удаления документа из БД и ФС
            close_gallery(e)

        gallery_overlay = ft.Container(
            content=ft.Stack(
                [
                    ft.Container(
                        content=gallery_img,
                        alignment=ft.Alignment.CENTER,
                        on_click=close_gallery,
                        expand=True,
                    ),
                    ft.Container(
                        content=ft.IconButton(
                            ft.Icons.DELETE,
                            icon_color=ft.Colors.WHITE,
                            on_click=delete_img,
                        ),
                        bgcolor=ft.Colors.with_opacity(0.6, ft.Colors.RED),
                        border_radius=8,
                        top=20,
                        right=20,
                    ),
                    ft.Container(
                        content=ft.IconButton(
                            ft.Icons.CLOSE,
                            icon_color=ft.Colors.BLACK_45,
                            on_click=close_gallery,
                        ),
                        top=20,
                        left=20,
                    ),
                    ft.Row(
                        [
                            ft.IconButton(
                                ft.Icons.ARROW_BACK_IOS,
                                icon_color=ft.Colors.BLACK_45,
                                on_click=prev_img,
                            ),
                            gallery_counter,
                            ft.IconButton(
                                ft.Icons.ARROW_FORWARD_IOS,
                                icon_color=ft.Colors.BLACK_45,
                                on_click=next_img,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        bottom=40,
                        left=20,
                        right=20,
                    ),
                ],
                expand=True,
            ),
            bgcolor=ft.Colors.with_opacity(0.95, ft.Colors.ON_SURFACE),
            visible=False,
            expand=True,
            left=0,
            top=0,
            right=0,
            bottom=0,
        )

        if gallery_overlay not in self.page.overlay:
            self.page.overlay.append(gallery_overlay)

        def open_gallery(idx: int) -> None:
            if not doc_images:
                return
            current_index[0] = idx
            update_gallery()
            gallery_overlay.visible = True
            self.page.update()

        # --- 3. Информация о водителе ---
        async def copy_phone(e) -> None:
            clipboard = ft.Clipboard()
            await clipboard.set(tenant.phone_number)
            snack = ft.SnackBar(ft.Text(localization.copied), open=True)
            self.page.overlay.append(snack)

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

        debt_value = getattr(tenant, "debt_sum", 0) or 0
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
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
            border_radius=8,
        )

        # Поиск активной аренды
        active_rental = None
        if hasattr(tenant, "rentals") and tenant.rentals:
            active_rental = next(
                (
                    r
                    for r in tenant.rentals
                    if getattr(getattr(r, "status", None), "value", str(r.status))
                    == "active"
                ),
                None,
            )

        # Расчет / вывод следующей выплаты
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

            next_date_str = next_date.strftime("%d.%m.%Y") if next_date else None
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
                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
                border_radius=8,
            )

        tenant_info_card = ft.Container(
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

        # --- 4. Список фото документов ---
        docs_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=10)
        if doc_images:
            for i, doc in enumerate(doc_images):
                docs_row.controls.append(
                    ft.GestureDetector(
                        content=ft.Container(
                            content=ft.Image(
                                src=doc.path,
                                width=110,
                                height=110,
                                fit=ft.BoxFit.COVER,
                                border_radius=8,
                            ),
                            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                            border_radius=8,
                        ),
                        on_tap=lambda _, idx=i: open_gallery(idx),
                    )
                )
        else:
            docs_row.controls.append(
                ft.Text(
                    localization.no_documents,
                    size=14,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                )
            )

        documents_block = ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        localization.documents,
                        size=18,
                        weight=ft.FontWeight.BOLD,
                        color=ft.Colors.ON_SURFACE,
                    ),
                    docs_row,
                ],
                spacing=10,
            ),
            padding=14,
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            margin=ft.Margin.symmetric(horizontal=5),
        )

        # --- 5. Ссылка на активную аренду ---
        active_rental_btn = ft.Container()
        if active_rental:
            active_rental_btn = ft.Container(
                content=ft.Button(
                    f"{localization.current_rental} #{active_rental.id}",
                    icon=ft.Icons.KEY,
                    on_click=lambda _: self.page.run_task(
                        self.page.push_route, f"/rentals/{active_rental.id}"
                    ),
                    icon_color=ft.Colors.PRIMARY,
                ),
                margin=ft.Margin.symmetric(horizontal=5),
                alignment=ft.Alignment.CENTER,
            )

        # --- Диалог и кнопка удаления водителя ---
        def close_tenant_dialog(e):
            confirm_tenant_dialog.open = False
            self.page.update()

        async def delete_tenant_confirm(e):
            # TODO: fix it so that EVERYTHING related is deleted
            confirm_tenant_dialog.open = False
            with session_factory() as db:
                db.delete(tenant)
                db.commit()
            self.page.update()
            await self.page.push_route("/tenants")

        confirm_tenant_dialog = ft.AlertDialog(
            title=ft.Text("Удалить профиль?"),
            content=ft.Text(f"Вы точно хотите удалить водителя {tenant.name}?"),
            actions=[
                ft.TextButton(localization.back, on_click=close_tenant_dialog),
                ft.TextButton(
                    "Удалить",
                    on_click=delete_tenant_confirm,
                    style=ft.ButtonStyle(color=ft.Colors.ERROR),
                ),
            ],
        )

        def open_tenant_delete_dialog(e):
            if confirm_tenant_dialog not in self.page.overlay:
                self.page.overlay.append(confirm_tenant_dialog)
            confirm_tenant_dialog.open = True
            self.page.update()

        delete_tenant_button = ft.IconButton(
            icon=ft.Icons.DELETE_OUTLINE,
            icon_color=ft.Colors.ERROR,
            tooltip="Удалить водителя",
            on_click=open_tenant_delete_dialog,
        )

        # TODO: больше функций редактирования как: добавить фото документа, удалить, изменить данные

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
                    actions=[delete_tenant_button],
                ),
                ft.Container(
                    content=ft.Column(
                        [
                            tenant_info_card,
                            documents_block,
                            active_rental_btn,
                        ],
                        spacing=12,
                        scroll=ft.ScrollMode.AUTO,
                    ),
                    padding=ft.Padding.symmetric(vertical=10),
                    expand=True,
                ),
            ],
        )
