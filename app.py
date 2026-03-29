"""
app.py
ระบบตรวจสอบใบหน้าผู้เข้าร่วมกิจกรรม — UI หลัก
  ✦ Dashboard: จำนวนเข้าร่วม / ทั้งหมด
  ✦ Camera feed พร้อม real-time recognition
  ✦ รายชื่อผู้เข้าร่วม live
  ✦ ออกรายงาน CSV / TXT / JSON
"""

import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time
import cv2
from PIL import Image, ImageTk
from datetime import datetime

from face_engine import FaceEngine
from attendance import AttendanceManager, ACTIVITY_TYPES
from train import TrainApp


# ─────────────────────────── สี / ฟ้อนต์ ────────────────────────────── #
BG      = "#0b0e18"
CARD    = "#131724"
CARD2   = "#1c2235"
BORDER  = "#2a3050"
BLUE    = "#4f8ef7"
GREEN   = "#22c55e"
YELLOW  = "#f59e0b"
RED     = "#ef4444"
PURPLE  = "#a855f7"
TEXT    = "#e2e8f0"
MUTED   = "#64748b"
WHITE   = "#ffffff"
FONT_H  = ("Segoe UI", 13, "bold")
FONT_N  = ("Segoe UI", 10)
FONT_S  = ("Segoe UI", 9)
FONT_M  = ("Segoe UI", 11)


class AttendanceApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Face Attendance System")
        self.geometry("1100x680")
        self.minsize(1050, 640)
        self.configure(bg=BG)

        self.engine     = FaceEngine()
        self.attendance = AttendanceManager("กิจกรรม")
        self._cap       = None
        self._running   = False
        self._after_id  = None
        self._last_results = []
        self._cooldown: dict[str, float] = {}   # name → last mark time

        self._build_ui()
        self._refresh_stats()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ================================================================== #
    #  UI Builder
    # ================================================================== #
    def _build_ui(self):
        # ── Top bar ──────────────────────────────────────────────────── #
        topbar = tk.Frame(self, bg=CARD, height=56)
        topbar.pack(fill="x")
        topbar.pack_propagate(False)

        tk.Label(topbar, text="◈  Face Attendance",
                 font=("Segoe UI", 14, "bold"), bg=CARD, fg=WHITE
                 ).pack(side="left", padx=20)

        self.event_label = tk.Label(topbar, text="กิจกรรม",
                                     font=("Segoe UI", 10), bg=CARD, fg=MUTED)
        self.event_label.pack(side="left", padx=4)

        # ปุ่มขวา
        for txt, cmd, col in [
            ("⚙  ตั้งค่ากิจกรรม", self._set_event,    CARD2),
            ("🎓 ลงทะเบียนใบหน้า", self._open_train,  CARD2),
            ("📄 ออกรายงาน",       self._export_menu, BLUE),
            ("🔄 รีเซ็ต",          self._reset_session, CARD2),
        ]:
            tk.Button(topbar, text=txt, command=cmd,
                      bg=col, fg=TEXT, font=FONT_S,
                      relief="flat", padx=12, pady=0,
                      cursor="hand2").pack(side="right", padx=4, pady=10)

        # ── Main body ─────────────────────────────────────────────────  #
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=12)

        # ── ซ้าย: กล้อง — ใช้ grid ให้กล้องยืดเต็ม ปุ่มติดล่างเสมอ ──── #
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        left.rowconfigure(0, weight=0)   # stat cards — คงที่
        left.rowconfigure(1, weight=1)   # กล้อง — ยืด
        left.rowconfigure(2, weight=0)   # ปุ่ม — คงที่
        left.columnconfigure(0, weight=1)

        # stat cards — row 0
        stat_row = tk.Frame(left, bg=BG)
        stat_row.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.stat_cards = {}
        for key, label, color in [
            ("registered", "ลงทะเบียนแล้ว", BLUE),
            ("present",    "เข้าร่วมแล้ว",   GREEN),
            ("absent",     "ยังไม่เข้า",     YELLOW),
            ("rate",       "อัตราเข้าร่วม",  PURPLE),
        ]:
            c = self._make_stat_card(stat_row, label, "0", color)
            c.pack(side="left", fill="x", expand=True, padx=4)
            self.stat_cards[key] = c

        # กล้อง — row 1 ยืดเต็มพื้นที่ที่เหลือ
        self.cam_label = tk.Label(left, bg="#000000",
                                   text="⏸  กดปุ่ม 'เปิดกล้อง' เพื่อเริ่ม",
                                   fg=MUTED, font=("Segoe UI", 12))
        self.cam_label.grid(row=1, column=0, sticky="nsew", pady=(0, 6))

        # ปุ่ม — row 2 ติดล่างเสมอ
        ctrl = tk.Frame(left, bg=BG)
        ctrl.grid(row=2, column=0, sticky="ew", pady=(0, 4))

        self.btn_cam = tk.Button(ctrl, text="📷  เปิดกล้อง",
                                  command=self._toggle_camera,
                                  bg=GREEN, fg=WHITE, font=FONT_H,
                                  relief="flat", padx=20, pady=8,
                                  cursor="hand2")
        self.btn_cam.pack(side="left")

        self.status_label = tk.Label(ctrl, text="พร้อมใช้งาน",
                                      bg=BG, fg=MUTED, font=FONT_S)
        self.status_label.pack(side="left", padx=12)

        self.time_label = tk.Label(ctrl, text="",
                                    bg=BG, fg=MUTED, font=FONT_S)
        self.time_label.pack(side="right")
        self._update_clock()

        # ── ขวา: รายชื่อ + log ────────────────────────────────────────  #
        right = tk.Frame(body, bg=BG, width=300)
        right.pack(side="right", fill="y", padx=(14, 0))
        right.pack_propagate(False)

        tk.Label(right, text="ผู้เข้าร่วม", font=FONT_H,
                 bg=BG, fg=TEXT).pack(anchor="w", pady=(0, 6))

        # search
        search_frame = tk.Frame(right, bg=CARD2)
        search_frame.pack(fill="x", pady=(0, 6))
        tk.Label(search_frame, text="🔍", bg=CARD2, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side="left", padx=6)
        self.search_var = tk.StringVar()
        self.search_var.trace("w", lambda *a: self._filter_list())
        tk.Entry(search_frame, textvariable=self.search_var,
                 bg=CARD2, fg=TEXT, insertbackground=TEXT,
                 font=FONT_N, relief="flat", bd=0).pack(
            side="left", fill="x", expand=True, ipady=6)

        # list
        list_frame = tk.Frame(right, bg=CARD)
        list_frame.pack(fill="both", expand=True)

        sb = tk.Scrollbar(list_frame, bg=BG)
        sb.pack(side="right", fill="y")

        self.attend_list = tk.Listbox(list_frame, bg=CARD, fg=TEXT,
                                       font=("Segoe UI", 10),
                                       selectbackground=BLUE,
                                       activestyle="none",
                                       relief="flat", bd=0,
                                       yscrollcommand=sb.set)
        self.attend_list.pack(fill="both", expand=True, padx=4, pady=4)
        sb.config(command=self.attend_list.yview)

        # live log
        tk.Label(right, text="บันทึกล่าสุด", font=FONT_S,
                 bg=BG, fg=MUTED).pack(anchor="w", pady=(10, 2))

        self.log_box = tk.Text(right, height=7, bg=CARD, fg=TEXT,
                                font=("Consolas", 8), relief="flat",
                                state="disabled", wrap="word")
        self.log_box.pack(fill="x")

    def _make_stat_card(self, parent, label: str, value: str, color: str):
        card = tk.Frame(parent, bg=CARD, padx=14, pady=10)
        top  = tk.Frame(card, bg=CARD)
        top.pack(fill="x")
        indicator = tk.Frame(top, bg=color, width=3)
        indicator.pack(side="left", fill="y", padx=(0, 8))
        val_label = tk.Label(top, text=value, font=("Segoe UI", 22, "bold"),
                              bg=CARD, fg=color)
        val_label.pack(side="left")
        tk.Label(card, text=label, font=FONT_S, bg=CARD, fg=MUTED).pack(anchor="w")
        card._val_label = val_label
        card._color     = color
        return card

    def _set_card_value(self, key: str, value: str):
        card = self.stat_cards[key]
        card._val_label.config(text=value)

    # ================================================================== #
    #  Clock
    # ================================================================== #
    def _update_clock(self):
        self.time_label.config(text=datetime.now().strftime("%a %d %b %Y  %H:%M:%S"))
        self.after(1000, self._update_clock)

    # ================================================================== #
    #  กล้อง
    # ================================================================== #
    def _toggle_camera(self):
        if self._running:
            self._stop_camera()
        else:
            self._start_camera()

    def _start_camera(self):
        self._cap = cv2.VideoCapture(0)
        if not self._cap.isOpened():
            messagebox.showerror("ข้อผิดพลาด", "ไม่พบกล้อง")
            return
        self._running = True
        self.btn_cam.config(text="⏹  ปิดกล้อง", bg=RED,
                             activebackground="#cc2222", activeforeground=WHITE)
        self.status_label.config(text="● กำลังทำงาน", fg=GREEN)
        self._process_frame()

    def _stop_camera(self):
        self._running = False
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None
        if self._cap:
            self._cap.release()
            self._cap = None
        self.btn_cam.config(text="📷  เปิดกล้อง", bg=GREEN,
                             activebackground="#16a34a", activeforeground=WHITE)
        self.status_label.config(text="หยุดทำงาน", fg=MUTED)
        self.cam_label.config(image="",
                               text="⏸  กดปุ่ม 'เปิดกล้อง' เพื่อเริ่ม",
                               fg=MUTED)
        self.cam_label.image = None

    def _process_frame(self):
        if not self._running:
            return
        ret, frame = self._cap.read()
        if ret:
            frame = cv2.flip(frame, 1)

            results = self.engine.recognize(frame)
            self._last_results = results

            # mark attendance
            for r in results:
                if r["is_known"]:
                    name = r["name"]
                    now  = time.time()
                    last = self._cooldown.get(name, 0)
                    if now - last > 3:
                        if self.attendance.mark(name, r["confidence"]):
                            self._cooldown[name] = now
                            self.after(0, lambda n=name, c=r["confidence"]:
                                       self._on_new_checkin(n, c))
                        else:
                            self._cooldown[name] = now

            # วาดผล + resize ตามขนาด widget จริง (ยืดตามหน้าต่าง)
            annotated = self.engine.draw_results(frame, results)
            w = max(self.cam_label.winfo_width(),  100)
            h = max(self.cam_label.winfo_height(), 100)
            # keep aspect ratio
            fh, fw = annotated.shape[:2]
            scale  = min(w / fw, h / fh)
            nw, nh = int(fw * scale), int(fh * scale)
            rgb   = cv2.cvtColor(annotated, cv2.COLOR_BGR2RGB)
            photo = ImageTk.PhotoImage(Image.fromarray(rgb).resize((nw, nh)))
            self.cam_label.config(image=photo, text="")
            self.cam_label.image = photo

        self._after_id = self.after(30, self._process_frame)

    # ================================================================== #
    #  เมื่อมีคนเช็คอิน
    # ================================================================== #
    def _on_new_checkin(self, name: str, confidence: float):
        self._refresh_stats()
        self._refresh_list()
        t = datetime.now().strftime("%H:%M:%S")
        self._log(f"✅ {t}  {name}  ({confidence*100:.0f}%)\n")

    def _refresh_stats(self):
        reg     = len(self.engine.get_registered_names())
        present = self.attendance.get_count()
        absent  = max(reg - present, 0)
        rate    = f"{present/reg*100:.0f}%" if reg else "—"
        self._set_card_value("registered", str(reg))
        self._set_card_value("present",    str(present))
        self._set_card_value("absent",     str(absent))
        self._set_card_value("rate",       rate)

    def _refresh_list(self):
        self._filter_list()

    def _filter_list(self):
        q = self.search_var.get().lower()
        records = self.attendance.get_all()
        self.attend_list.delete(0, "end")
        for i, r in enumerate(records, 1):
            name = r["name"]
            if q and q not in name.lower():
                continue
            line = f"  {i:>2}.  {name:<20} {r['time']}"
            self.attend_list.insert("end", line)

    def _log(self, text: str):
        self.log_box.config(state="normal")
        self.log_box.insert("end", text)
        self.log_box.see("end")
        self.log_box.config(state="disabled")

    # ================================================================== #
    #  ปุ่มต่างๆ
    # ================================================================== #
    def _set_event(self):
        EventSettingsDialog(self, self.attendance, self._on_event_saved)

    def _on_event_saved(self):
        """เรียกหลัง EventSettingsDialog บันทึก — อัปเดต topbar label"""
        info = self.attendance.get_event_info()
        label_text = info["event_name"]
        if info["event_code"]:
            label_text = f"[{info['event_code']}] {label_text}"
        self.event_label.config(text=label_text)

    def _open_train(self):
        # ถ้าหน้าต่างเทรนเปิดอยู่แล้ว ให้โฟกัสแทนการเปิดซ้อน
        if hasattr(self, "_train_win") and self._train_win and self._train_win.winfo_exists():
            self._train_win.lift()
            self._train_win.focus_force()
            return
        self._train_win = TrainApp(master=self, engine=self.engine)

    def _export_menu(self):
        if self.attendance.get_count() == 0:
            messagebox.showinfo("แจ้งเตือน", "ยังไม่มีผู้เข้าร่วมที่บันทึกไว้")
            return

        popup = tk.Toplevel(self)
        popup.title("ออกรายงาน")
        popup.geometry("300x220")
        popup.configure(bg=BG)
        popup.resizable(False, False)

        tk.Label(popup, text="เลือกรูปแบบรายงาน",
                 font=FONT_H, bg=BG, fg=TEXT).pack(pady=(20, 10))

        def export(fmt):
            popup.destroy()
            try:
                if fmt == "csv":
                    path = self.attendance.export_csv()
                elif fmt == "txt":
                    path = self.attendance.export_txt()
                else:
                    path = self.attendance.export_json()
                messagebox.showinfo("สำเร็จ",
                    f"บันทึกรายงานแล้ว:\n{path}\n\n"
                    f"ผู้เข้าร่วม {self.attendance.get_count()} คน")
            except Exception as e:
                messagebox.showerror("ข้อผิดพลาด", str(e))

        for label, fmt, color in [
            ("📊  ออกเป็น CSV  (Excel)",      "csv",  GREEN),
            ("📝  ออกเป็น TXT  (ข้อความ)",    "txt",  BLUE),
            ("🗂  ออกเป็น JSON  (Developer)",  "json", PURPLE),
        ]:
            tk.Button(popup, text=label, command=lambda f=fmt: export(f),
                      bg=color, fg=WHITE, font=FONT_N,
                      relief="flat", padx=10, pady=6,
                      cursor="hand2").pack(fill="x", padx=30, pady=4)

    def _reset_session(self):
        if not messagebox.askyesno("รีเซ็ต", "ล้างข้อมูลเข้าร่วมในรอบนี้ทั้งหมด?"):
            return
        self.attendance.reset()
        self._refresh_stats()
        self._refresh_list()
        self.log_box.config(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.config(state="disabled")
        self._log("🔄 รีเซ็ตเซสชันใหม่แล้ว\n")

    # ================================================================== #
    def _on_close(self):
        self._stop_camera()
        self.destroy()


# ══════════════════════════════════════════════════════════════════════ #
#  EventSettingsDialog — ตั้งค่ากิจกรรมแบบเต็ม
# ══════════════════════════════════════════════════════════════════════ #
class EventSettingsDialog(tk.Toplevel):
    def __init__(self, master, attendance: AttendanceManager, on_save=None):
        super().__init__(master)
        self.attendance = attendance
        self.on_save    = on_save

        self.title("⚙  ตั้งค่ากิจกรรม")
        self.geometry("520x480")
        self.resizable(False, False)
        self.configure(bg=BG)
        self.transient(master)
        self.grab_set()
        self.lift()
        self.focus_force()

        self._build()
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        # center บน parent
        self.update_idletasks()
        px = master.winfo_x() + (master.winfo_width()  - self.winfo_width())  // 2
        py = master.winfo_y() + (master.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{px}+{py}")

    def _row(self, parent, label: str, row: int):
        tk.Label(parent, text=label, bg=BG, fg=MUTED,
                 font=FONT_S, anchor="w").grid(
            row=row, column=0, sticky="w", pady=(10, 2))

    def _entry(self, parent, var, row: int, **kw):
        e = tk.Entry(parent, textvariable=var,
                     bg=CARD, fg=TEXT, insertbackground=TEXT,
                     font=FONT_N, relief="flat", bd=0, **kw)
        e.grid(row=row, column=0, sticky="ew", ipady=7, pady=(0, 2))
        return e

    def _build(self):
        att = self.attendance

        # ── Header ──────────────────────────────────────────────────────
        hdr = tk.Frame(self, bg=CARD, height=50)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(hdr, text="⚙  ตั้งค่ากิจกรรม",
                 font=("Segoe UI", 13, "bold"), bg=CARD, fg=WHITE
                 ).pack(side="left", padx=20, pady=12)

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x")

        # ── Form ────────────────────────────────────────────────────────
        form = tk.Frame(self, bg=BG)
        form.pack(fill="both", expand=True, padx=24, pady=8)
        form.columnconfigure(0, weight=1)

        r = 0

        # ชื่อกิจกรรม
        self._row(form, "ชื่อกิจกรรม *", r); r += 1
        self.v_name = tk.StringVar(value=att.event_name)
        self._entry(form, self.v_name, r); r += 1

        # รหัสกิจกรรม
        self._row(form, "รหัสกิจกรรม", r); r += 1
        self.v_code = tk.StringVar(value=att.event_code)
        self._entry(form, self.v_code, r); r += 1

        # ประเภทกิจกรรม
        self._row(form, "ประเภทกิจกรรม", r); r += 1
        self.v_type = tk.StringVar(value=att.activity_type)
        cb = ttk.Combobox(form, textvariable=self.v_type,
                          values=ACTIVITY_TYPES,
                          state="readonly",
                          font=FONT_N)
        cb.grid(row=r, column=0, sticky="ew", ipady=4, pady=(0, 2))

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox",
                        fieldbackground=CARD, background=CARD,
                        foreground=TEXT, selectbackground=BLUE,
                        arrowcolor=TEXT)
        r += 1

        # วันที่ดำเนินกิจกรรม
        self._row(form, "วันที่ดำเนินกิจกรรม  (dd/mm/yyyy)", r); r += 1
        self.v_date = tk.StringVar(value=att.event_date)
        self._entry(form, self.v_date, r); r += 1

        # เวลาเข้าร่วม / สิ้นสุด
        time_frame = tk.Frame(form, bg=BG)
        time_frame.grid(row=r, column=0, sticky="ew", pady=(10, 0)); r += 1
        time_frame.columnconfigure(0, weight=1)
        time_frame.columnconfigure(1, weight=0)
        time_frame.columnconfigure(2, weight=1)

        tk.Label(time_frame, text="เวลาเริ่ม  (HH:MM)",
                 bg=BG, fg=MUTED, font=FONT_S).grid(row=0, column=0, sticky="w")
        tk.Label(time_frame, text="เวลาสิ้นสุด  (HH:MM)",
                 bg=BG, fg=MUTED, font=FONT_S).grid(row=0, column=2, sticky="w")

        self.v_start = tk.StringVar(value=att.time_start)
        tk.Entry(time_frame, textvariable=self.v_start,
                 bg=CARD, fg=TEXT, insertbackground=TEXT,
                 font=FONT_N, relief="flat", bd=0, width=10
                 ).grid(row=1, column=0, sticky="ew", ipady=7)

        tk.Label(time_frame, text="–", bg=BG, fg=MUTED,
                 font=FONT_N).grid(row=1, column=1, padx=10)

        self.v_end = tk.StringVar(value=att.time_end)
        tk.Entry(time_frame, textvariable=self.v_end,
                 bg=CARD, fg=TEXT, insertbackground=TEXT,
                 font=FONT_N, relief="flat", bd=0, width=10
                 ).grid(row=1, column=2, sticky="ew", ipady=7)

        # ── Buttons ──────────────────────────────────────────────────────
        tk.Frame(self, bg=BORDER, height=1).pack(fill="x", pady=(8, 0))

        btn_row = tk.Frame(self, bg=BG)
        btn_row.pack(fill="x", padx=24, pady=12)

        tk.Button(btn_row, text="ยกเลิก", command=self.destroy,
                  bg=CARD, fg=MUTED, font=FONT_N,
                  relief="flat", padx=20, pady=6, cursor="hand2"
                  ).pack(side="right", padx=(8, 0))

        tk.Button(btn_row, text="💾  บันทึก", command=self._save,
                  bg=BLUE, fg=WHITE, font=("Segoe UI", 10, "bold"),
                  relief="flat", padx=20, pady=6, cursor="hand2"
                  ).pack(side="right")

    def _save(self):
        name = self.v_name.get().strip()
        if not name:
            messagebox.showwarning("แจ้งเตือน", "กรุณากรอกชื่อกิจกรรม", parent=self)
            return

        # validate เวลา HH:MM
        for label, val in [("เวลาเริ่ม", self.v_start.get()),
                            ("เวลาสิ้นสุด", self.v_end.get())]:
            parts = val.strip().split(":")
            if len(parts) != 2 or not all(p.isdigit() for p in parts):
                messagebox.showwarning("แจ้งเตือน",
                    f"{label} รูปแบบไม่ถูกต้อง\nกรุณากรอกในรูปแบบ HH:MM เช่น 09:00",
                    parent=self)
                return

        self.attendance.event_name    = name
        self.attendance.event_code    = self.v_code.get().strip()
        self.attendance.activity_type = self.v_type.get()
        self.attendance.event_date    = self.v_date.get().strip()
        self.attendance.time_start    = self.v_start.get().strip()
        self.attendance.time_end      = self.v_end.get().strip()

        if self.on_save:
            self.on_save()
        self.destroy()


if __name__ == "__main__":
    app = AttendanceApp()
    app.mainloop()