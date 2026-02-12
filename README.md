# Tick Data Collector (Angel One SmartAPI → Postgres)

This project connects to **Angel One SmartAPI** via WebSocket, subscribes to one or more instrument tokens, and inserts OHLC-style tick fields into a **PostgreSQL** table.

The main script is `tickData.py`.

## Prerequisites

- Python 3.x
- A working PostgreSQL instance (local or remote)
- Angel One SmartAPI credentials:
  - `CLIENT_ID`
  - `PASSWORD`
  - `API_KEY`
  - `QR_TOKEN` (TOTP secret used to generate the login code)

## Project setup

From the project directory:

```bash
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirement.txt
```

## Environment variables (`.env`)

`tickData.py` uses `python-dotenv` and reads configuration from a local `.env` file in the project root.

Create or edit `.env` with the following keys:

```env
# Angel One SmartAPI
CLIENT_ID=your_client_id
PASSWORD=your_password
API_KEY=your_api_key
QR_TOKEN=your_totp_secret

# Postgres
DB_HOST=localhost
DB_NAME=market_data
DB_USER=postgres
DB_PASSWORD=your_db_password
```

Notes:

- **Do not commit** `.env` (it contains secrets). This repo already ignores it via `.gitignore`.
- If you already have `OpenAPIScripMaster.json` in the folder, it will be reused. Otherwise the script will download it on first run and cache it locally.

## Database setup (Postgres)

Create the database (example):

```bash
createdb market_data
```

Create the table used by the script (`tick_data`):

```sql
CREATE TABLE IF NOT EXISTS tick_data (
  time   TIMESTAMPTZ NOT NULL,
  symbol TEXT        NOT NULL,
  open   DOUBLE PRECISION NOT NULL,
  high   DOUBLE PRECISION NOT NULL,
  low    DOUBLE PRECISION NOT NULL,
  close  DOUBLE PRECISION NOT NULL
);

CREATE INDEX IF NOT EXISTS tick_data_time_idx ON tick_data(time);
CREATE INDEX IF NOT EXISTS tick_data_symbol_time_idx ON tick_data(symbol, time);
```

The script expects the credentials in `.env` to have permission to connect and insert into this table.

## Configure which instrument(s) to subscribe to

In `tickData.py`, edit `token_list`:

- `exchangeType` controls the exchange segment (e.g., `1` = NSE cash).
- `tokens` is a list of instrument token strings.

Example (already in the script):

```python
token_list = [
    {"exchangeType": 1, "tokens": ["2885"]}  # RELIANCE (example)
]
```

## Run

```bash
source venv/bin/activate
python tickData.py
```

You should see logs indicating:

- session creation
- websocket connection open
- incoming messages
- successful inserts into `tick_data`

Stop with `Ctrl+C`.

## Troubleshooting

- **Login/TOTP errors**: verify `CLIENT_ID`, `PASSWORD`, `API_KEY`, and `QR_TOKEN` are correct.
- **DB insert failures**: confirm Postgres is reachable and the `tick_data` table exists, and that the user has INSERT privileges.
- **Instrument master download**: the script downloads from `https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json` if the local cache file is missing.

