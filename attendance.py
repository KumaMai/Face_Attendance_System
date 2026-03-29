"""
attendance.py
จัดการข้อมูลการเข้าร่วมกิจกรรม: บันทึก, ตรวจสอบ, ออกรายงาน
"""

import json
import csv
from datetime import datetime, timedelta
from pathlib import Path

REPORTS_DIR = Path(__file__).parent / "reports"

ACTIVITY_TYPES = [
    "กิจกรรมบังคับ",
    "กิจกรรมบังคับเลือก",
    "กิจกรรมด้านพัฒนาคุณธรรม จริยธรรม",
    "กิจกรรมด้านพัฒนาทักษะทางวิชาการและวิชาชีพ",
    "กิจกรรมด้านพัฒนาบุคลิกภาพ",
    "กิจกรรมด้านพัฒนาสุขภาพ",
    "กิจกรรมด้านทำนุบำรุงส่งเสริมศิลปวัฒนธรรมและสิ่งแวดล้อม",
]


class AttendanceManager:
    def __init__(self, event_name: str = "กิจกรรม"):
        now = datetime.now()
        self.event_name     = event_name
        self.event_code     = ""
        self.activity_type  = ACTIVITY_TYPES[0]
        self.event_date     = now.strftime("%d/%m/%Y")
        self.time_start     = now.strftime("%H:%M")
        self.time_end       = (now + timedelta(hours=3)).strftime("%H:%M")
        self.session_id     = now.strftime("%Y%m%d_%H%M%S")
        self._records: dict[str, dict] = {}
        REPORTS_DIR.mkdir(exist_ok=True)

    # ------------------------------------------------------------------ #
    def mark(self, name: str, confidence: float) -> bool:
        if name in self._records:
            return False
        self._records[name] = {
            "name":       name,
            "time":       datetime.now().strftime("%H:%M:%S"),
            "date":       datetime.now().strftime("%d/%m/%Y"),
            "confidence": round(confidence * 100, 1),
        }
        return True

    def is_checked_in(self, name: str) -> bool:
        return name in self._records

    def get_count(self) -> int:
        return len(self._records)

    def get_all(self) -> list[dict]:
        return sorted(self._records.values(), key=lambda r: r["time"])

    def get_names(self) -> list[str]:
        return list(self._records.keys())

    def reset(self):
        self._records.clear()
        self.session_id = datetime.now().strftime("%Y%m%d_%H%M%S")

    def get_event_info(self) -> dict:
        return {
            "event_name":    self.event_name,
            "event_code":    self.event_code,
            "activity_type": self.activity_type,
            "event_date":    self.event_date,
            "time_start":    self.time_start,
            "time_end":      self.time_end,
        }

    # ------------------------------------------------------------------ #
    #  ออกรายงาน
    # ------------------------------------------------------------------ #
    def _header_lines(self) -> list[str]:
        return [
            f"  ชื่อกิจกรรม    : {self.event_name}",
            f"  รหัสกิจกรรม   : {self.event_code or '-'}",
            f"  ประเภทกิจกรรม : {self.activity_type}",
            f"  วันที่         : {self.event_date}",
            f"  เวลา          : {self.time_start} – {self.time_end}",
        ]

    def export_csv(self) -> str:
        filename = REPORTS_DIR / f"attendance_{self.session_id}.csv"
        with open(filename, "w", newline="", encoding="utf-8-sig") as f:
            # header ข้อมูลกิจกรรม
            writer = csv.writer(f)
            for line in self._header_lines():
                writer.writerow([line])
            writer.writerow([])
            # ข้อมูลผู้เข้าร่วม
            dw = csv.DictWriter(f, fieldnames=["name", "date", "time", "confidence"])
            dw.writeheader()
            dw.writerows(self.get_all())
        return str(filename)

    def export_json(self) -> str:
        filename = REPORTS_DIR / f"attendance_{self.session_id}.json"
        payload = {
            **self.get_event_info(),
            "session_id": self.session_id,
            "exported":   datetime.now().isoformat(),
            "total":      self.get_count(),
            "records":    self.get_all(),
        }
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return str(filename)

    def export_txt(self) -> str:
        filename = REPORTS_DIR / f"attendance_{self.session_id}.txt"
        lines = [
            "=" * 54,
            *self._header_lines(),
            f"  ผู้เข้าร่วม    : {self.get_count()} คน",
            f"  ออกรายงาน    : {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}",
            "=" * 54,
            f"{'ลำดับ':<6} {'ชื่อ':<22} {'เวลา':<10} {'ความแน่ใจ'}",
            "-" * 54,
        ]
        for i, r in enumerate(self.get_all(), 1):
            lines.append(f"{i:<6} {r['name']:<22} {r['time']:<10} {r['confidence']}%")
        lines.append("=" * 54)
        with open(filename, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        return str(filename)