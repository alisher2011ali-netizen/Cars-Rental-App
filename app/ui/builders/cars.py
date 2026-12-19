import logging
from collections.abc import Callable
from datetime import datetime

import flet as ft
from core.models import Car, CarStatus, Rental, session_factory
from services.localization import localization
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import selectinload
from ui.builders.base import Builder

logger = logging.getLogger(__name__)


class CarBuilder(Builder):
    """Build UI views for CARS."""

    def build_cars_view(self) -> ft.View:
        """Build the cars list view."""
        with session_factory() as db:
            stmt = select(Car).options(selectinload(Car.images))
            cars_list = db.scalars(stmt).unique().all()

        fab = self.build_fab("/add_car", localization.add_car)
        title = ft.AppBar(
            leading=ft.Icon(
                icon=ft.Icons.DIRECTIONS_CAR,
                size=40,
                color=ft.Colors.ON_SURFACE_VARIANT,
            ),
            title=ft.Text(
                f"{localization.cars}",
                size=30,
                weight=ft.FontWeight.BOLD,
            ),
        )

        if not cars_list:
            return self.build_not_data_view(
                title=title,
                icon=ft.Icon(
                    ft.Icons.DIRECTIONS_CAR,
                    size=60,
                    color=ft.Colors.GREY_400,
                    align=ft.Alignment.CENTER,
                ),
                text=localization.no_added_cars,
                button_text=localization.add_car,
                button_route="/add_car",
                route="/cars",
                nav_bar_idx=1,
                fab=fab,
            )

        cars_column = ft.Column(
            spacing=10,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            alignment=ft.Alignment.CENTER,
        )

        for car in cars_list:
            car_images = [img.path for img in car.images]
            card = self.create_car_card(car, car_images)
            cars_column.controls.append(card)

        content = ft.Column(
            [cars_column],
            spacing=20,
            horizontal_alignment=ft.Alignment.CENTER,
        )

        cars_content = ft.Container(
            content=content,
            padding=ft.Padding.symmetric(horizontal=0, vertical=10),
            expand=True,
        )

        return ft.View(
            route="/cars",
            navigation_bar=self.get_nav_bar(1),
            controls=[title, cars_content],
            floating_action_button=fab,
            floating_action_button_location=ft.FloatingActionButtonLocation.END_FLOAT,
        )

    def build_add_car_view(self) -> ft.View:
        """Build the vehicle adding view."""
        selected_images_paths = []

        file_picker = ft.FilePicker()

        async def pick_image_click(e: ft.ControlEvent) -> None:
            files = await file_picker.pick_files(
                allow_multiple=True, file_type=ft.FilePickerFileType.IMAGE
            )
            for file in files:
                if file.path not in selected_images_paths:
                    selected_images_paths.append(file.path)

        async def save_car(e: ft.ControlEvent | None = None) -> None:
            """Persist the entered vehicle attributes and copy associated photos to storage."""
            name = name_input.value.strip()
            year_str = year_input.value.strip()

            if not name or not year_str:
                if not name:
                    name_input.border = self.red_border
                else:
                    name_input.border = self.black_border

                if not year_str:
                    year_input.border = self.red_border
                else:
                    year_input.border = self.black_border
                return

            try:
                year = int(year_str)
            except ValueError:
                snack = ft.SnackBar(
                    ft.Text("⚠ Укажите год цифрами."),
                    bgcolor=ft.Colors.RED_500,
                    open=True,
                )
                self.page.overlay.append(snack)
                return

            plate_num = plate_num_input.value.strip()
            region_code = region_code_input.value.strip()

            with session_factory() as db:
                new_car = Car(
                    name=name,
                    year=year,
                    plate_number=plate_num or None,
                    region_code=region_code or None,
                )
                db.add(new_car)
                db.commit()
                db.refresh(new_car)

            logger.info(f"New CAR added. ID: {new_car.id}")

            for image_path in selected_images_paths:
                await self.connector.save_image(
                    image_path=image_path,
                    object_id=new_car.id,
                    img_type="car_photo",
                )

            self.get_complete_snack_bar()
            await self.page.push_route("/cars")

        async def on_plate_num_input_change(e: ft.ControlEvent):
            if len(e.control.value) == 6:
                await region_code_input.focus()

        name_input = ft.TextField(label=localization.name, width=300)
        year_input = ft.TextField(label=localization.year_of_production, width=300)
        plate_num_input = ft.TextField(
            label=localization.plate_number,
            width=150,
            on_change=on_plate_num_input_change,
        )
        region_code_input = ft.TextField(
            label=localization.region,
            width=100,
        )
        num_input_row = ft.Row([plate_num_input, region_code_input])
        input = ft.Container(
            content=ft.Column(
                [
                    ft.Text(localization.new_car, size=24, weight=ft.FontWeight.BOLD),
                    name_input,
                    year_input,
                    num_input_row,
                    ft.TextButton(
                        localization.upload_images,
                        icon=ft.Icons.UPLOAD_FILE,
                        on_click=pick_image_click,
                    ),
                    ft.Button(
                        localization.save,
                        icon=ft.Icons.SAVE,
                        on_click=save_car,
                    ),
                    self.get_back_button(),
                ],
                spacing=15,
            ),
            padding=40,
            alignment=ft.Alignment.CENTER,
        )

        return ft.View(
            route="/add_car",
            navigation_bar=self.get_nav_bar(1),
            controls=[input],
        )

    def build_car_details_view(self, car_id: int) -> ft.View:
        """Construct the detailed vehicle view."""
        with session_factory() as db:
            stmt = (
                select(Car)
                .where(Car.id == car_id)
                .options(selectinload(Car.images), selectinload(Car.rentals))
            )
            car = db.scalars(stmt).first()

        if not car:
            return ft.View(
                route=f"/cars/{car_id}",
                controls=[
                    ft.AppBar(title=ft.Text(localization.error)),
                    ft.Text(localization.car_not_found, color=ft.Colors.ERROR),
                    ft.Button(
                        localization.back,
                        icon=ft.Icons.ARROW_BACK,
                        on_click=lambda _: self.page.navigate("/rentals"),
                        align=ft.Alignment.CENTER,
                    ),
                ],
            )

        car_images = car.images
        # Use a single-item list to enable state mutation across nested closure scopes
        current_index = [0]

        gallery_img = ft.Image(
            src=car_images[0].path if car_images else "",
            fit=ft.BoxFit.CONTAIN,
            expand=True,
        )
        gallery_counter = ft.Text(
            size=16, color=ft.Colors.WHITE, weight=ft.FontWeight.BOLD
        )

        def update_gallery() -> None:
            if car_images:
                gallery_img.src = car_images[current_index[0]].path
                gallery_counter.value = f"{current_index[0] + 1} / {len(car_images)}"
                gallery_img.update()
                gallery_counter.update()

        def close_gallery(e: ft.ControlEvent) -> None:
            gallery_overlay.visible = False
            self.page.update()

        def next_img(e: ft.ControlEvent) -> None:
            if current_index[0] < len(car_images) - 1:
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
                        bgcolor=ft.Colors.with_opacity(0.6, ft.Colors.RED),
                        border_radius=8,
                        top=20,
                        right=20,
                    ),
                    ft.Container(
                        content=ft.IconButton(
                            ft.Icons.CLOSE,
                            icon_color=ft.Colors.WHITE,
                            on_click=close_gallery,
                        ),
                        top=20,
                        left=20,
                    ),
                    ft.Row(
                        [
                            ft.IconButton(
                                ft.Icons.ARROW_BACK_IOS,
                                icon_color=ft.Colors.WHITE,
                                on_click=prev_img,
                            ),
                            gallery_counter,
                            ft.IconButton(
                                ft.Icons.ARROW_FORWARD_IOS,
                                icon_color=ft.Colors.WHITE,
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
            bgcolor=ft.Colors.with_opacity(0.95, ft.Colors.SURFACE),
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
            if not car_images:
                return
            current_index[0] = index
            update_gallery()
            gallery_overlay.visible = True
            self.page.update()

        images_row = ft.Row(scroll=ft.ScrollMode.HIDDEN, spacing=10)
        if car_images:
            for i, img in enumerate(car_images):
                images_row.controls.append(
                    ft.GestureDetector(
                        content=ft.Image(
                            src=img.path,
                            width=266,
                            height=200,
                            fit=ft.BoxFit.COVER,
                            border_radius=8,
                        ),
                        # Bind the current iteration index as a default argument to prevent late-binding loop capture
                        on_tap=lambda e, idx=i: open_gallery(e, idx),
                    )
                )
        else:
            images_row.controls.append(
                ft.Text(localization.no_photo, color=ft.Colors.ON_SURFACE_VARIANT)
            )

        file_picker = ft.FilePicker()

        async def on_add_photo_click(e: ft.ControlEvent) -> None:
            files = await file_picker.pick_files(
                allow_multiple=True, file_type=ft.FilePickerFileType.IMAGE
            )
            if not files:
                return

            for file in files:
                await self.connector.save_image(
                    image_path=file.path, object_id=car.id, img_type="car_photo"
                )

            new_view = self.build_car_details_view(car.id)
            if self.page.views:
                self.page.views[-1] = new_view
            else:
                self.page.views.append(new_view)
            self.page.update()

        add_photo_btn = ft.Button(
            localization.add_photo, icon=ft.Icons.ADD, on_click=on_add_photo_click
        )

        active_rental_btn = ft.Container()
        if car.rentals:
            # Select the most recent lease chronologically assuming list preserves append order
            active_rental = car.rentals[-1]
            active_rental_btn = ft.Button(
                f"{localization.current_rental} #{active_rental.id}",
                icon=ft.Icons.KEY,
                on_click=lambda _, r_id=active_rental.id: self.page.navigate(
                    f"/rentals/{r_id}"
                ),
                icon_color=ft.Colors.PRIMARY,
            )

        # --- Диалог и кнопка удаления автомобиля ---
        def open_car_remove_dialog(e: ft.ControlEvent) -> None:
            """Проверяет историю машины и открывает либо полное удаление, либо архивацию."""
            with session_factory() as db:
                # 1. Проверяем, есть ли вообще какие-либо аренды у этой машины
                rentals_count = (
                    db.scalar(
                        select(func.count(Rental.id)).where(Rental.car_id == car.id)
                    )
                    or 0
                )

                # 2. Если аренды есть, проверяем, не идет ли одна из них прямо сейчас или в будущем
                has_active_rentals = False
                if rentals_count > 0:
                    now = datetime.now()
                    active_id = db.scalar(
                        select(Rental.id)
                        .where(
                            and_(
                                Rental.car_id == car.id,
                                or_(Rental.end_date >= now, Rental.end_date.is_(None)),
                            )
                        )
                        .limit(1)
                    )
                    has_active_rentals = active_id is not None

            # Сценарий А: Машина сейчас в аренде — запрещаем любые действия
            if has_active_rentals:
                snack = ft.SnackBar(
                    content=ft.Text(
                        "⚠ Нельзя удалить или архивировать авто с активной арендой."
                    ),
                    bgcolor=ft.Colors.ERROR,
                    open=True,
                )
                self.page.overlay.append(snack)
                return

            is_permanent_delete = rentals_count == 0

            def close_dialog(ev: ft.ControlEvent) -> None:
                """Закрывает диалог подтверждения."""
                dialog.open = False
                self.page.update()

            async def confirm_action(ev: ft.ControlEvent) -> None:
                """Выполняет полное удаление или перенос в архив."""
                dialog.open = False
                with session_factory() as db:
                    db_car = db.get(Car, car.id)
                    if db_car:
                        if is_permanent_delete:
                            # Удаляем полностью (фотографии удалятся каскадно, если настроен cascade)
                            db.delete(db_car)
                        else:
                            # Переводим в архив, сохраняя финансовую историю
                            db_car.status = CarStatus.ARCHIVED
                        db.commit()

                self.page.update()
                await self.page.push_route("/cars")

            # Настраиваем тексты и цвета диалога под выбранный сценарий
            if is_permanent_delete:
                dialog_title = "Удалить автомобиль?"
                dialog_text = f"У {car.name} нет истории аренд. Запись и фотографии будут удалены безвозвратно."
                confirm_label = "Удалить навсегда"
                confirm_color = ft.Colors.ERROR
            else:
                dialog_title = "Перенести в архив?"
                dialog_text = (
                    f"У {car.name} есть история аренд ({rentals_count} шт.), поэтому полное удаление недоступно. "
                    "Автомобиль скроется из списков и календаря, но сохранится в финансовой статистике."
                )
                confirm_label = "В архив"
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

        remove_car_button = ft.IconButton(
            icon=ft.Icons.ARCHIVE_OUTLINED,
            icon_color=ft.Colors.ORANGE_600,
            tooltip="Перенести в архив",
            on_click=open_car_remove_dialog,
            alignment=ft.Alignment.CENTER_RIGHT,
        )

        car_info = self.build_car_specs_card(car)
        specs_container = ft.Container(content=car_info)
        is_editing = False

        def switch_to_view_mode(updated_car: Car | None = None) -> None:
            """
            Возвращает блок характеристик автомобиля в режим просмотра.

            Если передан обновлённый объект автомобиля, пересобирает карточку характеристик.
            """
            nonlocal is_editing, car_info
            is_editing = False
            if updated_car is not None:
                # Пересобираем car_info с актуальными данными после сохранения
                car_info = self.build_car_specs_card(updated_car)
            specs_container.content = car_info
            edit_button.icon = ft.Icons.EDIT
            edit_button.tooltip = localization.edit
            self.page.update()

        def toggle_edit_mode(e: ft.ControlEvent) -> None:
            """Переключает блок характеристик между режимом просмотра и редактирования."""
            nonlocal is_editing
            if not is_editing:
                is_editing = True
                # Передаём коллбэк, чтобы кнопка «Сохранить» внутри build_car_specs_edit
                # могла вернуть экран в режим просмотра и обновить карточку
                specs_container.content = self.build_car_specs_edit(
                    car,
                    on_saved=switch_to_view_mode,
                    on_cancel=lambda: switch_to_view_mode(None),
                )
                edit_button.icon = ft.Icons.CLOSE
                edit_button.tooltip = localization.cancel
                self.page.update()
            else:
                switch_to_view_mode(None)

        edit_button = ft.Button(
            ft.Text(localization.edit), icon=ft.Icons.EDIT, on_click=toggle_edit_mode
        )

        return ft.View(
            route=f"/cars/{car_id}",
            controls=[
                ft.AppBar(
                    title=ft.Text(f"{localization.car_details} #{car_id}"),
                    leading=ft.IconButton(ft.Icons.ARROW_BACK, on_click=self.go_back),
                    actions=[edit_button],
                ),
                ft.Container(
                    content=ft.Column(
                        [
                            images_row,
                            add_photo_btn,
                            ft.Divider(height=30),
                            specs_container,
                            ft.Row(
                                [active_rental_btn, remove_car_button],
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            ),
                        ],
                        scroll=ft.ScrollMode.AUTO,
                    ),
                    padding=20,
                    expand=True,
                ),
            ],
        )

    @staticmethod
    def build_car_specs_card(car: Car) -> ft.Container:
        """Строит визуальную карточку основных характеристик автомобиля.

        Args:
            car: Объект модели Car.

        Returns:
            Контейнер со структурированными характеристиками и бейджем статуса.
        """
        status_colors = {
            "active": ft.Colors.GREEN_500,
            "rented": ft.Colors.BLUE_500,
            "maintenance": ft.Colors.ORANGE_500,
            "archived": ft.Colors.GREY_500,
            "other": ft.Colors.GREY_500,
        }
        badge_color = status_colors.get(car.actual_status, ft.Colors.BLUE_GREY_500)
        status_label = getattr(localization, car.actual_status)

        def spec_row(icon: str, label: str, value: str) -> ft.Row:
            """Формирует одну строку характеристики с иконкой и выравниванием по краям."""
            return ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Row(
                        spacing=8,
                        controls=[
                            ft.Icon(icon, size=18, color=ft.Colors.GREY_500),
                            ft.Text(label, size=14, color=ft.Colors.GREY_600),
                        ],
                    ),
                    ft.Text(value, size=14, weight=ft.FontWeight.W_600),
                ],
            )

        return ft.Container(
            padding=16,
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            content=ft.Column(
                spacing=12,
                controls=[
                    # Шапка карточки: Название + цветной бейдж статуса
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Text(
                                car.name,
                                size=22,
                                weight=ft.FontWeight.BOLD,
                                expand=True,
                            ),
                            ft.Container(
                                content=ft.Text(
                                    status_label,
                                    color=ft.Colors.WHITE,
                                    size=12,
                                    weight=ft.FontWeight.BOLD,
                                ),
                                bgcolor=badge_color,
                                padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                                border_radius=16,
                            ),
                        ],
                    ),
                    ft.Divider(height=1),
                    spec_row(
                        ft.Icons.CONFIRMATION_NUMBER_OUTLINED,
                        localization.plate_number,
                        f"{car.plate_number} {car.region_code}",
                    ),
                    spec_row(
                        ft.Icons.CALENDAR_TODAY_OUTLINED,
                        localization.year_of_production,
                        str(car.year),
                    ),
                    ft.Divider(height=1),
                    # Блок заметок
                    ft.Column(
                        spacing=4,
                        controls=[
                            ft.Text(
                                localization.notes, size=12, color=ft.Colors.GREY_500
                            ),
                            ft.Text(
                                car.notes or localization.no_notes,
                                size=14,
                                italic=not bool(car.notes),
                            ),
                        ],
                    ),
                ],
            ),
        )

    def build_car_specs_edit(
        self,
        car: Car,
        on_saved: Callable[[Car], None],
        on_cancel: Callable[[], None],
    ) -> ft.Control:
        """
        Формирует карточку редактирования основных характеристик автомобиля.

        Args:
            car: Объект автомобиля с текущими значениями полей.
            on_saved: Коллбэк, вызываемый после успешного сохранения в БД
                с обновлённым объектом автомобиля.
            on_cancel: Коллбэк, вызываемый при отмене редактирования.

        Returns:
            Карточка (ft.Card) с полями ввода и кнопками сохранения/отмены.
        """
        # Поля ввода, заполненные текущими значениями автомобиля
        name_field = ft.TextField(
            label=localization.name,
            value=car.name,
            expand=2,
        )
        year_field = ft.TextField(
            label=localization.year_of_production,
            value=car.year,
            expand=1,
        )
        plate_field = ft.TextField(
            label=localization.plate_number,
            value=car.plate_number or "",
            expand=2,
        )
        region_field = ft.TextField(
            label=localization.region,
            value=car.region_code or "",
            expand=1,
        )

        status_dropdown = ft.Dropdown(
            label=localization.status,
            value=car.actual_status,
            options=[
                ft.DropdownOption(
                    key="available",
                    text=localization.available,
                ),
                ft.DropdownOption(
                    key="maintenance",
                    text=localization.maintenance,
                ),
                ft.DropdownOption(
                    key="other",
                    text=localization.other,
                ),
            ],
        )

        # Текстовый индикатор ошибки валидации
        error_text = ft.Text(color=ft.Colors.RED_500, visible=False)

        def handle_save(e: ft.ControlEvent) -> None:
            """Валидирует поля, сохраняет изменения в БД и вызывает on_saved."""
            name = (name_field.value).strip()
            year_str = (year_field.value).strip()
            plate = (plate_field.value).strip()
            region = (region_field.value).strip()
            status = status_dropdown.value

            if not name or not year_str:
                if not name:
                    name_field.border = self.red_border
                else:
                    name_field.border = self.black_border

                if not year_str:
                    year_field.border = self.red_border
                else:
                    year_field.border = self.black_border
                return

            # Минимальная проверка обязательного названия автомобиля

            error_text.visible = False

            with session_factory() as db:
                car_to_update = db.get(Car, car.id)
                if car_to_update is None:
                    snack = ft.SnackBar(
                        ft.Text(localization.car_not_found),
                        bgcolor=ft.Colors.RED_500,
                        open=True,
                    )
                    self.page.overlay.append(snack)
                    self.page.update()
                    return

                car_to_update.name = name
                car_to_update.year = int(year_str)
                car_to_update.plate_number = plate
                car_to_update.region_code = region
                car_to_update.status = status
                db.commit()
                stmt = (
                    select(Car)
                    .where(Car.id == car.id)
                    .options(selectinload(Car.rentals))
                )
                updated_car = db.scalar(stmt)

            on_saved(updated_car)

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
                        ft.Row([name_field, year_field], spacing=10),
                        ft.Row([plate_field, region_field], spacing=10),
                        status_dropdown,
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
