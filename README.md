# ForthPOS demo

A complete sample hotel to show ForthPOS to customers: hotel website, online booking, front desk, restaurant billing,
kitchen, stock, payroll and reports. The hotel, people, guests and bills are all made up.

## Start it on a computer

| | |
|---|---|
| **Windows** | Install Python 3.12 or newer from python.org, then double-click `run-demo.bat` |
| **Linux / Mac** | `./run-demo.sh` |

The first start needs internet and a few minutes. Then open **http://localhost:8090**

## Logins

The password for everyone is **ForthPOS-2026**

| Who | Address | Email | Shows |
|---|---|---|---|
| Owner | `/admin` | admin@forthpos.demo | everything |
| Manager | `/staff` | manager@forthpos.demo | everything except settings |
| Reception | `/staff` | reception@forthpos.demo | bookings, check in and out, room bills |
| Waiter | `/staff` | waiter@forthpos.demo | tables, orders, bills |
| Kitchen | `/staff` | kitchen@forthpos.demo | kitchen tickets |
| Store keeper | `/staff` | store@forthpos.demo | stock and purchases |

## A good order to show it (10 minutes)

1. **Website**: choose dates and book a room, as a guest.
2. **Reception**: the booking pops up. Choose a room and confirm it. Check a guest in.
3. **Waiter**: tap a free table, add dishes, send them to the kitchen.
4. **Kitchen** (second window or phone): the ticket appears. Start cooking, then ready.
5. **Waiter**: take the payment and print the bill, or put it on the guest's room.
6. **Owner**: approve the bill cancellation that is waiting, then open Dashboard, Reports, Stock and Payroll.

The owner and one staff login can be open in the same browser. For more, use a private window or a phone.

## Good to know

- **Fresh every day.** The first start of a new day makes a new sample hotel, so the dates are always right. Changes from the day before are removed.
  Start with `--keep` to keep them, or with `--fresh` to start again at any time.
- **Phones on the same Wi-Fi:** start with `--host 0.0.0.0`, then open `http://<this computer's IP>:8090` on the phone.
- The data is only in `backend/demo-data`. The demo never opens another database.

## Put it online

On an Ubuntu server (2 GB memory or more; best not the server of a real hotel). First add a DNS **A record** for the demo address that points to the server's IP.

    cd deploy
    sudo ./deploy.sh demo.forthzen.com you@example.com

It prints the address and a new random password (kept in `/etc/forthpos-demo.env`). Every night at 03:30 Nepal time the sample hotel starts fresh.

## The code

- `backend/`: Python, FastAPI. `app/demo.py` makes the sample hotel. Tests: `cd backend && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest -q`
- `frontend/`: React, TypeScript. `frontend/dist` is the built website that the demo uses. After changing the frontend, build it again (Node 20 or newer):

      cd frontend
      npx --yes npm@11 ci
      npm run build

- Name, address and phone on the website: `frontend/src/config/site.ts`. Logo: `frontend/src/components/Logo.tsx`. Colours: the top of `frontend/src/styles/global.css`.
