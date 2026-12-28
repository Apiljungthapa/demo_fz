"""Print a bill straight to a receipt printer (for example a ZYWELL 80mm thermal printer) installed in Windows.

The printer is added in Windows with its normal driver. This sends the bill to it as a plain text job (ESC/POS),
using only the Windows print service (winspool) through ctypes: no extra package is needed. It works when this
server runs on the Windows computer the printer is connected to (a USB, LAN or Bluetooth printer shared with that PC).
"""
import sys
import unicodedata

COLS = 42  # characters per line on an 80mm roll
_REPLACE = {"×": "x", "·": "-", "—": "-", "–": "-", "•": "-", "✓": "", "₹": "Rs", "‘": "'", "’": "'", "“": '"', "”": '"'}


class PrinterError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def supported() -> bool:
    return sys.platform == "win32"


def _winspool():
    if not supported():
        raise PrinterError("Direct printing needs the server to run on the Windows computer that has the printer. Use the browser print instead.", 501)
    import ctypes
    from ctypes import wintypes

    lib = ctypes.WinDLL("winspool.drv", use_last_error=True)
    lib.OpenPrinterW.argtypes = [wintypes.LPWSTR, ctypes.POINTER(wintypes.HANDLE), ctypes.c_void_p]
    lib.OpenPrinterW.restype = wintypes.BOOL
    lib.ClosePrinter.argtypes = [wintypes.HANDLE]
    lib.StartPagePrinter.argtypes = lib.EndPagePrinter.argtypes = lib.EndDocPrinter.argtypes = [wintypes.HANDLE]
    lib.StartDocPrinterW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p]
    lib.StartDocPrinterW.restype = wintypes.DWORD
    lib.WritePrinter.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    lib.WritePrinter.restype = wintypes.BOOL
    lib.GetDefaultPrinterW.argtypes = [wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    lib.GetDefaultPrinterW.restype = wintypes.BOOL
    lib.EnumPrintersW.argtypes = [wintypes.DWORD, wintypes.LPWSTR, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                  ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)]
    lib.EnumPrintersW.restype = wintypes.BOOL
    return lib, ctypes, wintypes


def default_printer() -> str:
    lib, ctypes, wintypes = _winspool()
    size = wintypes.DWORD(0)
    lib.GetDefaultPrinterW(None, ctypes.byref(size))
    if size.value == 0:
        return ""
    buf = ctypes.create_unicode_buffer(size.value)
    return buf.value if lib.GetDefaultPrinterW(buf, ctypes.byref(size)) else ""


def list_printers() -> list[str]:
    if not supported():
        return []
    lib, ctypes, wintypes = _winspool()

    class INFO4(ctypes.Structure):
        _fields_ = [("name", wintypes.LPWSTR), ("server", wintypes.LPWSTR), ("attributes", wintypes.DWORD)]

    flags = 2 | 4  # local printers and printers connected from the network
    need, count = wintypes.DWORD(0), wintypes.DWORD(0)
    lib.EnumPrintersW(flags, None, 4, None, 0, ctypes.byref(need), ctypes.byref(count))
    if need.value == 0:
        return []
    buf = ctypes.create_string_buffer(need.value)
    if not lib.EnumPrintersW(flags, None, 4, buf, need.value, ctypes.byref(need), ctypes.byref(count)):
        return []
    arr = ctypes.cast(buf, ctypes.POINTER(INFO4))
    return sorted(arr[i].name for i in range(count.value))


def to_text(lines: list[str]) -> bytes:
    """The printer's text mode has no Nepali letters, so only plain characters are printed."""
    out = []
    for raw in lines:
        s = "".join(_REPLACE.get(c, c) for c in raw)
        s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
        s = s.rstrip()
        if raw.strip() and not s.strip():
            continue  # a line that was only Nepali text
        out.append(s[:COLS])
    return "\n".join(out).encode("ascii")


def print_lines(lines: list[str], printer: str = "", copies: int = 1) -> str:
    """Send the lines to the printer; returns the printer's name."""
    lib, ctypes, wintypes = _winspool()
    name = (printer or "").strip() or default_printer()
    if not name:
        raise PrinterError("No receipt printer is set. Choose one in Settings, or set a default printer in Windows.")
    data = b"\x1b@" + to_text(lines) + b"\n\n\n\n\x1dV\x42\x00"  # reset, text, feed, cut

    class DOC(ctypes.Structure):
        _fields_ = [("name", wintypes.LPWSTR), ("output", wintypes.LPWSTR), ("datatype", wintypes.LPWSTR)]

    handle = wintypes.HANDLE()
    if not lib.OpenPrinterW(name, ctypes.byref(handle), None):
        raise PrinterError(f'Windows cannot find a printer named "{name}". Check the name in Settings.')
    try:
        for _ in range(max(1, min(copies, 5))):
            if not lib.StartDocPrinterW(handle, 1, ctypes.byref(DOC("Bill", None, "RAW"))):
                raise PrinterError(f'The printer "{name}" did not accept the job (is it on and connected?).')
            try:
                lib.StartPagePrinter(handle)
                written = wintypes.DWORD(0)
                if not lib.WritePrinter(handle, data, len(data), ctypes.byref(written)) or written.value != len(data):
                    raise PrinterError(f'Could not send the bill to "{name}". Check that it is on and has paper.')
                lib.EndPagePrinter(handle)
            finally:
                lib.EndDocPrinter(handle)
    finally:
        lib.ClosePrinter(handle)
    return name
