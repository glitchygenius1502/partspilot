"""ARC-shaped domain model shared by every engine and (via OpenAPI) by the frontend.

Time convention: all intra-day times are integer minutes since 00:00 of the simulated day
(e.g. 450 = 07:30). The simulator, solver and UI all use this one unit.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import ConfigDict, Field

from app.domain.base import ApiModel

Minute = int


class Model(ApiModel):
    model_config = ConfigDict(
        extra="forbid", use_enum_values=False, json_schema_serialization_defaults_required=True
    )


# --- Enumerations -----------------------------------------------------------------------------


class NetworkVisibility(StrEnum):
    PRIVATE = "private"
    GROUP = "group"
    NETWORK = "network"


class BayType(StrEnum):
    GENERAL = "general"
    EXPRESS = "express"
    ALIGNMENT = "alignment"
    EV_HV = "ev_hv"


class TechLevel(StrEnum):
    A = "A"
    B = "B"
    C = "C"


class Cert(StrEnum):
    EV = "ev"
    ALIGNMENT = "alignment"
    DIESEL = "diesel"


class PayType(StrEnum):
    CUSTOMER = "customer"
    WARRANTY = "warranty"
    INTERNAL = "internal"


class PartType(StrEnum):
    OEM = "oem"
    AFTERMARKET = "aftermarket"
    REMAN = "reman"


class VendorType(StrEnum):
    OEM = "oem"
    AFTERMARKET = "aftermarket"


class ROStatus(StrEnum):
    SCHEDULED = "scheduled"
    CHECKED_IN = "checked_in"
    IN_PROGRESS = "in_progress"
    WAITING_ON_PARTS = "waiting_on_parts"
    DONE = "done"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"


class LineStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    WAITING_ON_PARTS = "waiting_on_parts"
    DONE = "done"


class RiskLevel(StrEnum):
    GREEN = "green"
    AMBER = "amber"
    RED = "red"


class InboundStatus(StrEnum):
    ORDERED = "ordered"
    IN_TRANSIT = "in_transit"
    RECEIVED = "received"
    CANCELLED = "cancelled"


class SourceKind(StrEnum):
    OWN_SHELF = "own_shelf"
    OWN_INBOUND = "own_inbound"
    SISTER_STORE = "sister_store"
    NETWORK_STORE = "network_store"
    VENDOR = "vendor"
    OEM = "oem"


class ActionType(StrEnum):
    TRANSFER_REQUEST = "transfer_request"
    VENDOR_PO = "vendor_po"
    SCHEDULE_COMMIT = "schedule_commit"
    CUSTOMER_MSG = "customer_msg"
    VERIFY_PICK = "verify_pick"


class ActionStatus(StrEnum):
    PROPOSED = "proposed"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    EXECUTED = "executed"
    REJECTED = "rejected"
    BLOCKED = "blocked"
    UNDONE = "undone"
    EXPIRED = "expired"  # no longer needed: the shortage cleared or someone handled it another way
    FAILED = "failed"  # approved, but the source or plan was gone by the time it ran


class PolicyMode(StrEnum):
    AUTO = "auto"
    APPROVE = "approve"
    BLOCK = "block"


class AutonomyTier(StrEnum):
    ADVISE = "advise"
    ASSIST = "assist"
    AUTO = "auto"


class Role(StrEnum):
    SERVICE_MANAGER = "service_manager"
    PARTS_MANAGER = "parts_manager"
    ADVISOR = "advisor"
    TECHNICIAN = "technician"
    LOT_ASSOCIATE = "lot_associate"
    CUSTOMER = "customer"


# --- Organisation, shop and people -------------------------------------------------------------


class Interval(Model):
    start: Minute
    end: Minute


class Store(Model):
    id: str
    name: str
    short_name: str
    city: str
    lat: float
    lng: float
    is_main: bool = False
    visibility: NetworkVisibility = NetworkVisibility.GROUP
    open_time: Minute = 450
    close_time: Minute = 1080
    labor_rate: float = 1200.0  # ₹ per labour hour at an Indian authorised workshop
    labor_gp_pct: float = 0.60
    group_id: str = "summit"  # stores outside the group are opt-in Tekion network partners
    phone: str = ""


class Bay(Model):
    id: str
    store_id: str
    name: str
    type: BayType
    equipment: list[str] = Field(default_factory=list)


class Shift(Model):
    start: Minute
    end: Minute
    breaks: list[Interval] = Field(default_factory=list)


class Technician(Model):
    id: str
    store_id: str
    name: str
    level: TechLevel
    certs: list[Cert] = Field(default_factory=list)
    efficiency: float = 1.0
    shift: Shift
    home_bay_id: str | None = None
    languages: list[str] = Field(default_factory=lambda: ["en"])
    available: bool = True


class Vehicle(Model):
    vin: str
    year: int
    make: str
    model: str
    engine: str
    trim: str = ""
    mileage: int
    is_ev: bool = False
    drivable: bool = True


class Customer(Model):
    """What engines and the LLM may see. Contact details live in CustomerContact only."""

    id: str
    first_name: str
    language: str = "en"
    contact_pref: str = "sms"
    loaner_eligible: bool = False


class CustomerContact(Model):
    customer_id: str
    last_name: str
    phone: str


# --- Catalog and inventory ---------------------------------------------------------------------


class BomItem(Model):
    part_class: str
    qty: int = 1


class OpCode(Model):
    code: str
    description: str
    flat_rate_hours: float
    bay_types: list[BayType]
    required_certs: list[Cert] = Field(default_factory=list)
    min_level: TechLevel = TechLevel.C
    bom: list[BomItem] = Field(default_factory=list)
    category: str = "maintenance"


class FitmentKey(Model):
    make: str
    model: str
    year_from: int
    year_to: int
    engine: str | None = None


class Part(Model):
    part_no: str
    part_class: str
    description: str
    type: PartType = PartType.OEM
    brand: str = ""
    fits: list[FitmentKey] = Field(default_factory=list)
    supersedes: str | None = None
    superseded_by: str | None = None
    equivalent_of: str | None = None
    cost: float
    list_price: float
    warranty_eligible: bool = True


class InventoryLot(Model):
    store_id: str
    part_no: str
    bin: str
    on_hand: int
    safety_stock: int = 0
    last_cycle_count_days: int = 0
    adjustment_rate: float = 0.0


class Reservation(Model):
    id: str
    store_id: str
    part_no: str
    qty: int
    ro_id: str
    line_id: str
    need_by: Minute
    created_at: Minute = 0


class Inbound(Model):
    id: str
    store_id: str
    part_no: str
    qty: int
    source_kind: SourceKind
    source_id: str
    eta_p50: Minute
    eta_p80: Minute
    status: InboundStatus = InboundStatus.ORDERED
    ro_id: str | None = None


class Vendor(Model):
    id: str
    name: str
    type: VendorType
    delivery_runs: list[Minute] = Field(default_factory=list)
    run_lead_minutes: int = 90
    stock_order_cutoff: Minute | None = None
    next_day_arrival: Minute | None = None
    emergency_surcharge: float = 0.0
    emergency_lead_minutes: int | None = None
    lateness_mu: float = 0.0
    lateness_sigma: float = 0.3
    serves_store_ids: list[str] = Field(default_factory=list)


# --- Work ---------------------------------------------------------------------------------------


class LinePart(Model):
    part_no: str
    part_class: str
    substituted_for: str | None = None  # original OEM number when an equivalent is installed
    qty: int = 1
    reserved_qty: int = 0  # units set aside from shelf stock
    inbound_id: str | None = None  # covered by an order placed for this RO
    issued: bool = False  # picked and handed to the technician
    verified: bool = False  # the technician scanned it and it's the right part


class ROLine(Model):
    id: str
    op_code: str
    description: str
    status: LineStatus = LineStatus.PENDING
    parts: list[LinePart] = Field(default_factory=list)
    added_mid_repair: bool = False
    added_at: Minute | None = None
    authorized: bool = True  # customer-pay work found mid-repair waits for the customer's OK
    flat_rate_hours: float


class RepairOrder(Model):
    id: str
    number: str
    store_id: str
    customer_id: str
    vehicle_vin: str
    vehicle_label: str = ""
    customer_label: str = ""
    lines: list[ROLine]
    pay_type: PayType = PayType.CUSTOMER
    waiter: bool = False
    is_flex: bool = False
    arrival_time: Minute
    promise_time: Minute
    status: ROStatus = ROStatus.SCHEDULED
    advisor: str = ""
    tech_id: str | None = None
    bay_id: str | None = None
    start: Minute | None = None
    end: Minute | None = None
    pinned: bool = False
    # The slot is held (the customer booked this technician and time): automatic re-plans keep it;
    # a person can still move it.
    slot_locked: bool = False
    declined: list[str] = Field(default_factory=list)  # work the customer said no to
    stall_remaining: Minute | None = None  # minutes of the original work left when the job stalled
    completed_at: Minute | None = None
    opened_at: Minute | None = None
    booked_at: Minute | None = None
    channel: str = "phone"
    note: str = ""
    stalled_at: Minute | None = None
    resume_at: Minute | None = None  # planned restart of a stalled job once parts are here
    loaner: bool = False  # the customer took a loaner car (so they aren't waiting at the store)
    rescheduled_to: Minute | None = None  # the customer moved pickup (or the visit) to this time


# --- Decisions ----------------------------------------------------------------------------------


class Assignment(Model):
    ro_id: str
    tech_id: str
    bay_id: str
    start: Minute
    end: Minute


class ObjectiveBreakdown(Model):
    billable_hours: float = 0.0
    lateness_minutes: int = 0
    sourcing_cost: float = 0.0
    churn: int = 0
    unscheduled: int = 0
    idle_bay_minutes: int = 0
    total: float = 0.0


class PlanChange(Model):
    ro_id: str
    ro_number: str
    kind: str  # pulled_forward | pushed_later | reassigned | scheduled | resumed | unscheduled | source
    before: Assignment | None = None
    after: Assignment | None = None
    note: str = ""


class PlanMetrics(Model):
    idle_tech_minutes: int
    stalls: int  # jobs that will stop for parts if nothing changes
    late_jobs: int
    lateness_minutes: int
    at_stake: float  # dollars of delay exposure
    billable_hours: float


class Plan(Model):
    id: str
    store_id: str
    version: int
    base_version: int
    status: str = "proposed"  # proposed | applied | discarded | stale
    created_at: Minute
    assignments: list[Assignment]
    chosen_sources: dict[str, str] = Field(default_factory=dict)  # "ro_id|line_id|part_no" -> option id
    source_labels: dict[str, str] = Field(default_factory=dict)
    objective: ObjectiveBreakdown
    before: PlanMetrics
    after: PlanMetrics
    diff: list[PlanChange] = Field(default_factory=list)
    headline: str = ""
    solver: str = "cpsat"
    solve_status: str = "optimal"
    solve_ms: int = 0
    notes: list[str] = Field(default_factory=list)


class PolicyDecision(Model):
    mode: PolicyMode
    matched_rule: str | None = None
    reason: str


class Action(Model):
    """Anything PartsPilot does to the outside world, governed by store policy."""

    id: str
    store_id: str
    type: ActionType
    summary: str
    rationale: str = ""
    ro_id: str | None = None
    ro_number: str | None = None
    cost: float = 0.0
    distance_km: float | None = None
    same_group: bool = True
    changes: int = 0
    customer_visible: int = 0  # schedule commits: moves a customer would notice
    ask_first: str = ""  # the proposer wants a person to decide even if the rules would allow it
    proposed_by: str = "PartsPilot"
    policy: PolicyDecision | None = None
    status: ActionStatus = ActionStatus.PROPOSED
    created_at: Minute
    decided_by: str | None = None
    decided_at: Minute | None = None
    executes: dict[str, object] = Field(default_factory=dict)  # the event to ingest when it runs
    result: str = ""
    reversible: bool = False
    undo: dict[str, object] = Field(default_factory=dict)
    undo_note: str | None = None  # why Undo can't work any more (worked out when actions are listed)
    customer_reply: str | None = None  # for a sent text: the customer's answer, once it comes
    preview: str = ""  # customer texts: the exact words that will be sent
    preview_lang: str | None = None
    dedupe_key: str = ""


class AuditEntry(Model):
    seq: int
    t: Minute
    store_id: str | None = None
    actor: str
    kind: str
    summary: str
    rationale: str = ""
    ro_id: str | None = None
    action_id: str | None = None
    data_hash: str
    prev_hash: str
    hash: str
