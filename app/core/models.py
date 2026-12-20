import enum
import logging
import os
from datetime import datetime
from decimal import Decimal

from core.config import config
from sqlalchemy import (
    DECIMAL,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    and_,
    create_engine,
    func,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    foreign,
    mapped_column,
    relationship,
    sessionmaker,
)

db_path = os.path.join(config.app_data_path, "main.db")

logger = logging.getLogger(__name__)

engine = create_engine(f"sqlite:///{db_path}", echo=False)
session_factory = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    pass


class ImageType(str, enum.Enum):
    tenant_avatar = "tenant_avatar"
    tenant_doc = "tenant_doc"
    car_photo = "car_photo"
    car_doc = "car_doc"


class CarStatus(str, enum.Enum):
    available = "available"
    rented = "rented"
    maintenance = "maintenance"
    other = "other"
    archived = "archived"


class RentalStatus(str, enum.Enum):
    active = "active"
    completed = "completed"
    cancelled = "cancelled"


class RentalColor(str, enum.Enum):
    blue = "blue400"
    green = "green400"
    amber = "amber400"
    purple = "purple400"
    cyan = "cyan400"


class PaymentType(str, enum.Enum):
    income = "income"
    expense = "expense"


class Image(Base):
    """Store filesystem references and polymorphic associations for images.

    Attributes:
        id (int): Primary key.
        path (str): Relative or absolute storage path to the image file.
        object_id (int): Identifier of the linked domain entity.
        type (ImageObjectType): Image type.
    """

    __tablename__ = "images"

    id: Mapped[int] = mapped_column(primary_key=True)
    path: Mapped[str] = mapped_column(String(300))
    object_id: Mapped[int] = mapped_column(Integer)
    type: Mapped[ImageType] = mapped_column(Enum(ImageType), nullable=False)


class Car(Base):
    """Represent a vehicle asset available for lease.

    Attributes:
        id (int): Primary key.
        name (str): Vehicle name.
        year (int): Manufacture year.
        plate_number (str): Unique license plate number.
        region_code (str): Vehicle registration region code.
        status (CarStatus): Operational status of the vehicle.
        notes (str | None): Optional administrative notes.
        created_at (datetime): Timestamp when the record was created.
        updated_at (datetime | None): Timestamp when the record was last modified.
        rentals (list[Rental]): Leases associated with this vehicle.
        images (list[Image]): Read-only collection of vehicle photos.
    """

    __tablename__ = "cars"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    year: Mapped[int] = mapped_column(Integer)
    plate_number: Mapped[str | None] = mapped_column(
        String(15), unique=True, nullable=True
    )
    region_code: Mapped[str | None] = mapped_column(String(3), nullable=True)
    status: Mapped[CarStatus] = mapped_column(
        Enum(CarStatus), default=CarStatus.available
    )
    notes: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, onupdate=func.now(), nullable=True
    )

    rentals: Mapped[list["Rental"]] = relationship(back_populates="car")
    # Polymorphic join without an explicit foreign key constraint to keep the images table generic
    images: Mapped[list["Image"]] = relationship(
        "Image",
        primaryjoin=lambda: and_(
            Car.id == foreign(Image.object_id),
            Image.type == ImageType.car_photo,
        ),
        foreign_keys=[Image.object_id],
        viewonly=True,
    )
    docs: Mapped[list["Image"]] = relationship(
        primaryjoin=lambda: and_(
            Car.id == foreign(Image.object_id),
            Image.type == ImageType.car_doc,
        ),
        foreign_keys=[Image.object_id],
        viewonly=True,
    )

    @property
    def actual_status(self) -> CarStatus:
        """Возвращает реальный статус авто с учетом текущих аренд.

        Returns:
            CarStatus.RENTED, если машина сейчас в аренде, иначе ручной статус из БД.
        """
        now = datetime.now()

        is_currently_rented = any(
            rental.status == RentalStatus.active
            and rental.start_date <= now
            and (rental.end_date is None or rental.end_date >= now)
            for rental in self.rentals
        )
        if is_currently_rented:
            return CarStatus.rented

        return self.status


class Tenant(Base):
    """Represent an individual leasing a vehicle.

    Attributes:
        id (int): Primary key.
        name (str): Full legal name of the tenant.
        phone_number (str): Primary contact phone number.
        debt_sum (Decimal): Outstanding debt balance.
        is_archived (bool): Whether the tenant is hidden in the archive.
        avatar (Image): Read-only reference to the tenant's profile avatar.
        docs (list[Image]): Read-only reference to the tenant's documents.
        created_at (datetime): Timestamp when the record was created.
        updated_at (datetime | None): Timestamp when the record was last modified.
        rentals (list[Rental]): Leases associated with the tenant.
    """

    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)

    phone_number: Mapped[str] = mapped_column(String(20), nullable=False)
    debt_sum: Mapped[Decimal] = mapped_column(DECIMAL, default=Decimal(0))
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)

    # Use explicit string interpolation in primaryjoin to filter by type.
    avatar: Mapped["Image"] = relationship(
        "Image",
        primaryjoin=lambda: and_(
            Tenant.id == foreign(Image.object_id),
            Image.type == ImageType.tenant_avatar,
        ),
        foreign_keys=[Image.object_id],
        uselist=False,
        viewonly=True,
    )
    docs: Mapped[list["Image"]] = relationship(
        "Image",
        primaryjoin=lambda: and_(
            Tenant.id == foreign(Image.object_id),
            Image.type == ImageType.tenant_doc,
        ),
        foreign_keys=[Image.object_id],
        viewonly=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, onupdate=func.now(), nullable=True
    )

    rentals: Mapped[list["Rental"]] = relationship(back_populates="tenant")


class Rental(Base):
    """Represent an agreement leasing a vehicle to a tenant.

    Attributes:
        id (int): Primary key.
        car_id (int): Foreign key referencing the associated car.
        tenant_id (int): Foreign key referencing the leasing tenant.
        start_date (datetime): Rental period commencement timestamp.
        end_date (datetime | None): Rental period expiration timestamp.
        period (int): Lease duration in days.
        price_per_period (Decimal): Cost charged per specified rental period.
        total_cost (Decimal): Aggregate lease cost.
        status (RentalStatus): Current lifecycle state of the rental.
        notes (str | None): Optional contractual or condition notes.
        color (str): Color of the bar in the calendar.
        car (Car): Linked vehicle entity.
        tenant (Tenant): Linked tenant entity.
        payments (list[Payment]): Payments logged against this rental agreement.
    """

    __tablename__ = "rentals"

    id: Mapped[int] = mapped_column(primary_key=True)
    car_id: Mapped[int] = mapped_column(ForeignKey("cars.id"))
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))

    start_date: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    end_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    period: Mapped[int] = mapped_column(Integer)
    price_per_period: Mapped[Decimal] = mapped_column(DECIMAL)
    total_cost: Mapped[Decimal] = mapped_column(
        DECIMAL,
        default=Decimal(0),
    )
    status: Mapped[RentalStatus] = mapped_column(
        Enum(RentalStatus), default=RentalStatus.active
    )
    notes: Mapped[str | None] = mapped_column(String(500))
    color: Mapped[RentalColor | None] = mapped_column(Enum(RentalColor), nullable=True)

    car: Mapped["Car"] = relationship(back_populates="rentals")
    tenant: Mapped["Tenant"] = relationship(back_populates="rentals")
    payments: Mapped[list["Payment"]] = relationship(back_populates="rental")


class Payment(Base):
    """Record financial transactions, including bank statement imports.

    Attributes:
        id (int): Primary key.
        rental_id (int | None): Foreign key referencing the rental, if applicable.
        car_id (int | None): Foreign key referencing the car for direct car expenses.
        tenant_id (int | None): Foreign key referencing the tenant for direct tenant operations.
        amount (Decimal): Transaction amount.
        type (PaymentType): Transaction flow direction.
        date (datetime): Transaction recording timestamp.
        notes (str | None): Optional transaction memo.
        is_parsed (bool): Flag indicating if the record originated from an imported statement.
        operation_date (datetime | None): Execution timestamp provided by the financial provider.
        category (str | None): Banking category classification.
        value_account_currency (Decimal | None): Transaction magnitude in settlement currency.
        remainder_account_currency (Decimal | None): Running account balance post-transaction.
        processing_date (datetime | None): Timestamp when the transaction cleared.
        authorisation_code (int | None): Bank authorization transaction reference code.
        description (str | None): Raw statement description payload.
        rental (Rental): Linked rental contract if attributed.
    """

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    rental_id: Mapped[int | None] = mapped_column(
        ForeignKey("rentals.id"), nullable=True
    )
    car_id: Mapped[int | None] = mapped_column(
        ForeignKey("cars.id"), nullable=True
    )
    tenant_id: Mapped[int | None] = mapped_column(
        ForeignKey("tenants.id"), nullable=True
    )

    amount: Mapped[Decimal] = mapped_column(DECIMAL)
    type: Mapped[PaymentType] = mapped_column(Enum(PaymentType))
    date: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    notes: Mapped[str | None] = mapped_column(String(200), nullable=True)

    is_parsed: Mapped[bool] = mapped_column(Boolean, default=False)
    operation_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    value_account_currency: Mapped[Decimal | None] = mapped_column(
        DECIMAL, nullable=True
    )
    remainder_account_currency: Mapped[Decimal | None] = mapped_column(
        DECIMAL, nullable=True
    )
    processing_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    authorisation_code: Mapped[int | None] = mapped_column(
        Integer, unique=True, nullable=True
    )
    description: Mapped[str | None] = mapped_column(String(200), nullable=True)

    rental: Mapped["Rental"] = relationship(back_populates="payments")
    car: Mapped["Car | None"] = relationship()
    tenant: Mapped["Tenant | None"] = relationship()


def init_db() -> None:
    """Create database."""
    try:
        Base.metadata.create_all(engine)
        with engine.begin() as conn:
            payment_cols = {
                row[1]
                for row in conn.exec_driver_sql("PRAGMA table_info(payments)").fetchall()
            }
            if "car_id" not in payment_cols:
                conn.exec_driver_sql(
                    "ALTER TABLE payments ADD COLUMN car_id INTEGER REFERENCES cars(id)"
                )
                logger.info("Migrated payments table: added car_id column.")
            if "tenant_id" not in payment_cols:
                conn.exec_driver_sql(
                    "ALTER TABLE payments ADD COLUMN tenant_id INTEGER REFERENCES tenants(id)"
                )
                logger.info("Migrated payments table: added tenant_id column.")
        logger.info(f"Database initialized at {db_path}")
    except Exception:
        logger.exception(f"Failed to initialize database at {db_path}")
        raise
