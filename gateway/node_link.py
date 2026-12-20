"""
node_link.py - doc, ghi serial voi Node A (dac ta 8.1). T08

Moi dong mot JSON. Dong khong bat dau bang '{' la log debug cua firmware -> ghi file, khong xu ly.
Gui lenh {"t":"cmd","id":n,"cmd":...} roi cho dong tra loi cung id: "ack" (lenh chap hanh),
"meas" (measure) hoac "data" (readNow). Tu ket noi lai khi rut/cam cap.
Cong: "COM5", "/dev/ttyACM0" hoac "socket://127.0.0.1:7700" (bo mo phong, chi de phat trien).
"""
from __future__ import annotations

import itertools
import json
import logging
import threading
import time

import serial

log = logging.getLogger("node_link")
REPLY_TYPES = ("ack", "meas", "data")


class NodeLink(threading.Thread):
    def __init__(self, port, baud=115200, on_message=None, on_log=None, on_state=None):
        super().__init__(daemon=True, name="node_link")
        self.port, self.baud = port, baud
        self.on_message = on_message or (lambda m: None)
        self.on_log = on_log or (lambda s: None)
        self.on_state = on_state or (lambda c: None)
        self.ser = None
        self.wlock = threading.Lock()
        self.pending = {}
        self.plock = threading.Lock()
        self.ids = itertools.count(1)
        self.stop_ev = threading.Event()
        self.connected = False
        self.last_rx = 0.0

    def _write(self, obj):
        if not self.connected or self.ser is None:
            raise ConnectionError("Node A chua ket noi")
        line = json.dumps(obj, separators=(",", ":")) + "\n"
        with self.wlock:
            self.ser.write(line.encode())
            self.ser.flush()

    def send(self, cmd, timeout=3.0, **params) -> dict:
        """Gui lenh, cho dong tra loi cung id. Nem TimeoutError / ConnectionError."""
        cid = next(self.ids)
        slot = {"ev": threading.Event(), "msg": None}
        with self.plock:
            self.pending[cid] = slot
        try:
            self._write({"t": "cmd", "id": cid, "cmd": cmd, **params})
            if not slot["ev"].wait(timeout):
                raise TimeoutError(f"Node A khong tra loi '{cmd}' sau {timeout} s")
            return slot["msg"]
        finally:
            with self.plock:
                self.pending.pop(cid, None)

    def send_state(self, **kw):
        """{"t":"state","fault":..,"busy":..} - khong cho tra loi."""
        try:
            self._write({"t": "state", **kw})
        except (ConnectionError, OSError) as e:
            log.warning("Khong gui duoc state: %s", e)

    def stop(self):
        self.stop_ev.set()
        if self.ser:
            try:
                self.ser.close()
            except Exception:
                pass

    def run(self):
        while not self.stop_ev.is_set():
            try:
                # USB CDC ESP32-S3: tat DTR/RTS TRUOC khi mo, neu khong board reset moi lan mo cong
                self.ser = serial.serial_for_url(self.port, baudrate=self.baud, timeout=0.2, do_not_open=True)
                try:
                    self.ser.dtr = False
                    self.ser.rts = False
                except Exception:   # socket:// (sim_node_a) khong co DTR/RTS
                    pass
                self.ser.open()
                self._set(True)
                log.info("Da mo %s", self.port)
                self._read_loop()
            except (serial.SerialException, OSError, AttributeError) as e:
                if self.stop_ev.is_set():
                    break
                if self.connected:
                    log.warning("Mat ket noi Node A: %s", e)
                self._set(False)
                time.sleep(2)
            finally:
                if self.ser:
                    try:
                        self.ser.close()
                    except Exception:
                        pass
                    self.ser = None

    def _set(self, c):
        if c != self.connected:
            self.connected = c
            try:
                self.on_state(c)
            except Exception:
                log.exception("on_state loi")

    def _read_loop(self):
        buf = b""
        while not self.stop_ev.is_set():
            chunk = self.ser.read(256)
            if not chunk:
                continue
            self.last_rx = time.time()
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                line = raw.decode("utf-8", errors="replace").strip()
                if line:
                    self._line(line)

    def _line(self, line):
        if not line.startswith("{"):
            self.on_log(line)
            return
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            self.on_log(line)
            return
        if msg.get("t") in REPLY_TYPES and "id" in msg:
            with self.plock:
                slot = self.pending.get(msg["id"])
            if slot:
                slot["msg"] = msg
                slot["ev"].set()
        try:
            self.on_message(msg)
        except Exception:
            log.exception("Xu ly ban tin loi: %s", line)
