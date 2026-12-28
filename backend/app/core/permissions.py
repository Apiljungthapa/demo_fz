"""What each login may open. One list of permissions (the ticks in "Add person"), and the account types that pre-tick them.

A permission is a plain word. The owner has all of them. Every other account has the ticked ones, stored on the account,
so the owner can tick or untick any part for any person, whatever their type.
"""

# (group, [(key, label, what it opens)])
PERMISSION_GROUPS: list[tuple[str, list[tuple[str, str, str]]]] = [
    ("Overview", [
        ("dashboard", "Dashboard", "The numbers for today and the last days."),
        ("reports", "Reports", "Sales, stock, occupancy and bookings reports."),
    ]),
    ("Daily work", [
        ("bookings", "Bookings", "See, approve, reject and settle website bookings."),
        ("frontdesk", "Front desk", "Check guests in and out, room bills, housekeeping."),
        ("pos", "Restaurant till", "Take orders at the tables and print bills."),
        ("cancelbills", "Cancel bills", "Cancel any bill at once, and approve or reject the requests of others. Without it, people can only ask. Only an owner can give this."),
        ("kitchen", "Kitchen", "Kitchen order tickets (KOT): what to cook, and marking it ready."),
        ("stock", "Stock", "Store items, purchases, waste and counts."),
    ]),
    ("Hotel", [
        ("rooms", "Room types", "Room types (Single, Double, Suite…), how many of each, photos and descriptions on the website."),
        ("prices", "Prices", "Room prices and seasonal prices."),
        ("gallery", "Gallery", "Photos shown on the website."),
    ]),
    ("Restaurant", [
        ("menu", "Menu", "Menu sections, dishes and prices on the website."),
    ]),
    ("People", [
        ("staff", "Staff", "Add people and choose what they can open."),
        ("payroll", "Payroll", "Employees, attendance and salaries."),
        ("biometric", "Biometric", "Fingerprint devices and their users."),
    ]),
    ("System", [
        ("settings", "Settings", "Business and tax details, numbered rooms and tables."),
        ("activity", "Activity log", "Who changed what, and when."),
        ("account", "Account", "Their own name and password."),
    ]),
]

ALL_PERMISSIONS: list[str] = [key for _, items in PERMISSION_GROUPS for key, _, _ in items]

# Only an owner gives or takes these, and no account type has them ticked beforehand.
OWNER_GIVES = frozenset({"cancelbills"})

# type -> (label, who it is for, ticked by default)
USER_TYPES: dict[str, dict] = {
    "owner": {
        "label": "Owner",
        "access": "Everything, including staff accounts, Settings, payroll, reports, dashboard, POS, Rooms, and Stock",
        "permissions": list(ALL_PERMISSIONS),
    },
    "manager": {
        "label": "Manager",
        "access": "Everything except Settings (Business & tax, Rooms & tables) and cancelling bills",
        "permissions": [p for p in ALL_PERMISSIONS if p != "settings" and p not in OWNER_GIVES],
    },
    "reception": {
        "label": "Reception",
        "access": "Rooms (front desk and bookings) and Restaurant/POS",
        "permissions": ["bookings", "frontdesk", "pos", "account"],
    },
    "waiter": {
        "label": "Waiter",
        "access": "Restaurant/POS screen",
        "permissions": ["pos", "account"],
    },
    "kitchen": {
        "label": "Kitchen",
        "access": "Kitchen screen (order tickets) only",
        "permissions": ["kitchen", "account"],
    },
    "store": {
        "label": "Store keeper",
        "access": "Stock/Inventory only",
        "permissions": ["stock", "account"],
    },
}

# Accounts made before types existed had no list: they keep exactly what staff always had.
LEGACY_STAFF_PERMISSIONS = ["dashboard", "reports", "bookings", "frontdesk", "pos", "stock", "account"]

# The permission -> the module names the restaurant/hotel code checks (app/pos/core.py need()).
MODULE_OF = {"dashboard": "dashboard", "reports": "reports", "bookings": "bookings", "frontdesk": "rooms", "pos": "pos", "cancelbills": "cancelbills", "kitchen": "kitchen",
             "stock": "inventory", "payroll": "payroll", "settings": "settings",
             # whoever edits the menu also says what each dish takes from stock (and may add the stock item for it)
             "menu": "menu"}


def clean_permissions(values: list[str]) -> list[str]:
    """Only known permissions, once each, in the order of the list on screen."""
    chosen = set(values)
    return [p for p in ALL_PERMISSIONS if p in chosen]
