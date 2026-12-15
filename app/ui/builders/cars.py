import logging

import flet as ft
from core.models import Car, session_factory
from services.localization import localization
from sqlalchemy import select
from sqlalchemy.orm import joinedload
from ui.builders.base import Builder

logger = logging.getLogger(__name__)


class CarBuilder(Builder):
    """Build UI views for CARS."""

    def build_cars_view(self) -> ft.View:
        """Build the cars list view."""
        with session_factory() as db:
            stmt = select(Car).options(joinedload(Car.images))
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
                .options(joinedload(Car.images), joinedload(Car.rentals))
            )
            car = db.scalars(stmt).unique().first()

        if not car:
            return ft.View(
                route=f"/cars/{car_id}",
                controls=[
                    ft.AppBar(title=ft.Text(localization.error)),
                    ft.Text(localization.car_not_found, color=ft.Colors.ERROR),
                    ft.Button(
                        localization.back,
                        icon=ft.Icons.ARROW_BACK,
                        on_click=self.page.run_task(self.page.push_route, "/rentals"),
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

        add_photo_btn = ft.Button(
            localization.add_photo,
            icon=ft.Icons.ADD,
        )

        car_info = ft.Column(
            [
                ft.Text(car.name, size=24, weight=ft.FontWeight.BOLD),
                ft.Text(f"{localization.year_of_production}: {car.year}", size=16),
                ft.Text(f"{localization.plate_number}: {car.plate_number}", size=16),
                ft.Text(
                    f"{localization.status}: {localization.__getattr__(car.status.value)}",
                    size=16,
                ),
                ft.Text(
                    f"{localization.notes}: {car.notes or localization.no_notes}",
                    size=16,
                ),
            ],
            spacing=5,
        )

        active_rental_btn = ft.Container()
        if hasattr(car, "rentals") and car.rentals:
            # Select the most recent lease chronologically assuming list preserves append order
            active_rental = car.rentals[-1]
            active_rental_btn = ft.Button(
                f"{localization.current_rental} #{active_rental.id}",
                icon=ft.Icons.KEY,
                on_click=lambda _: self.page.run_task(
                    self.page.push_route, f"/rentals/{active_rental.id}"
                ),
                icon_color=ft.Colors.PRIMARY,
            )

        # --- Диалог и кнопка удаления автомобиля ---
        def close_car_dialog(e):
            confirm_car_dialog.open = False
            self.page.update()

        async def delete_car_confirm(e):
            # TODO: fix it so that EVERYTHING related is deleted
            confirm_car_dialog.open = False
            with session_factory() as db:
                db.delete(car)
                db.commit()
            self.page.update()
            await self.page.push_route("/cars")

        confirm_car_dialog = ft.AlertDialog(
            title=ft.Text("Удалить автомобиль?"),
            content=ft.Text(f"Вы точно хотите удалить {car.name}?"),
            actions=[
                ft.TextButton(localization.back, on_click=close_car_dialog),
                ft.TextButton(
                    "Удалить",
                    on_click=delete_car_confirm,
                    style=ft.ButtonStyle(color=ft.Colors.ERROR),
                ),
            ],
        )

        def open_car_delete_dialog(e):
            if confirm_car_dialog not in self.page.overlay:
                self.page.overlay.append(confirm_car_dialog)
            confirm_car_dialog.open = True
            self.page.update()

        delete_car_button = ft.IconButton(
            icon=ft.Icons.DELETE_OUTLINE,
            icon_color=ft.Colors.ERROR,
            tooltip="Удалить авто",
            on_click=open_car_delete_dialog,
        )

        # TODO: больше функций редактирования

        return ft.View(
            route=f"/cars/{car_id}",
            controls=[
                ft.AppBar(
                    title=ft.Text(f"{localization.car_details} #{car_id}"),
                    leading=ft.IconButton(ft.Icons.ARROW_BACK, on_click=self.go_back),
                    actions=[delete_car_button],
                ),
                ft.Container(
                    content=ft.Column(
                        [
                            images_row,
                            add_photo_btn,
                            ft.Divider(height=30),
                            car_info,
                            ft.Container(height=10),
                            active_rental_btn,
                        ],
                        scroll=ft.ScrollMode.AUTO,
                    ),
                    padding=20,
                    expand=True,
                ),
            ],
        )
