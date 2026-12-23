#!/usr/bin/env python3
"""Local site server for Aurora: static files, orders, demo payment, contact messages."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent
ORDERS_PATH = ROOT / "orders.json"
MESSAGES_PATH = ROOT / "messages.json"
HOST = "127.0.0.1"
PORT = 8765

CATALOG = {
    "espresso": {"title": "Эспрессо", "price": 180},
    "cappuccino": {"title": "Капучино", "price": 280},
    "flatwhite": {"title": "Флэт Уайт", "price": 300},
    "raf": {"title": "Раф с лавандой", "price": 340},
    "americano": {"title": "Американо", "price": 220},
    "iced": {"title": "Айс-латте", "price": 320},
    "croissant": {"title": "Круассан", "price": 220},
    "cheesecake": {"title": "Чизкейк", "price": 390},
}
PICKUP = {
    "center": "Центр — ул. Тверская, 15",
    "patriki": "Патриаршие — Большой Патриарший пер., 8",
    "sokol": "Сокол — Ленинградский пр-т, 75",
}
MIN_DELIVERY = 500
SUCCESS_CARD = "4242424242424242"
DECLINE_CARD = "4000000000000002"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path) -> list:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def save_json(path: Path, data: list) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


class AuroraHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, format, *args):
        print("[%s] %s" % (self.log_date_time_string(), format % args))

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError as exc:
            raise ValueError("Некорректный JSON") from exc
        if not isinstance(data, dict):
            raise ValueError("Ожидался объект JSON")
        return data

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/orders/"):
            order_id = unquote(parsed.path.split("/api/orders/", 1)[1]).strip("/")
            orders = load_json(ORDERS_PATH)
            order = next((item for item in orders if item.get("id") == order_id), None)
            if not order:
                self._send_json(404, {"error": "Заказ не найден"})
                return
            public = {key: order[key] for key in ("id", "status", "total", "items", "fulfillment", "createdAt")}
            self._send_json(200, public)
            return
        if parsed.path.startswith("/api/"):
            self._send_json(404, {"error": "Неизвестный метод"})
            return
        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
            return

        if parsed.path == "/api/messages":
            self._save_message(payload)
            return
        if parsed.path == "/api/orders":
            self._save_order(payload)
            return
        if parsed.path == "/api/pay":
            self._pay_order(payload)
            return
        self._send_json(404, {"error": "Неизвестный метод"})

    def _save_message(self, payload: dict) -> None:
        name = str(payload.get("name", "")).strip()
        contact = str(payload.get("contact", "")).strip()
        message = str(payload.get("message", "")).strip()
        if len(name) < 2 or len(contact) < 5 or len(message) < 8:
            self._send_json(400, {"error": "Проверьте поля формы"})
            return
        messages = load_json(MESSAGES_PATH)
        record = {
            "id": uuid.uuid4().hex[:10],
            "name": name,
            "contact": contact,
            "message": message,
            "createdAt": now_iso(),
        }
        messages.append(record)
        save_json(MESSAGES_PATH, messages)
        self._send_json(201, {"ok": True, "id": record["id"]})

    def _save_order(self, payload: dict) -> None:
        name = str(payload.get("name", "")).strip()
        phone = str(payload.get("phone", "")).strip()
        fulfillment = str(payload.get("fulfillment", "")).strip()
        address = str(payload.get("address", "")).strip()
        pickup = str(payload.get("pickup", "")).strip()
        comment = str(payload.get("comment", "")).strip()
        raw_items = payload.get("items") or []

        if len(name) < 2 or len(digits(phone)) < 10:
            self._send_json(400, {"error": "Укажите имя и телефон"})
            return
        if fulfillment not in {"delivery", "pickup"}:
            self._send_json(400, {"error": "Выберите доставку или самовывоз"})
            return
        if fulfillment == "delivery" and len(address) < 6:
            self._send_json(400, {"error": "Укажите адрес доставки"})
            return
        if fulfillment == "pickup" and pickup not in PICKUP:
            self._send_json(400, {"error": "Выберите точку самовывоза"})
            return
        if not isinstance(raw_items, list) or not raw_items:
            self._send_json(400, {"error": "Корзина пустая"})
            return

        items = []
        total = 0
        for raw in raw_items:
            item_id = str((raw or {}).get("id", ""))
            qty = int((raw or {}).get("qty") or 0)
            product = CATALOG.get(item_id)
            if not product or qty < 1:
                self._send_json(400, {"error": "В заказе есть неизвестная позиция"})
                return
            line = {
                "id": item_id,
                "title": product["title"],
                "price": product["price"],
                "qty": qty,
                "sum": product["price"] * qty,
            }
            items.append(line)
            total += line["sum"]

        if fulfillment == "delivery" and total < MIN_DELIVERY:
            self._send_json(400, {"error": "Для доставки минимальная сумма заказа — 500 ₽"})
            return

        orders = load_json(ORDERS_PATH)
        order = {
            "id": "AVR-" + uuid.uuid4().hex[:8].upper(),
            "status": "awaiting_payment",
            "name": name,
            "phone": phone,
            "fulfillment": fulfillment,
            "address": address if fulfillment == "delivery" else "",
            "pickup": pickup if fulfillment == "pickup" else "",
            "pickupLabel": PICKUP.get(pickup, "") if fulfillment == "pickup" else "",
            "comment": comment,
            "items": items,
            "total": total,
            "createdAt": now_iso(),
            "paidAt": None,
        }
        orders.append(order)
        save_json(ORDERS_PATH, orders)
        self._send_json(201, {"id": order["id"], "total": total, "status": order["status"]})

    def _pay_order(self, payload: dict) -> None:
        order_id = str(payload.get("orderId", "")).strip()
        card = digits(str(payload.get("cardNumber", "")))
        expiry = str(payload.get("expiry", "")).strip()
        cvc = digits(str(payload.get("cvc", "")))
        if len(card) != 16 or not re.fullmatch(r"(0[1-9]|1[0-2])/\d{2}", expiry) or len(cvc) != 3:
            self._send_json(400, {"error": "Проверьте данные карты"})
            return

        orders = load_json(ORDERS_PATH)
        order = next((item for item in orders if item.get("id") == order_id), None)
        if not order:
            self._send_json(404, {"error": "Заказ не найден"})
            return
        if order.get("status") == "paid":
            self._send_json(200, {"id": order["id"], "status": "paid", "total": order["total"]})
            return

        if card == DECLINE_CARD:
            order["status"] = "payment_failed"
            order["lastPaymentError"] = "declined"
            save_json(ORDERS_PATH, orders)
            self._send_json(402, {"error": "Банк отклонил карту. Попробуйте другую тестовую карту."})
            return
        if card != SUCCESS_CARD:
            order["status"] = "payment_failed"
            order["lastPaymentError"] = "unknown_card"
            save_json(ORDERS_PATH, orders)
            self._send_json(402, {"error": "Карта не принята. Используйте тестовую карту со страницы оплаты."})
            return

        order["status"] = "paid"
        order["paidAt"] = now_iso()
        order.pop("lastPaymentError", None)
        save_json(ORDERS_PATH, orders)
        self._send_json(200, {"id": order["id"], "status": "paid", "total": order["total"]})


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), AuroraHandler)
    print(f"Aurora server: http://{HOST}:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
