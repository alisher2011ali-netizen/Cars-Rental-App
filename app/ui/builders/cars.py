import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import flet as ft
from core.config import resolve_image_path
from core.models import (
    Car,
    CarStatus,
    Image,
    ImageType,
    Rental,
    RentalStatus,
    session_factory,
)
from services.localization import localization
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import selectinload
from ui.builders.base import Builder

logger = logging.getLogger(__name__)


class CarBuilder(Builder):
    """Build UI views for CARS."""

    @staticmethod
    def filter_cars(
        cars: list[Car],
        *,
        search_query: str = "",
        status_filter: str = "active",
    ) -> list[Car]:
        """Filter cars by search text (name/plate) and effective status."""
        q = search_query.strip().lower()
        result: list[Car] = []
        for car in cars:
            eff_status = car.actual_status
            if status_filter == "active":
                if eff_status == CarStatus.archived:
                    continue
            elif status_filter == "available":
                if eff_status != CarStatus.available:
                    continue
            elif status_filter == "rented":
                if eff_status != CarStatus.rented:
                    continue
            elif status_filter == "archived" and eff_status != CarStatus.archived:
                continue

            if q:
                blob = f"{car.name} {car.plate_number or ''}".lower()
                if q not in blob:
                    continue
            result.append(car)
        return result

    def build_cars_view(self) -> ft.View:
        """Build the cars list view with lightweight search and status filter."""
        with session_factory() as db:
            stmt = (
                select(Car)
                .options(selectinload(Car.images), selectinload(Car.rentals))
                .order_by(Car.name.asc())
            )
            cars_list = list(db.scalars(stmt).unique().all())

        fab = self.build_fab("/add_car", localization.add_car)

        if not cars_list:
            return self.build_not_data_view(
                title=None,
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

        is_mobile = (self.page.width or 1024) < 768
        car_state: dict[str, str] = {"search": "", "status": "active"}

        cars_grid = ft.GridView(
            expand=True,
            runs_count=2 if is_mobile else 4,
            child_aspect_ratio=0.82 if is_mobile else 0.95,
            spacing=6 if is_mobile else 14,
            run_spacing=6 if is_mobile else 14,
            padding=(
                ft.Padding.symmetric(horizontal=4, vertical=4) if is_mobile else 16
            ),
            controls=[],
        )
        empty_filter_box = ft.Container(
            visible=False,
            expand=True,
            alignment=ft.Alignment.CENTER,
            padding=32,
            content=ft.Column(
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=10,
                controls=[
                    ft.Icon(
                        ft.Icons.DIRECTIONS_CAR,
                        size=52,
                        color=ft.Colors.GREY_400,
                    ),
                    ft.Text(
                        localization.no_cars_filtered,
                        size=16,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
            ),
        )

        def render_cars() -> None:
            filtered = self.filter_cars(
                cars_list,
                search_query=car_state["search"],
                status_filter=car_state["status"],
            )
            cars_grid.controls.clear()
            for car in filtered:
                cars_grid.controls.append(
                    self.create_car_card(
                        car, [resolve_image_path(img.path) for img in car.images]
                    )
                )
            has_items = bool(filtered)
            cars_grid.visible = has_items
            empty_filter_box.visible = not has_items

        def on_search_change(e: ft.ControlEvent) -> None:
            car_state["search"] = e.control.value or ""
            render_cars()
            self.page.update()

        def on_status_change(e: ft.ControlEvent) -> None:
            car_state["status"] = next(iter(e.control.selected), "active")
            render_cars()
            self.page.update()

        search_field = ft.TextField(
            hint_text=localization.search_cars_hint,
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
                        localization.active_short
                        if is_mobile
                        else localization.active_plural,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
                ft.Segment(
                    value="available",
                    label=ft.Text(
                        localization.available_short
                        if is_mobile
                        else localization.available_plural,
                        size=12 if is_mobile else None,
                        max_lines=1,
                    ),
                ),
                ft.Segment(
                    value="rented",
                    label=ft.Text(
                        localization.in_rental,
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

        render_cars()

        filter_header = ft.Container(
            padding=(
                ft.Padding.only(left=4, right=4, top=6)
                if is_mobile
                else ft.Padding.only(left=16, right=16, top=10)
            ),
            content=ft.Column(
                spacing=6 if is_mobile else 8,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                controls=[search_field, status_filter],
            ),
        )

        return ft.View(
            route="/cars",
            padding=0 if is_mobile else 10,
            navigation_bar=self.get_nav_bar(1),
            data="custom_scroll",
            controls=[
                ft.Column(
                    expand=True,
                    spacing=4,
                    controls=[filter_header, cars_grid, empty_filter_box],
                )
            ],
            floating_action_button=fab,
            floating_action_button_location=ft.FloatingActionButtonLocation.END_FLOAT,
        )

    def build_add_car_view(self) -> ft.View:
        """Build the vehicle adding view with photo and document previews."""
        selected_images_paths: list[str] = []
        selected_doc_paths: list[str] = []

        file_picker = ft.FilePicker()
        docs_picker = ft.FilePicker()

        photos_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=8)
        docs_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=8)

        def render_selected_media(
            paths: list[str],
            row: ft.Row,
            opener: Callable[[int], None],
            tooltip_text: str | None = None,
        ) -> None:
            row.controls.clear()
            for idx, path in enumerate(paths):
                row.controls.append(
                    ft.GestureDetector(
                        content=ft.Image(
                            src=path,
                            width=180,
                            height=135,
                            fit=ft.BoxFit.COVER,
                            border_radius=8,
                            tooltip=tooltip_text,
                        ),
                        on_tap=lambda _, i=idx: opener(i),
                    )
                )

        def delete_selected_photo(index: int) -> None:
            if 0 <= index < len(selected_images_paths):
                selected_images_paths.pop(index)
                render_selected_media(
                    selected_images_paths, photos_row, open_photos_gallery
                )
                photos_row.update()

        def delete_selected_doc(index: int) -> None:
            if 0 <= index < len(selected_doc_paths):
                selected_doc_paths.pop(index)
                render_selected_media(
                    selected_doc_paths,
                    docs_row,
                    open_docs_gallery,
                    localization.remove_document,
                )
                docs_row.update()

        open_photos_gallery = self.build_image_gallery(
            selected_images_paths,
            on_delete=delete_selected_photo,
        )
        open_docs_gallery = self.build_image_gallery(
            selected_doc_paths,
            on_delete=delete_selected_doc,
            delete_confirm_title=localization.delete_document_title,
            delete_confirm_text=localization.delete_document_confirm,
        )

        async def pick_image_click(e: ft.ControlEvent) -> None:
            files = await file_picker.pick_files(
                allow_multiple=True, file_type=ft.FilePickerFileType.IMAGE
            )
            if not files:
                return
            for file in files:
                if file.path and file.path not in selected_images_paths:
                    selected_images_paths.append(file.path)
            render_selected_media(
                selected_images_paths, photos_row, open_photos_gallery
            )
            photos_row.update()

        async def pick_docs_click(e: ft.ControlEvent) -> None:
            files = await docs_picker.pick_files(
                allow_multiple=True, file_type=ft.FilePickerFileType.IMAGE
            )
            if not files:
                return
            for file in files:
                if file.path and file.path not in selected_doc_paths:
                    selected_doc_paths.append(file.path)
            render_selected_media(
                selected_doc_paths,
                docs_row,
                open_docs_gallery,
                localization.remove_document,
            )
            docs_row.update()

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
                logger.warning(f"Car creation rejected: invalid year '{year_str}'.")
                snack = ft.SnackBar(
                    ft.Text(localization.invalid_year_digits),
                    bgcolor=ft.Colors.RED_500,
                    open=True,
                )
                self.page.overlay.append(snack)
                return

            plate_num = plate_num_input.value.strip()
            region_code = region_code_input.value.strip()

            try:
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

                for doc_path in selected_doc_paths:
                    await self.connector.save_image(
                        image_path=doc_path,
                        object_id=new_car.id,
                        img_type="car_doc",
                    )

                self.get_complete_snack_bar()
                await self.page.push_route("/cars")
            except Exception:
                logger.exception(f"Failed to save new car '{name}'.")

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
                    self.wrap_horizontal_scroll(photos_row),
                    ft.TextButton(
                        localization.upload_images,
                        icon=ft.Icons.UPLOAD_FILE,
                        on_click=pick_image_click,
                    ),
                    self.wrap_horizontal_scroll(docs_row),
                    ft.Button(
                        localization.upload_documents,
                        icon=ft.Icons.UPLOAD_FILE,
                        on_click=pick_docs_click,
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
            scroll=ft.ScrollMode.AUTO,
            controls=[input],
        )

    def build_car_details_view(self, car_id: int) -> ft.View:
        """Construct the detailed vehicle view."""
        with session_factory() as db:
            stmt = (
                select(Car)
                .where(Car.id == car_id)
                .options(
                    selectinload(Car.images),
                    selectinload(Car.docs),
                    selectinload(Car.rentals),
                )
            )
            car = db.scalars(stmt).first()

        if not car:
            logger.warning(f"Car ID={car_id} not found when building details view.")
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

        car_images: list[Image] = list(car.images)
        images_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=10)

        def render_car_images() -> None:
            images_row.controls.clear()
            if car_images:
                for i, img in enumerate(car_images):
                    images_row.controls.append(
                        ft.GestureDetector(
                            content=ft.Image(
                                src=resolve_image_path(img.path),
                                width=266,
                                height=200,
                                fit=ft.BoxFit.COVER,
                                border_radius=8,
                            ),
                            # Bind the current iteration index as a default argument to prevent late-binding loop capture
                            on_tap=lambda _, idx=i: open_gallery(idx),
                        )
                    )
            else:
                images_row.controls.append(
                    ft.Text(localization.no_photo, color=ft.Colors.ON_SURFACE_VARIANT)
                )

        def delete_car_image(index: int) -> None:
            if not (0 <= index < len(car_images)):
                return
            self._delete_stored_image(car_images[index])
            car_images.pop(index)
            render_car_images()
            images_row.update()

        open_gallery = self.build_image_gallery(
            car_images,
            on_delete=delete_car_image,
            delete_confirm_title=localization.delete_photo_title,
            delete_confirm_text=localization.delete_photo_confirm,
        )
        render_car_images()

        file_picker = ft.FilePicker()

        async def on_add_photo_click(e: ft.ControlEvent) -> None:
            try:
                files = await file_picker.pick_files(
                    allow_multiple=True, file_type=ft.FilePickerFileType.IMAGE
                )
                if not files:
                    return

                for file in files:
                    await self.connector.save_image(
                        image_path=file.path, object_id=car.id, img_type="car_photo"
                    )

                logger.info(f"Added {len(files)} photo(s) to car ID={car.id}.")
                persist_notes()
                new_view = self.apply_safe_area(self.build_car_details_view(car.id))
                if self.page.views:
                    self.page.views[-1] = new_view
                else:
                    self.page.views.append(new_view)
                self.page.update()
            except Exception:
                logger.exception(f"Failed to add photo(s) to car ID={car.id}.")

        add_photo_btn = ft.Button(
            localization.add_photo, icon=ft.Icons.ADD, on_click=on_add_photo_click
        )

        now = datetime.now()
        active_rental = next(
            (
                r
                for r in reversed(car.rentals)
                if r.status == RentalStatus.active
                and r.start_date <= now
                and (r.end_date is None or r.end_date >= now)
            ),
            None,
        )
        if active_rental is not None:
            active_rental_btn = ft.Button(
                f"{localization.current_rental} #{active_rental.id}",
                icon=ft.Icons.KEY,
                on_click=lambda _, r_id=active_rental.id: self.page.navigate(
                    f"/rentals/{r_id}"
                ),
                icon_color=ft.Colors.PRIMARY,
            )
        else:
            active_rental_btn = ft.Button(
                localization.rent_out,
                icon=ft.Icons.ADD_CIRCLE_OUTLINE,
                on_click=lambda _, c_id=car.id: self.page.navigate(
                    f"/add_rental/{c_id}"
                ),
                icon_color=ft.Colors.PRIMARY,
            )

        add_expense_btn = ft.Button(
            localization.add_expense,
            icon=ft.Icons.MONEY_OFF,
            on_click=lambda _, c_id=car.id: self.page.navigate(
                f"/add_payment/car/{c_id}"
            ),
            icon_color=ft.Colors.RED_500,
        )

        is_car_archived = car.status == CarStatus.archived

        # --- Диалог и кнопка удаления / архивации / разархивации автомобиля ---
        def open_car_remove_dialog(e: ft.ControlEvent) -> None:
            """Проверяет историю машины и открывает удаление, архивацию либо разархивацию."""
            if is_car_archived:

                def close_unarchive_dialog(ev: ft.ControlEvent) -> None:
                    unarchive_dialog.open = False
                    self.page.update()

                async def confirm_unarchive(ev: ft.ControlEvent) -> None:
                    unarchive_dialog.open = False
                    try:
                        with session_factory() as db:
                            db_car = db.get(Car, car.id)
                            if db_car:
                                db_car.status = CarStatus.available
                                db.commit()
                                logger.info(f"Car ID={car.id} unarchived.")
                            else:
                                logger.warning(
                                    f"Car ID={car.id} not found during unarchiving."
                                )
                        self.page.update()
                        await self.page.push_route("/cars")
                    except Exception:
                        logger.exception(f"Failed to unarchive car ID={car.id}.")

                unarchive_dialog = ft.AlertDialog(
                    title=ft.Text(localization.unarchive_car_title),
                    content=ft.Text(
                        localization.unarchive_car_message.format(car_name=car.name)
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
                # 1. Проверяем, есть ли вообще какие-либо аренды у этой машины
                rentals_count = (
                    db.scalar(
                        select(func.count(Rental.id)).where(Rental.car_id == car.id)
                    )
                    or 0
                )

                # 2. Если аренды есть, проверяем, не идет ли активная аренда прямо сейчас или в будущем
                has_active_rentals = False
                if rentals_count > 0:
                    now = datetime.now()
                    active_id = db.scalar(
                        select(Rental.id)
                        .where(
                            and_(
                                Rental.car_id == car.id,
                                Rental.status == RentalStatus.active,
                                or_(Rental.end_date >= now, Rental.end_date.is_(None)),
                            )
                        )
                        .limit(1)
                    )
                    has_active_rentals = active_id is not None

            # Сценарий А: Машина сейчас в аренде — запрещаем любые действия
            if has_active_rentals:
                logger.warning(
                    f"Blocked deletion/archiving of car ID={car.id}: active rentals exist."
                )
                snack = ft.SnackBar(
                    content=ft.Text(localization.car_has_active_rental_error),
                    bgcolor=ft.Colors.ERROR,
                    open=True,
                )
                self.page.overlay.append(snack)
                self.page.update()
                return

            is_permanent_delete = rentals_count == 0

            def close_dialog(ev: ft.ControlEvent) -> None:
                """Закрывает диалог подтверждения."""
                dialog.open = False
                self.page.update()

            async def confirm_action(ev: ft.ControlEvent) -> None:
                """Выполняет полное удаление или перенос в архив."""
                dialog.open = False
                image_paths: list[str] = []
                try:
                    with session_factory() as db:
                        db_car = db.get(Car, car.id)
                        if db_car:
                            if is_permanent_delete:
                                # Удаляем полностью вместе со связанными изображениями и файлами
                                car_imgs = db.scalars(
                                    select(Image).where(
                                        and_(
                                            Image.object_id == car.id,
                                            Image.type.in_(
                                                [ImageType.car_photo, ImageType.car_doc]
                                            ),
                                        )
                                    )
                                ).all()
                                for img in car_imgs:
                                    image_paths.append(img.path)
                                    db.delete(img)
                                db.delete(db_car)
                            else:
                                # Переводим в архив, сохраняя финансовую историю
                                db_car.status = CarStatus.archived
                            db.commit()
                            logger.info(
                                f"Car ID={car.id} {'permanently deleted' if is_permanent_delete else 'archived'}."
                            )
                        else:
                            logger.warning(
                                f"Car ID={car.id} not found during {'deletion' if is_permanent_delete else 'archiving'}."
                            )

                    for path in image_paths:
                        if path:
                            Path(resolve_image_path(path)).unlink(missing_ok=True)

                    self.page.update()
                    await self.page.push_route("/cars")
                except Exception:
                    logger.exception(f"Failed to remove/archive car ID={car.id}.")

            # Настраиваем тексты и цвета диалога под выбранный сценарий
            if is_permanent_delete:
                dialog_title = localization.delete_car_title
                dialog_text = localization.delete_car_confirm.format(car_name=car.name)
                confirm_label = localization.delete_forever
                confirm_color = ft.Colors.ERROR
            else:
                dialog_title = localization.move_to_archive_title
                dialog_text = localization.archive_car_confirm.format(
                    car_name=car.name, rentals_count=rentals_count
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

        has_car_rentals = bool(car.rentals)
        if is_car_archived:
            car_action_icon = ft.Icons.UNARCHIVE_OUTLINED
            car_action_color = ft.Colors.GREEN_600
            car_action_tooltip = localization.unarchive
        elif has_car_rentals:
            car_action_icon = ft.Icons.ARCHIVE_OUTLINED
            car_action_color = ft.Colors.ORANGE_600
            car_action_tooltip = localization.move_to_archive
        else:
            car_action_icon = ft.Icons.DELETE_OUTLINE
            car_action_color = ft.Colors.ERROR
            car_action_tooltip = localization.delete_car_tooltip

        remove_car_button = ft.IconButton(
            icon=car_action_icon,
            icon_color=car_action_color,
            tooltip=car_action_tooltip,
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
            nonlocal is_editing, car_info, car
            is_editing = False
            if updated_car is not None:
                # Пересобираем car_info с актуальными данными после сохранения
                car = updated_car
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
            icon=ft.Icons.EDIT, on_click=toggle_edit_mode, tooltip=localization.edit
        )

        saved_notes = (car.notes or "").strip()

        def persist_notes() -> None:
            """Persist modified vehicle notes to the database."""
            nonlocal saved_notes
            new_notes = (notes_field.value or "").strip()
            if new_notes == saved_notes:
                if save_notes_btn.visible:
                    save_notes_btn.visible = False
                    save_notes_btn.update()
                return

            try:
                with session_factory() as db:
                    db_car = db.get(Car, car.id)
                    if db_car is None:
                        logger.warning(f"Car ID={car.id} not found while saving notes.")
                        return
                    db_car.notes = new_notes or None
                    db.commit()

                saved_notes = new_notes
                car.notes = new_notes or None
                save_notes_btn.visible = False
                save_notes_btn.update()
                logger.info(f"Updated notes for car ID={car.id}.")
            except Exception:
                logger.exception(f"Failed to save notes for car ID={car.id}.")

        def on_notes_change(e: ft.ControlEvent) -> None:
            has_changes = (notes_field.value or "").strip() != saved_notes
            if save_notes_btn.visible != has_changes:
                save_notes_btn.visible = has_changes
                save_notes_btn.update()

        def on_notes_blur(e: ft.ControlEvent) -> None:
            persist_notes()

        save_notes_btn = ft.IconButton(
            icon=ft.Icons.CHECK,
            icon_size=18,
            icon_color=ft.Colors.PRIMARY,
            tooltip=localization.save,
            visible=False,
            width=28,
            height=28,
            style=ft.ButtonStyle(padding=0),
            on_click=lambda _: persist_notes(),
        )
        notes_field = ft.TextField(
            value=saved_notes,
            hint_text=localization.no_notes,
            multiline=True,
            min_lines=2,
            max_lines=6,
            max_length=500,
            border=ft.NoInputBorder(),
            on_change=on_notes_change,
            on_blur=on_notes_blur,
        )
        notes_card = ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=12),
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            content=ft.Column(
                spacing=4,
                controls=[
                    ft.Row(
                        height=28,
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Text(
                                localization.notes,
                                size=12,
                                color=ft.Colors.GREY_500,
                            ),
                            save_notes_btn,
                        ],
                    ),
                    notes_field,
                ],
            ),
        )

        documents_block = self.build_documents_block(
            car.id, ImageType.car_doc, car.docs
        )

        async def handle_back(e: ft.ControlEvent) -> None:
            persist_notes()
            await self.go_back(e)

        return ft.View(
            route=f"/cars/{car_id}",
            controls=[
                ft.AppBar(
                    title=ft.Text(f"{localization.car_details} #{car_id}"),
                    leading=ft.IconButton(ft.Icons.ARROW_BACK, on_click=handle_back),
                    actions=[edit_button],
                ),
                ft.Container(
                    content=ft.Column(
                        [
                            self.wrap_horizontal_scroll(images_row),
                            add_photo_btn,
                            ft.Divider(height=30),
                            specs_container,
                            notes_card,
                            documents_block,
                            ft.Row(
                                [
                                    ft.Row(
                                        [active_rental_btn, add_expense_btn],
                                        wrap=True,
                                        spacing=8,
                                    ),
                                    remove_car_button,
                                ],
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                wrap=True,
                                spacing=8,
                            ),
                        ],
                        scroll=ft.ScrollMode.AUTO,
                        spacing=12,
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
            year = year_field.value
            plate = (plate_field.value).strip()
            region = (region_field.value).strip()
            status = status_dropdown.value

            if not name or not year:
                logger.warning(
                    f"Car ID={car.id} edit validation failed: empty name or year."
                )
                if not name:
                    name_field.border = self.red_border
                else:
                    name_field.border = self.black_border

                if not year:
                    year_field.border = self.red_border
                else:
                    year_field.border = self.black_border
                return

            # Минимальная проверка обязательного названия автомобиля

            error_text.visible = False

            try:
                with session_factory() as db:
                    car_to_update = db.get(Car, car.id)
                    if car_to_update is None:
                        logger.warning(f"Car ID={car.id} not found during specs edit.")
                        snack = ft.SnackBar(
                            ft.Text(localization.car_not_found),
                            bgcolor=ft.Colors.RED_500,
                            open=True,
                        )
                        self.page.overlay.append(snack)
                        self.page.update()
                        return

                    car_to_update.name = name
                    car_to_update.year = year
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

                logger.info(f"Updated specs for car ID={car.id}.")
                on_saved(updated_car)
            except Exception:
                logger.exception(f"Failed to update specs for car ID={car.id}.")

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
