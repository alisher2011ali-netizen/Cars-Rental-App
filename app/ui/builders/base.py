import logging
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

import flet as ft
from core.config import resolve_image_path
from core.models import (
    Car,
    Image,
    ImageType,
    Payment,
    PaymentType,
    Rental,
    Tenant,
    session_factory,
)
from services.connector import Connector
from services.localization import localization
from sqlalchemy import select

logger = logging.getLogger(__name__)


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

    @staticmethod
    def compact_segment_style(is_mobile: bool) -> ft.ButtonStyle:
        """Return a compact SegmentedButton style with minimal corner rounding."""
        return ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=6 if is_mobile else 8),
            padding=(
                ft.Padding.symmetric(horizontal=4, vertical=4)
                if is_mobile
                else ft.Padding.symmetric(horizontal=10, vertical=6)
            ),
        )

    @staticmethod
    def apply_safe_area(view: ft.View) -> ft.View:
        """Wrap view contents in top/bottom SafeArea to avoid system UI intrusions."""
        controls = list(view.controls or [])
        if len(controls) == 1 and isinstance(controls[0], ft.SafeArea):
            return view

        scroll_mode = view.scroll
        if scroll_mode is None and view.data != "custom_scroll":
            scroll_mode = ft.ScrollMode.AUTO

        if len(controls) == 1 and scroll_mode is None:
            inner: ft.Control = controls[0]
        else:
            inner = ft.Column(
                controls=controls,
                scroll=scroll_mode,
                expand=True,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            )
            view.scroll = None

        view.controls = [
            ft.SafeArea(
                content=inner,
                avoid_intrusions_left=False,
                avoid_intrusions_top=True,
                avoid_intrusions_right=False,
                avoid_intrusions_bottom=True,
                expand=True,
            )
        ]
        return view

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
            target_route = self.page.views[-2].route
            await self.page.push_route(target_route)
        else:
            await self.page.push_route("/rentals")

    def create_car_card(
        self, car: Car, car_images: list[str] | None = None
    ) -> ft.Container:
        """Create a compact vehicle tile card for grid display."""
        car_images = car_images or []
        self.current_image_indices[car.id] = 0
        is_mobile = (self.page.width or 1024) < 768

        async def go_to_details(e: ft.ControlEvent) -> None:
            await self.page.push_route(f"/cars/{car.id}")

        plate_badge = ft.Container(
            content=ft.Row(
                [
                    ft.Text(
                        (car.plate_number or "—").upper(),
                        size=11 if is_mobile else 13,
                        weight=ft.FontWeight.BOLD,
                        color=ft.Colors.BLACK,
                    ),
                    ft.Container(
                        width=1,
                        height=12 if is_mobile else 14,
                        bgcolor=ft.Colors.BLACK_54,
                    ),
                    ft.Column(
                        [
                            ft.Text(
                                car.region_code or "",
                                size=9 if is_mobile else 10,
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
                spacing=4 if is_mobile else 6,
            ),
            bgcolor=ft.Colors.WHITE,
            border=ft.Border.all(1.5, ft.Colors.BLACK_87),
            border_radius=4,
            padding=ft.Padding.symmetric(
                horizontal=5 if is_mobile else 7,
                vertical=1 if is_mobile else 2,
            ),
        )

        if car_images:
            indicator = ft.Text(
                f"1/{len(car_images)}",
                size=11 if is_mobile else 12,
                weight=ft.FontWeight.BOLD,
                color=ft.Colors.ON_SURFACE_VARIANT,
            )

            image_container = ft.Container(
                content=ft.Image(
                    src=car_images[0],
                    fit=ft.BoxFit.COVER,
                ),
                expand=True,
                border_radius=0 if is_mobile else 8,
                clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            )

            image_with_swipe = self.wrap_horizontal_swipe(
                image_container,
                on_prev=lambda: self._prev_image(
                    car.id, car_images, image_container, indicator
                ),
                on_next=lambda: self._next_image(
                    car.id, car_images, image_container, indicator
                ),
                on_tap=go_to_details,
                expand=True,
            )

        else:
            image_container = ft.Container(
                content=ft.Column(
                    [
                        ft.Icon(
                            ft.Icons.DIRECTIONS_CAR,
                            size=36 if is_mobile else 44,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                        ft.Text(
                            localization.no_images,
                            size=12 if is_mobile else 13,
                            weight=ft.FontWeight.BOLD,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                            text_align=ft.TextAlign.CENTER,
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=4,
                ),
                expand=True,
                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
                alignment=ft.Alignment.CENTER,
                border_radius=0 if is_mobile else 8,
            )
            image_with_swipe = ft.GestureDetector(
                content=image_container,
                on_tap=go_to_details,
                expand=True,
            )
            indicator = ft.Text(
                "",
                size=11 if is_mobile else 12,
            )

        card_header = ft.Row(
            [
                ft.Text(
                    car.name,
                    size=13 if is_mobile else 16,
                    weight=ft.FontWeight.BOLD,
                    color=ft.Colors.ON_SURFACE,
                    max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                    expand=True,
                ),
                plate_badge,
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=4 if is_mobile else 6,
        )

        return ft.Container(
            content=ft.Column(
                [
                    ft.Container(
                        content=card_header,
                        padding=(
                            ft.Padding.symmetric(horizontal=6) if is_mobile else None
                        ),
                    ),
                    image_with_swipe,
                    ft.Row(
                        [indicator],
                        alignment=ft.MainAxisAlignment.CENTER,
                    ),
                ],
                spacing=4 if is_mobile else 8,
                expand=True,
            ),
            padding=(
                ft.Padding.only(top=6, bottom=4) if is_mobile else 12
            ),
            border_radius=8 if is_mobile else 12,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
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

    def wrap_horizontal_swipe(
        self,
        control: ft.Control,
        on_prev: Callable[[], None],
        on_next: Callable[[], None],
        *,
        threshold: float = 40.0,
        on_tap: Callable[[ft.ControlEvent], None] | None = None,
        enable_wheel: bool = False,
        expand: bool = False,
    ) -> ft.GestureDetector:
        """Wrap a control with horizontal drag-to-swipe and optional mouse-wheel navigation."""
        drag_state = {"accumulated_delta": 0.0, "swiped": False}

        def on_horizontal_drag_start(e: ft.DragStartEvent) -> None:
            drag_state["accumulated_delta"] = 0.0
            drag_state["swiped"] = False

        def on_horizontal_drag_update(e: ft.DragUpdateEvent) -> None:
            if drag_state["swiped"]:
                return
            drag_state["accumulated_delta"] += e.primary_delta or 0.0
            if drag_state["accumulated_delta"] > threshold:
                on_prev()
                drag_state["swiped"] = True
            elif drag_state["accumulated_delta"] < -threshold:
                on_next()
                drag_state["swiped"] = True

        def on_horizontal_drag_end(e: ft.DragEndEvent) -> None:
            drag_state["accumulated_delta"] = 0.0
            drag_state["swiped"] = False

        def on_scroll(e: ft.ScrollEvent) -> None:
            delta = e.scroll_delta.y or e.scroll_delta.x
            if delta > 0:
                on_next()
            elif delta < 0:
                on_prev()

        return ft.GestureDetector(
            content=control,
            on_tap=on_tap,
            on_horizontal_drag_start=on_horizontal_drag_start,
            on_horizontal_drag_update=on_horizontal_drag_update,
            on_horizontal_drag_end=on_horizontal_drag_end,
            on_scroll=on_scroll if enable_wheel else None,
            expand=expand,
        )

    def wrap_horizontal_scroll(
        self,
        row: ft.Row,
        *,
        handle_vertical_wheel: bool = True,
    ) -> ft.GestureDetector:
        """Enable coalesced mouse-wheel and mouse-drag horizontal scrolling for a Row on desktop."""
        pending_delta = [0.0]
        is_scrolling = [False]

        async def flush_scroll(duration: int = 0) -> None:
            if is_scrolling[0]:
                return
            is_scrolling[0] = True
            try:
                while abs(pending_delta[0]) >= 1.0:
                    step = pending_delta[0]
                    pending_delta[0] = 0.0
                    await row.scroll_to(delta=step, duration=duration)
            except Exception:
                logger.exception("Failed to scroll horizontal row.")
            finally:
                is_scrolling[0] = False

        async def on_wheel_scroll(e: ft.ScrollEvent) -> None:
            delta = (
                (e.scroll_delta.x or e.scroll_delta.y)
                if handle_vertical_wheel
                else e.scroll_delta.x
            )
            if delta:
                pending_delta[0] += delta
                await flush_scroll(duration=40)

        def on_horizontal_drag_start(e: ft.DragStartEvent) -> None:
            pending_delta[0] = 0.0

        async def on_horizontal_drag_update(e: ft.DragUpdateEvent) -> None:
            if e.primary_delta:
                pending_delta[0] -= e.primary_delta
                await flush_scroll(duration=0)

        return ft.GestureDetector(
            content=row,
            allowed_devices=[
                ft.PointerDeviceType.MOUSE,
                ft.PointerDeviceType.TRACKPAD,
            ],
            on_scroll=on_wheel_scroll,
            on_horizontal_drag_start=on_horizontal_drag_start,
            on_horizontal_drag_update=on_horizontal_drag_update,
        )

    def _delete_stored_image(self, image: Image) -> None:
        """Delete an Image record from the database and remove its file from disk."""
        try:
            with session_factory() as db:
                db_img = db.get(Image, image.id)
                if db_img is not None:
                    db.delete(db_img)
                    db.commit()
                else:
                    logger.warning(
                        f"Image record ID={image.id} not found in DB during deletion."
                    )
            if image.path:
                Path(resolve_image_path(image.path)).unlink(missing_ok=True)
            logger.info(
                f"Deleted stored image ID={image.id} (type={image.type}, path={image.path})."
            )
        except Exception:
            logger.exception(
                f"Failed to delete stored image ID={image.id} (path={image.path})."
            )

    def build_image_gallery(
        self,
        images: Sequence[str | Image],
        on_delete: Callable[[int], None] | None = None,
        delete_confirm_title: str | None = None,
        delete_confirm_text: str | None = None,
    ) -> Callable[[int], None]:
        """Attach a fullscreen modal image gallery to the page overlay and return an opener callback."""
        resolved_delete_title = delete_confirm_title or localization.delete_image_title
        resolved_delete_text = delete_confirm_text or localization.delete_image_confirm
        current_index = [0]

        def get_src(item: str | Image) -> str:
            return resolve_image_path(item if isinstance(item, str) else item.path)

        gallery_img = ft.Image(
            src=get_src(images[0]) if images else "",
            fit=ft.BoxFit.CONTAIN,
            expand=True,
        )
        gallery_counter = ft.Text(
            size=16,
            color=ft.Colors.ON_SURFACE,
            weight=ft.FontWeight.BOLD,
        )

        def update_gallery(refresh: bool = True) -> None:
            if not images:
                return
            gallery_img.src = get_src(images[current_index[0]])
            gallery_counter.value = f"{current_index[0] + 1} / {len(images)}"
            if refresh:
                gallery_img.update()
                gallery_counter.update()

        def close_gallery(e: ft.ControlEvent) -> None:
            gallery_overlay.visible = False
            self.page.update()

        def next_img(e: ft.ControlEvent | None) -> None:
            if current_index[0] < len(images) - 1:
                current_index[0] += 1
                update_gallery()

        def prev_img(e: ft.ControlEvent | None) -> None:
            if current_index[0] > 0:
                current_index[0] -= 1
                update_gallery()

        def delete_img(e: ft.ControlEvent) -> None:
            if on_delete is None:
                close_gallery(e)
                return

            idx_to_delete = current_index[0]

            def cancel_delete(ev: ft.ControlEvent) -> None:
                self.page.pop_dialog()

            def confirm_delete(ev: ft.ControlEvent) -> None:
                self.page.pop_dialog()
                close_gallery(ev)
                on_delete(idx_to_delete)

            confirm_dialog = ft.AlertDialog(
                title=ft.Text(resolved_delete_title),
                content=ft.Text(resolved_delete_text),
                actions=[
                    ft.TextButton(localization.cancel, on_click=cancel_delete),
                    ft.TextButton(
                        localization.delete,
                        on_click=confirm_delete,
                        style=ft.ButtonStyle(color=ft.Colors.ERROR),
                    ),
                ],
            )
            self.page.show_dialog(confirm_dialog)

        gallery_overlay = ft.Container(
            content=ft.Stack(
                [
                    self.wrap_horizontal_swipe(
                        ft.Container(
                            content=gallery_img,
                            alignment=ft.Alignment.CENTER,
                            expand=True,
                        ),
                        on_prev=lambda: prev_img(None),
                        on_next=lambda: next_img(None),
                        on_tap=close_gallery,
                        enable_wheel=True,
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
                            icon_color=ft.Colors.ON_SURFACE,
                            on_click=close_gallery,
                        ),
                        top=20,
                        left=20,
                    ),
                    ft.Row(
                        [
                            ft.IconButton(
                                ft.Icons.ARROW_BACK_IOS,
                                icon_color=ft.Colors.ON_SURFACE,
                                on_click=prev_img,
                            ),
                            gallery_counter,
                            ft.IconButton(
                                ft.Icons.ARROW_FORWARD_IOS,
                                icon_color=ft.Colors.ON_SURFACE,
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

        def open_gallery(index: int) -> None:
            """Display the modal gallery at the specified image index."""
            if not images or not (0 <= index < len(images)):
                logger.warning(
                    f"Attempted to open gallery with invalid index={index} (len={len(images)})."
                )
                return
            current_index[0] = index
            update_gallery(refresh=False)
            gallery_overlay.visible = True
            self.page.update()

        return open_gallery

    def build_documents_block(
        self,
        object_id: int,
        img_type: ImageType,
        initial_docs: Sequence[Image],
    ) -> ft.Container:
        """Build a document thumbnails block with upload, gallery preview, and deletion."""
        docs: list[Image] = list(initial_docs)
        docs_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=10)
        file_picker = ft.FilePicker()

        def render_docs() -> None:
            docs_row.controls.clear()
            if docs:
                for i, doc in enumerate(docs):
                    docs_row.controls.append(
                        ft.GestureDetector(
                            content=ft.Container(
                                content=ft.Image(
                                    src=resolve_image_path(doc.path),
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

        def delete_doc(index: int) -> None:
            if not (0 <= index < len(docs)):
                logger.warning(
                    f"Attempted to delete document with invalid index={index} (len={len(docs)})."
                )
                return
            self._delete_stored_image(docs[index])
            docs.pop(index)
            render_docs()
            docs_row.update()

        open_gallery = self.build_image_gallery(
            docs,
            on_delete=delete_doc,
            delete_confirm_title=localization.delete_document_title,
            delete_confirm_text=localization.delete_document_confirm,
        )

        async def on_add_doc_click(e: ft.ControlEvent) -> None:
            try:
                files = await file_picker.pick_files(
                    allow_multiple=True, file_type=ft.FilePickerFileType.IMAGE
                )
                if not files:
                    return

                for file in files:
                    await self.connector.save_image(
                        image_path=file.path,
                        object_id=object_id,
                        img_type=img_type.value,
                    )

                with session_factory() as db:
                    refreshed = db.scalars(
                        select(Image).where(
                            Image.object_id == object_id,
                            Image.type == img_type,
                        )
                    ).all()
                docs[:] = refreshed
                render_docs()
                docs_row.update()
                logger.info(
                    f"Added {len(files)} document(s) for {img_type.value} object_id={object_id}."
                )
            except Exception:
                logger.exception(
                    f"Failed to add document(s) for {img_type.value} object_id={object_id}."
                )

        render_docs()

        return ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text(
                                localization.documents,
                                size=18,
                                weight=ft.FontWeight.BOLD,
                                color=ft.Colors.ON_SURFACE,
                            ),
                            ft.IconButton(
                                icon=ft.Icons.ADD_PHOTO_ALTERNATE_OUTLINED,
                                icon_color=ft.Colors.PRIMARY,
                                tooltip=localization.add_photo,
                                on_click=on_add_doc_click,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    ),
                    self.wrap_horizontal_scroll(docs_row),
                ],
                spacing=10,
            ),
            padding=14,
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
        )

    def build_snack_bar(self, text: str) -> ft.SnackBar:
        return ft.SnackBar(
            content=ft.Text(text, color=ft.Colors.ON_SURFACE_VARIANT),
            duration=ft.Duration(seconds=2),
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            open=True,
        )

    def get_complete_snack_bar(self) -> ft.SnackBar:
        return self.build_snack_bar(localization.added_successfully)

    def build_not_data_view(
        self,
        title: ft.Control | None,
        icon: ft.Icon,
        text: str,
        button_text: str,
        button_route: str,
        route: str,
        nav_bar_idx: int,
        fab: ft.FloatingActionButton,
    ) -> ft.View:
        """Build an empty-state view."""
        empty_box = ft.Container(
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
                        on_click=lambda _: self.page.navigate(button_route),
                        align=ft.Alignment.CENTER,
                    ),
                ],
            ),
            padding=40,
            alignment=ft.Alignment.CENTER,
        )
        col_controls = [title, empty_box] if title is not None else [empty_box]

        return ft.View(
            route=route,
            navigation_bar=self.get_nav_bar(nav_bar_idx),
            controls=[
                ft.Container(
                    content=ft.Column(col_controls),
                    alignment=ft.Alignment.CENTER,
                ),
            ],
            floating_action_button=fab,
            floating_action_button_location=ft.FloatingActionButtonLocation.END_FLOAT,
        )

    def build_fab(self, route: str, text: str) -> ft.FloatingActionButton:
        return ft.FloatingActionButton(
            icon=ft.Icons.ADD,
            on_click=lambda _: self.page.navigate(route),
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
                foreground_image_src=resolve_image_path(tenant.avatar.path),
                radius=28,
            )

        async def go_to_details(e):
            await self.page.push_route(f"/tenants/{tenant.id}")

        is_mobile = (self.page.width or 1024) < 768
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
                spacing=10 if is_mobile else 12,
            ),
            margin=(
                ft.Margin.symmetric(horizontal=0, vertical=3)
                if is_mobile
                else ft.Margin.symmetric(horizontal=5, vertical=4)
            ),
            padding=(
                ft.Padding.symmetric(horizontal=10, vertical=10)
                if is_mobile
                else 12
            ),
            border_radius=10 if is_mobile else 12,
            bgcolor=ft.Colors.SURFACE_CONTAINER,
            on_click=go_to_details,
        )

    @staticmethod
    def _format_payment_link_label(payment: Payment) -> str | None:
        """Build a concise label describing the rental, car, or tenant linked to a payment."""
        if payment.rental:
            car_label = payment.rental.car.name if payment.rental.car else "—"
            tenant_label = payment.rental.tenant.name if payment.rental.tenant else "—"
            return f"{localization.rental} #{payment.rental.id} • {car_label} — {tenant_label}"
        if payment.car:
            return f"{localization.car}: {payment.car.name}"
        if payment.tenant:
            return f"{localization.tenants}: {payment.tenant.name}"
        return None

    def create_payment_card(
        self,
        payment: Payment,
        on_click: Callable[[Payment], None] | None = None,
    ) -> ft.Container:
        payment_type = "+" if payment.type == PaymentType.income else "-"

        text_color = (
            ft.Colors.PRIMARY if payment.type == PaymentType.income else ft.Colors.ERROR
        )

        # Strip redundant decimal zeros to show compact currency amounts (e.g. 1500 instead of 1500.00)
        formatted_amount = f"{abs(payment.amount):.2f}".rstrip("0").rstrip(".")

        def handle_click(e: ft.ControlEvent) -> None:
            if on_click is not None:
                on_click(payment)
            else:
                self.page.navigate(f"/payments/{payment.id}")

        if not payment.is_parsed:
            payment_card = self._create_not_parsed_payment_card(
                payment,
                payment_type,
                formatted_amount,
                text_color,
                on_click=handle_click,
            )

        else:
            payment_card = self._create_parsed_payment_card(
                payment,
                payment_type,
                formatted_amount,
                text_color,
                on_click=handle_click,
            )

        return payment_card

    def _create_not_parsed_payment_card(
        self,
        payment: Payment,
        payment_type: str,
        formatted_amount: str,
        text_color: ft.ColorValue,
        *,
        on_click: Callable[[ft.ControlEvent], None] | None = None,
    ) -> ft.Container:
        """Create a financial card for manual payments."""
        date_dt = payment.processing_date or payment.date
        date_str = date_dt.strftime("%d.%m.%Y") if date_dt else ""
        link_label = self._format_payment_link_label(payment)

        body_controls: list[ft.Control] = [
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
                    ft.Row(
                        [
                            ft.Container(
                                content=ft.Text(
                                    payment.category,
                                    size=11,
                                    weight=ft.FontWeight.W_600,
                                    color=ft.Colors.ON_SECONDARY_CONTAINER,
                                ),
                                padding=ft.Padding.symmetric(horizontal=8, vertical=2),
                                border_radius=6,
                                bgcolor=ft.Colors.with_opacity(0.15, ft.Colors.PRIMARY),
                                visible=bool(payment.category),
                            ),
                            ft.Text(
                                date_str,
                                size=12,
                                color=ft.Colors.ON_SURFACE_VARIANT,
                            ),
                        ],
                        spacing=8,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
        ]

        if link_label:
            body_controls.append(
                ft.Text(
                    link_label,
                    size=13,
                    weight=ft.FontWeight.W_500,
                    color=ft.Colors.ON_SURFACE,
                )
            )

        if payment.notes:
            body_controls.append(
                ft.Text(
                    f"{localization.notes}: {payment.notes}",
                    size=13,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                )
            )

        return ft.Container(
            content=ft.Column(body_controls, spacing=5),
            bgcolor=ft.Colors.SECONDARY_CONTAINER,
            padding=12,
            border_radius=10,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            on_click=on_click,
        )

    @staticmethod
    def build_pagination_bar(
        on_page_change: Callable[[int], None],
    ) -> tuple[ft.Container, Callable[[int, int, int], None]]:
        """Build a reusable bottom pagination bar and a state updater callback."""
        nav_state = {"page": 1, "total_pages": 1}

        info_text = ft.Text(
            localization.page_default,
            size=13,
            weight=ft.FontWeight.W_600,
            color=ft.Colors.ON_SURFACE_VARIANT,
            text_align=ft.TextAlign.CENTER,
        )
        prev_btn = ft.OutlinedButton(
            localization.prev_page,
            icon=ft.Icons.CHEVRON_LEFT,
            on_click=lambda _: on_page_change(max(1, nav_state["page"] - 1)),
        )
        next_btn = ft.OutlinedButton(
            localization.next_page,
            icon=ft.Icons.CHEVRON_RIGHT,
            on_click=lambda _: on_page_change(
                min(nav_state["total_pages"], nav_state["page"] + 1)
            ),
        )

        bar = ft.Container(
            visible=False,
            padding=ft.Padding.symmetric(horizontal=10, vertical=8),
            border_radius=12,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[prev_btn, info_text, next_btn],
            ),
        )

        def update_bar(page: int, total_pages: int, total_items: int) -> None:
            nav_state["page"] = page
            nav_state["total_pages"] = total_pages
            prev_btn.disabled = page <= 1
            next_btn.disabled = page >= total_pages
            info_text.value = localization.page_counter.format(
                page=page, total_pages=total_pages, total_items=total_items
            )
            bar.visible = total_pages > 1

        return bar, update_bar

    def _create_parsed_payment_card(
        self,
        payment: Payment,
        payment_type: str,
        formatted_amount: str,
        text_color: ft.ColorValue,
        *,
        on_click: Callable[[ft.ControlEvent], None] | None = None,
    ) -> ft.Container:
        """Create a financial card displaying bank statement metadata."""
        op_date_str = (
            payment.operation_date.strftime("%d.%m.%Y %H:%M")
            if payment.operation_date
            else (payment.date.strftime("%d.%m.%Y") if payment.date else "")
        )
        link_label = self._format_payment_link_label(payment)

        body_controls: list[ft.Control] = [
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
        ]
        if link_label:
            body_controls.append(
                ft.Text(
                    link_label,
                    size=13,
                    weight=ft.FontWeight.W_500,
                    color=ft.Colors.ON_SURFACE,
                )
            )
        if payment.notes:
            body_controls.append(
                ft.Text(
                    f"{localization.notes}: {payment.notes}",
                    size=12,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                )
            )
        body_controls.append(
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
            )
        )

        return ft.Container(
            content=ft.Column(body_controls, spacing=5),
            bgcolor=ft.Colors.SECONDARY_CONTAINER,
            padding=10,
            border_radius=8,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            on_click=on_click,
        )

    @staticmethod
    def build_editable_notes_card(
        initial_notes: str | None,
        on_save: Callable[[str | None], bool],
    ) -> tuple[ft.Container, Callable[[], None]]:
        """Build an always-editable notes card with auto-save on blur and check button."""
        saved_notes = (initial_notes or "").strip()

        def persist_notes() -> None:
            nonlocal saved_notes
            new_notes = (notes_field.value or "").strip()
            if new_notes == saved_notes:
                return
            if on_save(new_notes or None):
                saved_notes = new_notes
                save_notes_btn.visible = False
                save_notes_btn.update()

        def on_notes_change(e: ft.ControlEvent) -> None:
            has_changes = (notes_field.value or "").strip() != saved_notes
            if save_notes_btn.visible != has_changes:
                save_notes_btn.visible = has_changes
                save_notes_btn.update()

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
            on_blur=lambda _: persist_notes(),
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
        return notes_card, persist_notes

    def create_rental_card(self, rental: Rental) -> ft.Container:
        """Render a clean, adaptive rental card."""
        status = rental.status.value
        match status:
            case "active":
                status_text = localization.active
                status_color = ft.Colors.GREEN_500
            case "completed":
                status_text = localization.completed
                status_color = ft.Colors.BLUE_GREY_400
            case "cancelled":
                status_text = localization.cancelled
                status_color = ft.Colors.RED_500
            case _:
                status_text = localization.other
                status_color = ft.Colors.GREY_500

        start_str = (
            rental.start_date.strftime("%d.%m.%Y")
            if isinstance(rental.start_date, datetime)
            else str(rental.start_date)
        )
        end_str = (
            rental.end_date.strftime("%d.%m.%Y")
            if isinstance(rental.end_date, datetime)
            else (str(rental.end_date) if rental.end_date else "—")
        )
        car_name = rental.car.name if rental.car else "—"
        car_plate = (rental.car.plate_number or "—") if rental.car else "—"
        tenant_name = rental.tenant.name if rental.tenant else "—"
        tenant_phone = rental.tenant.phone_number if rental.tenant else "—"
        total_str = (
            f"{rental.total_cost:.2f}".rstrip("0").rstrip(".") or "0"
            if rental.total_cost is not None
            else "0"
        )

        status_badge = ft.Container(
            content=ft.Text(
                status_text,
                size=12,
                weight=ft.FontWeight.W_600,
                color=status_color,
            ),
            bgcolor=ft.Colors.with_opacity(0.15, status_color),
            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            border_radius=8,
        )

        return ft.Container(
            on_click=lambda _, r_id=rental.id: self.page.navigate(f"/rentals/{r_id}"),
            padding=14,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            border_radius=12,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            content=ft.Column(
                spacing=10,
                controls=[
                    # Шапка: номер аренды + статус-бейдж
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Row(
                                spacing=6,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                controls=[
                                    ft.Icon(
                                        ft.Icons.KEY,
                                        size=16,
                                        color=ft.Colors.PRIMARY,
                                    ),
                                    ft.Text(
                                        f"{localization.rental} #{rental.id}",
                                        size=14,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.ON_SURFACE,
                                    ),
                                ],
                            ),
                            status_badge,
                        ],
                    ),
                    ft.Divider(color=ft.Colors.OUTLINE_VARIANT, height=1),
                    # Автомобиль и водитель
                    ft.Row(
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Icon(
                                ft.Icons.DIRECTIONS_CAR,
                                size=20,
                                color=ft.Colors.PRIMARY,
                            ),
                            ft.Column(
                                spacing=2,
                                expand=True,
                                controls=[
                                    ft.Text(
                                        car_name,
                                        size=15,
                                        weight=ft.FontWeight.BOLD,
                                        color=ft.Colors.ON_SURFACE,
                                        max_lines=1,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                    ),
                                    ft.Text(
                                        f"{localization.plate_number}: {car_plate}",
                                        size=12,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                ],
                            ),
                        ],
                    ),
                    ft.Row(
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Icon(
                                ft.Icons.PERSON,
                                size=20,
                                color=ft.Colors.ON_SURFACE_VARIANT,
                            ),
                            ft.Column(
                                spacing=2,
                                expand=True,
                                controls=[
                                    ft.Text(
                                        tenant_name,
                                        size=14,
                                        weight=ft.FontWeight.W_600,
                                        color=ft.Colors.ON_SURFACE,
                                        max_lines=1,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                    ),
                                    ft.Text(
                                        tenant_phone,
                                        size=12,
                                        color=ft.Colors.ON_SURFACE_VARIANT,
                                    ),
                                ],
                            ),
                        ],
                    ),
                    # Низ: даты аренды + итоговая сумма
                    ft.Container(
                        padding=ft.Padding.symmetric(horizontal=10, vertical=8),
                        border_radius=8,
                        bgcolor=ft.Colors.SURFACE_CONTAINER,
                        content=ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            wrap=True,
                            spacing=8,
                            controls=[
                                ft.Row(
                                    spacing=6,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                    controls=[
                                        ft.Icon(
                                            ft.Icons.CALENDAR_TODAY,
                                            size=14,
                                            color=ft.Colors.ON_SURFACE_VARIANT,
                                        ),
                                        ft.Text(
                                            f"{start_str} — {end_str}",
                                            size=13,
                                            weight=ft.FontWeight.W_500,
                                            color=ft.Colors.ON_SURFACE,
                                        ),
                                    ],
                                ),
                                ft.Text(
                                    f"{total_str} {localization.currency}",
                                    size=15,
                                    weight=ft.FontWeight.BOLD,
                                    color=ft.Colors.GREEN_600,
                                ),
                            ],
                        ),
                    ),
                ],
            ),
        )
