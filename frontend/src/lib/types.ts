export type RoomKind = "single" | "double" | "twin" | "family" | "suite" | "other";

export interface RoomImage {
  id: number;
  alt_text: string;
  width: number;
  height: number;
  sort_order: number;
  url: string;
  thumb_url: string;
}

export interface Availability {
  check_in: string;
  check_out: string;
  nights: number;
  available: boolean;
  units_left: number;
  total_price: number;
  average_per_night: number;
  /** Names of the seasonal prices that apply to some of these nights */
  offers: string[];
  /** The same stay at the usual price */
  regular_total: number | null;
  /** Sold-out nights of the asked stay, and the next stay of as many nights that is free (null when none soon) */
  full_nights: string[];
  next_check_in: string | null;
  next_check_out: string | null;
}

/** A seasonal price the website announces (both dates included). */
export interface RoomOffer {
  name: string;
  start_date: string;
  end_date: string;
  price_per_night: number;
}

export interface Room {
  id: number;
  name: string;
  slug: string;
  kind: RoomKind;
  summary: string;
  description: string;
  price_per_night: number;
  capacity: number;
  beds: string;
  size_sqm: number | null;
  amenities: string[];
  images: RoomImage[];
  availability: Availability | null;
  offers: RoomOffer[];
}

export interface AdminRoom extends Room {
  quantity: number;
  is_active: boolean;
  sort_order: number;
  created_at: string;
  updated_at: string;
  upcoming_bookings: number;
}

export interface RoomInput {
  name: string;
  kind: RoomKind;
  summary: string;
  description: string;
  price_per_night: number;
  capacity: number;
  beds: string;
  size_sqm: number | null;
  amenities: string[];
  quantity: number;
  is_active: boolean;
  sort_order: number;
}

export interface NightPrice {
  date: string;
  price: number;
  /** The seasonal price that sets this night, if any */
  offer: string | null;
}

export interface Quote {
  room_id: number;
  check_in: string;
  check_out: string;
  nights: number;
  guests: number;
  available: boolean;
  units_left: number;
  message: string | null;
  nightly: NightPrice[];
  total: number;
  /** Sold-out nights of the asked stay, and the next stay of as many nights that is free (null when none soon) */
  full_nights: string[];
  next_check_in: string | null;
  next_check_out: string | null;
}

export type BookingStatus = "pending" | "confirmed" | "checked_in" | "checked_out" | "cancelled" | "no_show";

export const GUEST_TITLES = ["Mr", "Mrs", "Ms", "Miss", "Dr", "Mx"] as const;
export type GuestTitle = (typeof GUEST_TITLES)[number];

export interface BookingInput {
  room_id: number;
  check_in: string;
  check_out: string;
  guests: number;
  title: GuestTitle | "";
  first_name: string;
  last_name: string;
  email: string;
  phone: string;
  special_requests: string;
  arrival_time?: string;
  website: string;
}

export interface Booking {
  reference: string;
  status: BookingStatus;
  room: { id: number; name: string; slug: string; kind: RoomKind };
  check_in: string;
  check_out: string;
  nights: number;
  guests: number;
  title: string;
  first_name: string;
  last_name: string;
  email: string;
  phone: string;
  special_requests: string;
  arrival_time?: string;
  total_amount: number;
  price_breakdown: NightPrice[];
  payment_method: "reception";
  payment_status: "unpaid" | "paid";
  paid_at: string | null;
  created_at: string;
}

export interface AdminBooking extends Booking {
  id: number;
  source: string;
  admin_notes: string;
  /** Why it was cancelled or marked as a no-show. */
  status_note: string;
  /** A leaving time agreed with the guest ("15:00", a late check-out), or "" for the hotel's usual time. */
  departure_time: string;
  /** The numbered room given to the guest (in advance, or at check-in). */
  unit_id: number | null;
  unit_number: string | null;
  updated_at: string;
  allowed_statuses: BookingStatus[];
}

/** A numbered room offered for a booking: free for all its nights, or why not. */
export interface BookingRoomOption {
  id: number;
  number: string;
  floor: number;
  status: "available" | "occupied" | "cleaning" | "maintenance";
  notes: string;
  assigned: boolean;
  free: boolean;
  reason: string;
  maintenance_now: boolean;
  /** The guest staying in the room right now, if any. */
  now: BookingRoomNow | null;
  /** Other bookings that keep this room for coming dates (the first few), and how many there are. */
  reserved: BookingRoomReserved[];
  reserved_count: number;
}

export interface BookingRoomNow {
  stay_id: number;
  guest_name: string;
  phone: string;
  guests: number;
  checkin_at: string;
  expected_checkout: string;
  overdue: boolean;
  booking_reference: string | null;
  /** They leave on or before this booking's arrival day. */
  leaves_before: boolean;
}

export interface BookingRoomReserved {
  id: number;
  reference: string;
  guest_name: string;
  status: BookingStatus;
  check_in: string;
  check_out: string;
  arrival_time: string;
  departure_time: string;
  /** Its nights overlap this booking's nights. */
  clash: boolean;
}

export interface BookingRooms {
  booking_id: number;
  room_type: string;
  unit_id: number | null;
  can_assign: boolean;
  today: string;
  checkin_time: string;
  checkout_time: string;
  rooms: BookingRoomOption[];
}

/** The front desk's view of one booking: its stay (once checked in), the hotel's times, and everything done to it. */
export interface BookingDetail {
  id: number;
  arrival_time: string;
  departure_time: string;
  checkin_time: string;
  checkout_time: string;
  can_check_in: boolean;
  stay: {
    id: number;
    status: "in" | "out" | "cancelled";
    room_number: string;
    floor: number;
    checkin_at: string;
    expected_checkout: string;
    checkout_at: string | null;
    bill_no: string | null;
    guests: number;
    overdue: boolean;
    total: number;
    paid: number | null;
    due: number;
  } | null;
  history: BookingHistoryEntry[];
}

/** Price and availability of a booking's dates, from the front desk's quote. */
export interface BookingQuote {
  problem: string | null;
  available: boolean;
  rooms_left?: number;
  nights: { date: string; price: string; offer: string | null }[];
  total: number;
}

export interface BookingHistoryEntry {
  id: number;
  at: string;
  who: string;
  role: string;
  action: string;
  summary: string;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface BookingPage extends Page<AdminBooking> {
  status_counts: Record<BookingStatus, number>;
}

export interface SeasonalRate {
  id: number;
  room_id: number;
  room_name: string;
  name: string;
  start_date: string;
  end_date: string;
  price_per_night: number;
  created_at: string;
}

export interface SeasonalRateInput {
  room_id: number;
  name: string;
  start_date: string;
  end_date: string;
  price_per_night: number;
}

export type GalleryCategory = "hotel" | "restaurant" | "rooms";

export interface GalleryPhoto {
  id: number;
  caption: string;
  category: GalleryCategory;
  width: number;
  height: number;
  sort_order: number;
  created_at: string;
  url: string;
  thumb_url: string;
}

export interface PublicPhoto {
  key: string;
  url: string;
  thumb_url: string;
  caption: string;
  category: GalleryCategory;
  width: number;
  height: number;
  room_slug: string | null;
}

export interface Admin {
  id: number;
  email: string;
  full_name: string;
  role: "admin" | "staff";
  user_type: UserType;
  /** Every part this person may open (all of them for an owner) */
  permissions: string[];
  last_login_at: string | null;
}

export type UserType = "owner" | "manager" | "reception" | "waiter" | "kitchen" | "store";

export interface StaffMember {
  id: number;
  email: string;
  full_name: string;
  role: "admin" | "staff";
  user_type: UserType;
  permissions: string[];
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface SessionResponse {
  expires_at: string;
  admin: Admin;
}

export interface AuditEntry {
  id: number;
  created_at: string;
  actor_id: number | null;
  actor_email: string;
  actor_name: string;
  actor_role: "admin" | "staff" | "guest" | "system";
  action: string;
  summary: string;
  target_type: string;
  target_id: string;
  details: Record<string, unknown> | null;
  ip: string;
}

export interface Summary {
  today: string;
  arrivals_today: number;
  departures_today: number;
  in_house: number;
  pending: number;
  bookings_this_month: number;
  bookings_last_month: number;
  revenue_this_month: number;
  revenue_last_month: number;
  occupancy_next_30: number;
  rooms_total: number;
  upcoming_arrivals: AdminBooking[];
  recent_bookings: AdminBooking[];
}

export interface Point {
  key: string;
  label: string;
  value: number;
}

export interface Charts {
  range: "30d" | "12m";
  bookings_over_time: Point[];
  revenue_over_time: Point[];
  by_room: Point[];
  by_status: Point[];
  occupancy_next_30: Point[];
}

export interface MenuItem {
  id: number;
  category_id: number;
  name: string;
  description: string;
  price: number;
  image_url: string | null;
  thumb_url: string | null;
  is_available: boolean;
  sort_order: number;
  name_ne: string;
}

/** One stock item a dish takes per portion sold (the till's menu). */
export interface StockUseLine {
  inv_item_id: number;
  qty: number;
  name: string;
  unit: string;
  stock: number;
  cost: number;
  active: boolean;
}

/** What one portion of a dish takes from stock; portions_left is null when the dish takes nothing. */
export interface DishStock {
  id: number;
  name: string;
  price: number;
  recipe: StockUseLine[];
  portions_left: number | null;
  stock_cost: number;
  cost_known: boolean;
}

export interface DishStockSection {
  id: number;
  items: DishStock[];
}

/** A stock item (Stock → Items on the front desk). */
export interface StockItem {
  id: number;
  name: string;
  category: string;
  unit: string;
  stock: number;
  cost: number;
  reorder_level: number;
  active: boolean;
}

export interface StockMeta {
  categories: { id: number; name: string }[];
  units: { id: number; name: string }[];
}

export interface MenuCategory {
  id: number;
  title: string;
  note: string;
  sort_order: number;
  items: MenuItem[];
}

// ----- Biometric devices -----

export interface BiometricDevice {
  id: number;
  name: string;
  /** pull: the website connects to the device. push: the device connects to the website (ADMS / Cloud Server). */
  mode: "pull" | "push";
  ip_address: string | null;
  port: number;
  serial_number: string | null;
  location: string;
  is_active: boolean;
  status: "unknown" | "online" | "offline";
  last_seen_at: string | null;
  last_sync_at: string | null;
  last_error: string;
  user_count: number;
  /** push devices: changes waiting for the device to pick them up */
  pending_commands: number;
}

export interface BiometricUser {
  id: number;
  device_id: number;
  device_name: string;
  device_uid: number;
  name: string;
  on_device: boolean;
  created_at: string;
}

export interface BiometricAttendance {
  id: number;
  user_id: number;
  user_name: string;
  device_id: number;
  device_name: string;
  /** the day the shift started (a night shift ends the next morning) */
  day: string;
  check_in: string;
  check_out: string | null;
  hours: number | null;
  status: "complete" | "working" | "missed_checkout";
  /** device, or manual when an admin added one of its scans */
  source: string;
}

export interface BiometricScan {
  id: number;
  user_id: number;
  at: string;
  source: "device" | "manual";
  ignored: boolean;
}

export interface BiometricPage<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface BiometricCheck {
  ok: boolean;
  detail: string;
  device: BiometricDevice;
}

export interface BiometricSyncResult {
  users_from_device: number;
  users_sent_to_device: number;
  attendance_added: number;
  device: BiometricDevice;
}

export interface PermissionGroup {
  group: string;
  items: { key: string; label: string; hint: string }[];
}

export interface StaffOptions {
  groups: PermissionGroup[];
  types: { key: UserType; label: string; access: string; permissions: string[] }[];
  can_grant: string[];
  can_add_owner: boolean;
}

/** A booking that came in from the website (what the "new booking" pop-up shows) */
export interface NewBookingAlert {
  id: number;
  reference: string;
  guest_name: string;
  room_name: string;
  check_in: string;
  check_out: string;
  nights: number;
  guests: number;
  total_amount: number;
  created_at: string;
}

export interface BookingAlerts {
  /** Website bookings still waiting for a yes or no */
  pending: number;
  /** The newest website booking (0 when there is none) */
  latest_id: number;
  new: NewBookingAlert[];
  new_count: number;
}
