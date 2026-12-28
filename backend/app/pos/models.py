"""The POS code's names for the shared tables (one set of tables for the whole application)."""
from app.models import *  # noqa: F401,F403
from app.models import AdminUser as User  # noqa: F401  (the login accounts; there is no second user table)
from app.models import MenuCategory as Category  # noqa: F401
from app.models import PosPayment as Payment  # noqa: F401
from app.models import PosSetting as Setting  # noqa: F401
from app.models import RoomUnit as Room  # noqa: F401
