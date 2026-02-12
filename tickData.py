from pathlib import Path
from logzero import logger
from dotenv import load_dotenv
from SmartApi import SmartConnect
from datetime import datetime, timezone
import os, json, pyotp, psycopg2, requests
from SmartApi.smartWebSocketV2 import SmartWebSocketV2

load_dotenv()

CLIENT_ID = os.getenv("CLIENT_ID")
PASSWORD = os.getenv("PASSWORD")
API_KEY = os.getenv("API_KEY")
QR_TOKEN = os.getenv("QR_TOKEN")
DB_HOST = os.getenv("DB_HOST")
DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")


smartApi =  SmartConnect(API_KEY)
TOTP = pyotp.TOTP(QR_TOKEN).now()
data = smartApi.generateSession(CLIENT_ID, PASSWORD, TOTP)

AUTH_TOKEN = data["data"]["jwtToken"]
FEED_TOKEN = smartApi.getfeedToken()
correlation_id = "abc123"
mode = 2

token_list = [
    {
        "exchangeType": 1,   # NSE Cash Market
        "tokens": ["2885"]   # RELIANCE
    }
]

EXCHANGE_TYPE_TO_SEGMENT = {
    1: "NSE",
    2: "NFO",
    3: "BSE",
    4: "BFO",
    5: "MCX",
}

INSTRUMENT_MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
INSTRUMENT_MASTER_CACHE = Path(__file__).with_name("OpenAPIScripMaster.json")

_instrument_map_by_seg_token = None
_instrument_map_by_token = None


def _load_instrument_maps():
    global _instrument_map_by_seg_token, _instrument_map_by_token
    if _instrument_map_by_seg_token is not None and _instrument_map_by_token is not None:
        return

    if not INSTRUMENT_MASTER_CACHE.exists():
        r = requests.get(INSTRUMENT_MASTER_URL, timeout=60)
        r.raise_for_status()
        INSTRUMENT_MASTER_CACHE.write_bytes(r.content)

    instruments = json.loads(INSTRUMENT_MASTER_CACHE.read_text(encoding="utf-8"))
    by_seg_token = {}
    by_token = {}
    for row in instruments:
        token = str(row.get("token", "")).strip()
        exch_seg = str(row.get("exch_seg", "")).strip().upper()
        symbol = str(row.get("symbol", "")).strip()
        if not token or not symbol:
            continue
        by_token.setdefault(token, symbol)
        if exch_seg:
            by_seg_token.setdefault((exch_seg, token), symbol)

    _instrument_map_by_seg_token = by_seg_token
    _instrument_map_by_token = by_token


def symbol_from_token(exchange_type: int, token: str) -> str:
    _load_instrument_maps()
    exch_seg = EXCHANGE_TYPE_TO_SEGMENT.get(exchange_type)
    if exch_seg:
        sym = _instrument_map_by_seg_token.get((exch_seg, token))
        if sym:
            return sym
    return _instrument_map_by_token.get(token, token)


def to_utc_datetime_from_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc)


conn = psycopg2.connect(
    host=DB_HOST,
    database=DB_NAME,
    user=DB_USER,
    password=DB_PASSWORD,
)
conn.autocommit = True
cursor = conn.cursor()


sws = SmartWebSocketV2(AUTH_TOKEN, API_KEY, CLIENT_ID, FEED_TOKEN)

def on_data(wsapp, message):
    if not isinstance(message, dict):
        try:
            message = json.loads(message)
        except Exception:
            logger.error("Unexpected message format: %r", message)
            return

    token = str(message.get("token", "")).strip()
    exchange_type = int(message.get("exchange_type") or message.get("exchangeType") or 0)
    if not token or not exchange_type:
        return

    o = message.get("open_price_of_the_day")
    h = message.get("high_price_of_the_day")
    l = message.get("low_price_of_the_day")
    c = message.get("closed_price")

    if c is None:
        c = message.get("last_traded_price")

    if o is None or h is None or l is None or c is None:
        return

    open_px = float(o) / 100
    high_px = float(h) / 100
    low_px = float(l) / 100
    close_px = float(c) / 100

    ts_ms = message.get("exchange_timestamp") or message.get("last_traded_timestamp")
    ts = to_utc_datetime_from_ms(int(ts_ms)) if ts_ms else datetime.now(timezone.utc)

    symbol = symbol_from_token(exchange_type, token)

    try:
        cursor.execute(
            f"INSERT INTO tick_data (time, symbol, open, high, low, close) VALUES (%s, %s, %s, %s, %s, %s)",
            (ts, symbol, open_px, high_px, low_px, close_px),
        )
        logger.info(
            "Inserted OHLC: %s %s O=%.2f H=%.2f L=%.2f C=%.2f",
            ts.isoformat(),
            symbol,
            open_px,
            high_px,
            low_px,
            close_px,
        )
    except Exception as e:
        logger.error("DB insert failed: %s", e)

def on_open(wsapp):
    logger.info("on open")
    sws.subscribe(correlation_id, mode, token_list)


def on_error(wsapp, error):
    logger.error(error)


def on_close(wsapp):
    logger.info("Close")



def close_connection():
    sws.close_connection()


sws.on_open = on_open
sws.on_data = on_data
sws.on_error = on_error
sws.on_close = on_close

try:
    sws.connect()
except KeyboardInterrupt:
    close_connection()